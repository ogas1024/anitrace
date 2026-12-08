"""Offline data portability. No provider imports or credential configuration."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import sqlite3
from tempfile import TemporaryDirectory
from uuid import UUID

from alembic.script import ScriptDirectory
from jsonschema import Draft202012Validator, FormatChecker
from pydantic import ValidationError
from sqlalchemy import delete, select

from app.api.schemas import ResourceInput, TmdbLinkInput
from app.db.models import (AssociationJob, CollectionSnapshot, EpisodeSnapshot, HistoryImportPreview, LoginSession, MediaBinding,
                           MediaObservation, Operation, Preference, ProviderState, ResourceNote, Work)
from app.db.session import BACKEND_ROOT, Database, migration_config
from app.services.resources import utc_now

MAX_EXPORT_BYTES = 20 * 1024 * 1024
SCHEMA_ROOT = BACKEND_ROOT.parent / 'docs/contracts'


class PortabilityError(ValueError):
    """Safe, value-free diagnostics suitable for CLI output."""


@contextmanager
def readonly(path: Path):
    connection = sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)
    connection.row_factory = sqlite3.Row
    try:
        connection.execute('PRAGMA query_only=ON')
        connection.execute('BEGIN')  # One SQLite snapshot, including WAL commits.
        yield connection
    finally:
        connection.close()


def check_database(connection, *, allow_older: bool = False) -> str:
    if [row[0] for row in connection.execute('PRAGMA integrity_check')] != ['ok']:
        raise PortabilityError('数据库 integrity_check 失败。')
    if connection.execute('PRAGMA foreign_key_check').fetchone():
        raise PortabilityError('数据库 foreign_key_check 失败。')
    versions = {row[0] for row in connection.execute('SELECT version_num FROM alembic_version')}
    scripts = ScriptDirectory.from_config(migration_config(Path('unused')))
    expected = set(scripts.get_heads())
    known = {revision.revision for revision in scripts.walk_revisions()}
    if versions != expected and not (allow_older and len(versions) == 1 and versions <= known):
        raise PortabilityError('数据库迁移版本不兼容；请使用兼容应用在副本中迁移。')
    instance = connection.execute('SELECT mode FROM instance WHERE id=1').fetchone()
    if instance is None or instance[0] != 'production':
        raise PortabilityError('仅支持正式数据库，拒绝示范数据。')
    return next(iter(versions))


def validate_document(document: object) -> dict:
    version = document.get('format_version') if isinstance(document, dict) else None
    if type(version) is not int or version not in (1, 2):
        raise PortabilityError('JSON Schema 校验失败：不支持的导出版本。')
    validator = Draft202012Validator(json.loads((SCHEMA_ROOT / f'export-v{version}.schema.json').read_text()), format_checker=FormatChecker())
    errors = sorted(validator.iter_errors(document), key=lambda e: str(list(e.absolute_path)))
    if errors:
        path = '.'.join(map(str, errors[0].absolute_path)) or '$'
        raise PortabilityError(f'{path}: JSON Schema 校验失败（{errors[0].validator}）。')
    work_ids, subjects, binding_ids = set(), set(), set()
    for index, work in enumerate(document['works']):
        prefix = f'works.{index}'
        work['id'] = str(UUID(work['id']))
        if work['id'] in work_ids or work['bangumi_subject_id'] in subjects:
            raise PortabilityError(f'{prefix}: work UUID 或 Bangumi ID 重复。')
        work_ids.add(work['id'])
        subjects.add(work['bangumi_subject_id'])
        try:
            resource = ResourceInput.model_validate({key: value for key, value in work['resource'].items() if key != 'updated_at'})
            if 'tmdb_override' in work:
                work['tmdb_override'] = TmdbLinkInput(url=work['tmdb_override']).url
            # Images follow the same no-userinfo/no-control-character URL policy.
            image = work['metadata']['image_url']
            if image:
                ResourceInput(source_url=image, note='')
        except ValidationError:
            raise PortabilityError(f'{prefix}.resource/metadata.image_url/tmdb_override: 字段校验失败。') from None
        work['resource'].update(resource.model_dump())
        for offset, binding in enumerate(work['bindings']):
            binding['id'] = str(UUID(binding['id']))
            if binding['id'] in binding_ids:
                raise PortabilityError(f'{prefix}.bindings.{offset}.id: UUID 重复。')
            binding_ids.add(binding['id'])
            if binding['episode_start'] is not None and binding['episode_start'] > binding['episode_end']:
                raise PortabilityError(f'{prefix}.bindings.{offset}: 集范围顺序错误。')
    from app.services.history_portability import empty_history, validate_history
    if version == 1:
        document = {**document, 'format_version': 2, 'history': empty_history()}
    try:
        document['history'] = validate_history(document['history'], work_ids)
    except (ValidationError, ValueError, OverflowError):
        raise PortabilityError('history: 时间、身份或跨作品关系校验失败。') from None
    return document


def load_document(path: Path) -> dict:
    with path.open('rb') as stream:
        raw = stream.read(MAX_EXPORT_BYTES + 1)
    if len(raw) > MAX_EXPORT_BYTES:
        raise PortabilityError('导入文件超过 20 MiB。')

    def unique_object(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise PortabilityError('JSON 对象包含重复字段。')
            result[key] = value
        return result

    try:
        document = json.loads(raw, object_pairs_hook=unique_object,
                              parse_constant=lambda _: (_ for _ in ()).throw(PortabilityError('JSON 包含非有限数值。')))
    except (UnicodeError, json.JSONDecodeError, RecursionError):
        raise PortabilityError('JSON 文件无法解析。') from None
    return validate_document(document)


def file_hash(path: Path) -> str:
    with path.open('rb') as stream:
        from hashlib import file_digest
        return file_digest(stream, 'sha256').hexdigest()


def export_database(path: Path) -> dict:
    with readonly(path) as connection:
        check_database(connection)
        identity = connection.execute("SELECT identity FROM provider_state WHERE provider='bangumi'").fetchone()[0]
        document = {'format_version': 2, 'exported_at': utc_now(),
                    'bangumi_user_id': int(identity) if identity else None,
                    'preferences': {'show_ratings': bool(connection.execute('SELECT show_ratings FROM preferences WHERE id=1').fetchone()[0])},
                    'works': []}
        intervals = dict(connection.execute('SELECT kind, interval_days FROM association_jobs'))
        if any(days != 1 for days in intervals.values()):
            document['preferences']['association_intervals'] = intervals
        from app.services.history_portability import export_history
        document['history'] = export_history(connection)
        collections = {row['work_id']: dict(row) for row in connection.execute('SELECT * FROM collection_snapshots')}
        resources = {row['work_id']: dict(row) for row in connection.execute('SELECT * FROM resource_notes')}
        bindings = {}
        for row in connection.execute('SELECT * FROM media_bindings ORDER BY id'):
            binding = dict(row)
            bindings.setdefault(binding.pop('work_id'), []).append(binding)
        for row in connection.execute('SELECT * FROM works ORDER BY id'):
            work = dict(row)
            collection = collections.get(work['id'], {})
            resource = resources.get(work['id'], {})
            document['works'].append({
                'id': work['id'], 'bangumi_subject_id': work['bangumi_subject_id'], 'created_at': work['created_at'],
                **({'tmdb_override': work['tmdb_override']} if work['tmdb_override'] else {}),
                'metadata': {**{key: work[key] for key in ('name', 'name_cn', 'summary', 'image_url', 'air_date', 'score', 'rank')},
                             'checked_at': work['metadata_checked_at']},
                'collection': {'present': bool(collection.get('present', False)), **{key: collection.get(key) for key in ('status', 'confirmed_at', 'first_collected_locally_at')}},
                'resource': {'source_url': resource.get('source_url'), 'note': resource.get('note', ''),
                             'source_title': resource.get('source_title'), 'tags': json.loads(resource.get('tags', '{}')),
                             'updated_at': resource.get('updated_at')},
                'bindings': bindings.get(work['id'], []),
            })
    document = validate_document(document)
    if len(encode_document(document)) > MAX_EXPORT_BYTES:
        raise PortabilityError('导出文件超过 20 MiB；请使用完整 SQLite 备份保留数据。')
    return document


def write_new(path: Path, value: bytes) -> None:
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, 'wb') as stream:
        stream.write(value)
        stream.flush()
        os.fsync(stream.fileno())


def encode_document(document: dict) -> bytes:
    return (json.dumps(document, ensure_ascii=False, allow_nan=False, separators=(',', ':')) + '\n').encode()


def ensure_new(path: Path) -> None:
    if path.exists() or path.is_symlink() or any(Path(str(path) + suffix).exists() for suffix in ('-wal', '-shm', '-journal')):
        raise PortabilityError('目标数据库或旁文件已存在；拒绝覆盖。')


def publish_database(staged: Path, target: Path) -> None:
    # Fold WAL into the file before publishing; link atomically refuses races.
    with sqlite3.connect(staged) as connection:
        connection.execute('PRAGMA wal_checkpoint(TRUNCATE)')
        connection.execute('PRAGMA journal_mode=DELETE')
        check_database(connection)
    staged.chmod(0o600)
    ensure_new(target)
    os.link(staged, target)


def import_document(document: dict, target: Path, *, dry_run: bool = False) -> int:
    document = validate_document(document)
    if len(encode_document(document)) > MAX_EXPORT_BYTES:
        raise PortabilityError('导入文件超过 20 MiB。')
    ensure_new(target)
    if dry_run:
        return len(document['works'])
    from app.cli import initialize_production
    from app.config import Settings
    # Same filesystem for atomic publication; failed transactions stay invisible.
    with TemporaryDirectory(prefix='.anitrace-import-', dir=target.parent) as directory:
        staged = Path(directory) / 'anitrace.sqlite3'
        initialize_production(Settings(data_dir=staged.parent, auto_sync=False))
        database = Database(staged)
        try:
            with database.sessions.begin() as session:
                session.get(Preference, 1).show_ratings = document['preferences']['show_ratings']
                for kind, days in document['preferences'].get('association_intervals', {}).items():
                    session.get(AssociationJob, kind).interval_days = days
                provider = session.get(ProviderState, 'bangumi')
                provider.identity = str(document['bangumi_user_id']) if document['bangumi_user_id'] else None
                provider.error_code = 'SYNC_REQUIRED'
                for item in document['works']:
                    metadata = dict(item['metadata'])
                    metadata['metadata_checked_at'] = metadata.pop('checked_at') or '1970-01-01T00:00:00Z'
                    session.add(Work(id=item['id'], bangumi_subject_id=item['bangumi_subject_id'], created_at=item['created_at'],
                                     tmdb_override=item.get('tmdb_override'), **metadata))
                session.flush()
                for item in document['works']:
                    session.add(CollectionSnapshot(work_id=item['id'], revision=0, missing_runs=0, **item['collection']))
                    resource = dict(item['resource'])
                    session.add(ResourceNote(work_id=item['id'], **resource))
                    for binding in item['bindings']:
                        session.add(MediaBinding(work_id=item['id'], **binding))
                session.flush()
                from app.services.history_portability import import_history
                import_history(session, document['history'])
        finally:
            database.engine.dispose()
        publish_database(staged, target)
    return len(document['works'])


def backup_database(source: Path, output: Path, *, allow_older: bool = False) -> dict:
    ensure_new(output)
    manifest_path = Path(str(output) + '.manifest.json')
    if manifest_path.exists() or manifest_path.is_symlink():
        raise PortabilityError('备份清单已存在；拒绝覆盖。')
    with TemporaryDirectory(prefix='.anitrace-backup-', dir=output.parent) as directory:
        staged = Path(directory) / 'backup.sqlite3'
        with readonly(source) as connection, sqlite3.connect(staged) as target:
            connection.backup(target)
            version = check_database(target, allow_older=allow_older)
        manifest = {'backup_format_version': 1, 'application_version': '0.6.5',
                    'database_revision': version, 'created_at': utc_now(),
                    'sha256': file_hash(staged)}
        staged.chmod(0o600)
        # Publish snapshot last; a manifest alone cannot be mistaken for a DB.
        write_new(manifest_path, encode_document(manifest))
        try:
            os.link(staged, output)
        except OSError:
            manifest_path.unlink()  # Only the file exclusively created above.
            raise
    return manifest


def restore_database(source: Path, output: Path) -> None:
    ensure_new(output)
    manifest = json.loads(Path(str(source) + '.manifest.json').read_text())
    with TemporaryDirectory(prefix='.anitrace-restore-', dir=output.parent) as directory:
        staged = Path(directory) / 'restore.sqlite3'
        # Hash the actual staged bytes; never restore from a subsequently changed file.
        descriptor = os.open(staged, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, 'wb') as target, source.open('rb') as original:
            shutil.copyfileobj(original, target)
        if not isinstance(manifest, dict) or manifest.get('backup_format_version') != 1 or file_hash(staged) != manifest.get('sha256'):
            raise PortabilityError('备份清单版本或 SHA-256 校验失败。')
        with readonly(staged) as connection:
            if check_database(connection) != manifest.get('database_revision'):
                raise PortabilityError('备份清单与数据库版本不一致。')
        database = Database(staged)
        try:
            with database.sessions.begin() as session:
                from app.db.models import EmbyWatchPreference, EmbyWatchPreview
                session.execute(delete(EmbyWatchPreview))
                for preference in session.scalars(select(EmbyWatchPreference)):
                    preference.enabled = preference.auto_record = preference.sync_episodes = False
                    preference.revision += 1
                session.execute(delete(LoginSession))
                session.execute(delete(MediaObservation))
                session.execute(delete(EpisodeSnapshot))
                session.execute(delete(HistoryImportPreview))
                for state in session.scalars(select(ProviderState)):
                    state.config_fingerprint = None
                    state.last_success_at = None
                    state.error_code = 'SYNC_REQUIRED'
                for operation in session.scalars(select(Operation).where(Operation.state.in_(['queued', 'running', 'uncertain']))):
                    operation.result_body = None
                    operation.result_http_status = None
                    operation.error_code = 'RESTORE_UNCERTAIN' if operation.kind in {'collection_write', 'watch_action', 'episode_write'} else 'SYNC_INTERRUPTED'
                    operation.error_message = '恢复后需重新只读检查。'
                    if operation.kind in {'collection_write', 'watch_action', 'episode_write'}:
                        operation.state = 'uncertain'
                        operation.finished_at = None
                    else:
                        operation.state = 'failed'
                        operation.finished_at = utc_now()
        finally:
            database.engine.dispose()
        publish_database(staged, output)
