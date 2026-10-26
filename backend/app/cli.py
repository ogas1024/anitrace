import argparse
from datetime import datetime, timezone
import getpass
from pathlib import Path
import sqlite3
import os

from alembic import command
from alembic.util.exc import CommandError
from argon2 import PasswordHasher
from sqlalchemy import inspect
from sqlalchemy.exc import SQLAlchemyError

from app.config import ConfigurationError, Settings
from app.db.models import Instance, Work
from app.db.session import Database, migration_config
from app.services.resources import utc_now


def initialize_demo(path: Path, *, include_catalog: bool = False) -> None:
    from app.providers.demo import DEMO_WORK_ID, get_demo_subject
    path.parent.mkdir(parents=True, exist_ok=True)
    database = Database(path)
    try:
        if path.is_file() and "instance" in inspect(database.engine).get_table_names():
            with database.sessions() as session:
                if session.get(Instance, 1).mode != "demo":
                    raise ValueError("示范初始化拒绝生产数据库。")
        command.upgrade(migration_config(path), "head")
        with database.sessions() as session:
            if session.get(Work, DEMO_WORK_ID) is None:
                subject = get_demo_subject()
                session.add(Work(
                    id=DEMO_WORK_ID, bangumi_subject_id=subject.subject_id,
                    name=subject.name, name_cn=subject.name_cn, summary=subject.summary,
                    image_url=None, air_date=None, score=None, rank=None,
                    created_at=utc_now(), metadata_checked_at=utc_now(),
                ))
            if include_catalog:
                from app.providers.demo_library import seed_catalog
                seed_catalog(session)
            session.commit()
    finally:
        database.engine.dispose()


def initialize_production(settings: Settings) -> None:
    """Idempotent init; never reinterpret demo/unversioned databases as production."""
    path = settings.database_path
    if path.name == "demo.sqlite3":
        raise ValueError("正式与示范数据库不能混用。")
    path.parent.mkdir(parents=True, exist_ok=True)
    database = Database(path)
    try:
        if path.exists():
            try:
                with database.engine.connect() as connection:
                    tables = inspect(connection).get_table_names()
            except SQLAlchemyError:
                raise ValueError("无法识别已有数据库；拒绝覆盖。") from None
            if "instance" not in tables:
                raise ValueError("已有数据库缺少正式身份；拒绝覆盖或转换。")
            with database.sessions() as session:
                instance = session.get(Instance, 1)
                if instance is None or instance.mode != "production":
                    raise ValueError("已有数据库属于示范，拒绝转换为生产库。")
            if not database.is_ready():
                raise ValueError("已有生产库需要 migrate；升级前会创建一致性备份。")
            return
        # Reserve the name without truncating an existing file, including races.
        with path.open("xb"):
            pass
        command.upgrade(migration_config(path), "head")
        with database.sessions() as session:
            session.get(Instance, 1).mode = "production"
            session.commit()
    finally:
        database.engine.dispose()


def migrate_production(settings: Settings) -> Path | None:
    path = settings.database_path
    if not path.is_file():
        raise ValueError("请先运行 init。")
    database = Database(path)
    try:
        with database.sessions() as session:
            instance = session.get(Instance, 1)
            if instance is None or instance.mode != "production":
                raise ValueError("正式迁移拒绝示范数据库。")
        if database.is_ready():
            return None
        backup_dir = path.parent / "backups"
        backup_dir.mkdir(exist_ok=True)
        backup = backup_dir / f"before-migrate-{datetime.now(timezone.utc):%Y%m%dT%H%M%S%fZ}.sqlite3"
        from app.services.portability import backup_database
        backup_database(path, backup, allow_older=True)
        command.upgrade(migration_config(path), "head")
        return backup
    finally:
        database.engine.dispose()


def write_password_hash(output: Path) -> None:
    if output.exists():
        raise ValueError("目标文件已存在；请写入新文件，再由部署渠道替换并重启。")
    password = getpass.getpass("新密码（至少 12 字符）：")
    confirmation = getpass.getpass("再次输入：")
    if len(password) < 12 or len(password) > 1024 or password != confirmation:
        raise ValueError("密码长度不正确或两次输入不一致。")
    encoded = PasswordHasher().hash(password)
    # Exclusive creation with restrictive permissions from the first write.
    import os
    descriptor = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w") as stream:
        stream.write(encoded + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="AniTrace 本地管理工具")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init-demo", help="初始化独立本机示范库")
    commands.add_parser("init", help="创建独立正式空库；已有正式库不覆盖")
    commands.add_parser("migrate", help="先备份再迁移正式库；运行前停止应用")
    password = commands.add_parser("hash-password", help="交互式生成 Argon2id 文件，不覆盖")
    password.add_argument("--output", type=Path, required=True)
    for name in ('export', 'backup'):
        entry = commands.add_parser(name, help="离线导出/一致性备份，不读取服务凭据")
        entry.add_argument('--database', type=Path)
        entry.add_argument('--output', type=Path, required=True)
    for name in ('import', 'restore'):
        entry = commands.add_parser(name, help="离线导入/恢复到新库，拒绝覆盖")
        entry.add_argument('--input', type=Path, required=True)
        entry.add_argument('--database', type=Path, required=True)
        if name == 'import':
            entry.add_argument('--dry-run', action='store_true')
    commands.add_parser('prepare', help='容器启动：配置校验后初始化或备份迁移')
    args = parser.parse_args()
    try:
        if args.command == "hash-password":
            write_password_hash(args.output)
            print("密码哈希文件已创建；请通过 ANITRACE_ADMIN_PASSWORD_HASH_FILE 指定。")
        elif args.command == "init-demo":
            from app.demo import DEMO_DATABASE
            initialize_demo(DEMO_DATABASE, include_catalog=True)
            print("独立本机示范已就绪；已有状态与来源未覆盖。")
        elif args.command in {'export', 'import', 'backup', 'restore'}:
            from app.services.portability import (backup_database, encode_document, export_database,
                import_document, load_document, restore_database, write_new)
            database = args.database or Path(os.environ.get('ANITRACE_DATA_DIR', '/data')) / 'anitrace.sqlite3'
            if args.command == 'export':
                write_new(args.output, encode_document(export_database(database)))
                print('JSON 导出完成；不含凭据或会话。')
            elif args.command == 'import':
                count = import_document(load_document(args.input), database, dry_run=args.dry_run)
                print(f'{"校验通过（零写入）" if args.dry_run else "导入完成（待同步）"}：{count} 个作品。')
            elif args.command == 'backup':
                manifest = backup_database(database, args.output)
                print(f'备份完成；版本 {manifest["database_revision"]}；SHA-256 {manifest["sha256"]}')
            else:
                restore_database(args.input, database)
                print('恢复完成；会话已撤销，未决写入仅允许只读确认；请关闭自动同步核对。')
        else:
            settings = Settings.from_env()
            if args.command == 'prepare':
                if settings.database_path.exists():
                    migrate_production(settings)
                else:
                    initialize_production(settings)
                print('正式数据库已就绪。')
            elif args.command == "init":
                initialize_production(settings)
                print("正式数据库已就绪；未写入示范作品、收藏或媒体状态。")
            else:
                backup = migrate_production(settings)
                print("迁移已完成；升级前一致性备份已保留。" if backup else "已是最新迁移，无需升级。")
    except (ConfigurationError, ValueError, OSError, SQLAlchemyError, sqlite3.Error, CommandError) as error:
        from app.services.portability import PortabilityError
        detail = f'{error}\n' if isinstance(error, PortabilityError) else ''
        parser.exit(1, detail + "操作未完成：请检查配置、目标文件和数据库身份；已有文件未被覆盖。\n")


if __name__ == "__main__":
    main()
