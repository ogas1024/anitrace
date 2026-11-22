import copy
import json
from pathlib import Path
import sqlite3
from uuid import uuid4

from alembic import command
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import event, select
from sqlalchemy.exc import IntegrityError

from app.api.history_schemas import UNKNOWN
from app.config import Settings
from app.db.models import (HistoryMutation, LoginSession, MediaObservation, ResumePoint,
    ProviderState, WatchBaseline, WatchEpisode, WatchRecord, WatchRun)
from app.db.session import Database, migration_config
from app.main import create_app
from app.services.portability import (MAX_EXPORT_BYTES, PortabilityError, backup_database,
    encode_document, export_database, import_document, load_document, restore_database, validate_document)
from test_history import history, record, seed_run, write, wt, ROOT
from test_portability import semantic


def populate(history):
    app,client,work_id,other = history
    base = write(client,'PUT',f'/works/{work_id}/watch-baseline',{
        'previously_watched':True,'watch_time':UNKNOWN,'expected_revision':0})
    assert base.status_code == 201
    for value in [wt('year','2018'),wt('month','2018-07'),
        {'precision':'range','from_date':'2020-07-01','to_date':'2020-08-31','timezone':'Asia/Singapore'},
        wt('exact','2020-07-01T00:01:00+08:00')]:
        assert record(client,work_id,value).status_code == 201
    # Two rounds retain the same chapter; same-day independent watches stay separate.
    first = seed_run(app,work_id,state='ended')
    second = seed_run(app,work_id,state='ended')
    for run in (first,second):
        assert record(client,work_id,wt(),kind='episode_completed',episode_id=102,run_id=run).status_code == 201
        assert record(client,work_id,wt(),run_id=run).status_code == 201
        assert write(client,'PUT',f'/works/{work_id}/resume-point',{
            'run_id':run,'episode_id':102,'position_seconds':None,'expected_revision':0}).status_code == 201
    for _ in range(2): assert record(client,other,wt()).status_code == 201
    key = str(uuid4()); payload={'kind':'work_completed','watch_time':wt()}
    saved=write(client,'POST',f'/works/{work_id}/watch-records',payload,key).json()
    row=saved['record']
    assert write(client,'POST',f"/watch-records/{row['id']}/retract",{'expected_revision':1}).status_code == 200
    return key,payload,saved


def test_v2_roundtrip_wal_restore_and_old_key_replay(history,tmp_path):
    app,client,work_id,other=history
    key,payload,saved=populate(history)
    before=export_database(app.state.database.path)
    assert before['format_version'] == 2 and before['history']['mutations']
    # Existing source title/manual tags/bindings are included, never reparsed.
    original_work=next(row for row in before['works'] if row['id']==work_id)
    assert original_work['resource']['source_title'] and original_work['bindings']
    raw=encode_document(before)
    assert len(raw) < MAX_EXPORT_BYTES
    exported=tmp_path/'export.json'; exported.write_bytes(raw)
    target=tmp_path/'imported.sqlite3'; import_document(load_document(exported),target)
    assert semantic(export_database(target)) == semantic(before)
    replay=create_app(settings=Settings(data_dir=tmp_path,public_origin='https://test.example',
        admin_username='admin',password_hash='fixture',agent_token='a'*48,auto_sync=False),database_path=target)
    with TestClient(replay,base_url='https://test.example',headers={'Authorization':'Bearer '+'a'*48}) as restored:
        again=write(restored,'POST',f'/works/{work_id}/watch-records',payload,key)
        assert again.json() == saved
        assert saved['record']['id'] not in {row['id'] for row in restored.get('/api/v1/timeline').json()['items']}
    database=app.state.database
    with database.sessions.begin() as session:
        session.add(LoginSession(token_hash='f'*64,username='fixture',credential_version='e'*64,
            created_at='2026-10-27T00:00:00Z',expires_at='2099-01-01T00:00:00Z'))
        session.add(MediaObservation(binding_id=original_work['bindings'][0]['id'],state='present',
            last_known_state='present',checked_at='2026-10-27T00:00:00Z',attempted_at='2026-10-27T00:00:00Z',
            config_fingerprint='a'*64))
        state=session.get(ProviderState,'bangumi')
        state.last_success_at='2026-10-27T00:00:00Z';state.config_fingerprint='a'*64
    connection=sqlite3.connect(database.path)
    connection.execute('PRAGMA wal_autocheckpoint=0')
    connection.execute("UPDATE resource_notes SET note='WAL人工修正 [sic] [?]'")
    connection.commit()
    assert Path(str(database.path)+'-wal').stat().st_size > 0
    backup=tmp_path/'backup.sqlite3'; backup_database(database.path,backup)
    recovered=tmp_path/'restored.sqlite3'; restore_database(backup,recovered)
    assert semantic(export_database(recovered)) == semantic(export_database(database.path))
    restored_db=Database(recovered)
    with restored_db.sessions() as session:
        assert session.scalar(select(LoginSession)) is None
        assert session.scalar(select(MediaObservation)) is None
        assert session.get(HistoryMutation,key).result_body == saved
        assert session.get(WatchRecord,saved['record']['id']).retracted
        state=session.get(ProviderState,'bangumi')
        assert state.last_success_at is None and state.config_fingerprint is None and state.error_code=='SYNC_REQUIRED'
    restored_db.engine.dispose(); connection.close()
    app_restored=create_app(settings=Settings(data_dir=tmp_path,public_origin='https://test.example',
        admin_username='admin',password_hash='fixture',agent_token='a'*48,auto_sync=False),database_path=recovered)
    with TestClient(app_restored,base_url='https://test.example',headers={'Authorization':'Bearer '+'a'*48}) as restored:
        assert write(restored,'POST',f'/works/{work_id}/watch-records',payload,key).json()==saved
        assert saved['record']['id'] not in {row['id'] for row in restored.get('/api/v1/timeline').json()['items']}


def test_v1_conversion_is_history_empty_and_v2_machine_example_valid(tmp_path):
    raw=json.loads((ROOT/'docs/contracts/export-v1.example.json').read_text())
    converted=validate_document(copy.deepcopy(raw))
    assert converted['format_version'] == 2 and all(not rows for rows in converted['history'].values())
    assert converted['works'] == raw['works']
    example=load_document(ROOT/'docs/contracts/export-v2.example.json')
    assert example['history']['baselines'][0]['watch_time'] == UNKNOWN
    import_document(example,tmp_path/'v2.sqlite3')
    assert semantic(export_database(tmp_path/'v2.sqlite3')) == semantic(example)


def test_v2_history_schema_matches_runtime_models():
    from app.api.history_schemas import PortableHistory
    generated=PortableHistory.model_json_schema()
    schema=json.loads((ROOT/'docs/contracts/export-v2.schema.json').read_text())
    definitions=generated.pop('$defs')
    assert generated==schema['$defs']['history']
    assert all(schema['$defs'][key]==value for key,value in definitions.items())


@pytest.mark.parametrize('case',['episode_work','run_work','unknown_work','duplicate_uuid','current_run',
    'duplicate_baseline','duplicate_anchor','terminal_basis','run_time','timezone','mutation_key','mutation_reference',
    'mutation_revision','secret_field','infinite','record_kind'])
def test_invalid_history_document_dry_run_zero_writes(history,tmp_path,case):
    app,_,work_id,other=history
    populate(history)
    document=export_database(app.state.database.path); data=document['history']
    if case == 'episode_work':
        next(row for row in data['records'] if row['episode_id'])['episode_id']=104
    elif case == 'run_work':
        row=next(row for row in data['records'] if row['run_id']); row['work_id']=other
    elif case == 'unknown_work': data['records'][0]['work_id']=str(uuid4())
    elif case == 'duplicate_uuid': data['records'].append(copy.deepcopy(data['records'][0]))
    elif case == 'current_run':
        for row in data['runs']: row.update(state='active',result=None,end_time=UNKNOWN)
    elif case == 'duplicate_baseline':
        duplicate=copy.deepcopy(data['baselines'][0]); duplicate['id']=str(uuid4()); data['baselines'].append(duplicate)
    elif case == 'duplicate_anchor':
        duplicate=copy.deepcopy(data['resume_points'][0]); duplicate['id']=str(uuid4()); data['resume_points'].append(duplicate)
    elif case == 'terminal_basis':
        next(row for row in data['records'] if row['kind']=='work_completed' and row['run_id'])['retracted']=True
    elif case == 'run_time': data['runs'][0]['start_time']=wt('year','2090')
    elif case == 'timezone': data['records'][0]['watch_time']=wt(zone='Invalid/Zone')
    elif case == 'mutation_key': data['mutations'].append(copy.deepcopy(data['mutations'][0]))
    elif case == 'mutation_reference':
        row=next(row for row in data['mutations'] if row['result_body']['record']); row['result_body']['record']['id']=str(uuid4())
    elif case == 'mutation_revision':
        row=next(row for row in data['mutations'] if row['result_body']['record']); row['result_body']['record']['revision']=999
    elif case == 'secret_field': data['episodes'][0]['token']='forbidden'
    elif case == 'infinite': data['episodes'][0]['sort']=float('inf')
    elif case == 'record_kind': data['records'][0]['kind']='invented'
    target=tmp_path/'must-not-exist.sqlite3'
    with pytest.raises(PortabilityError): import_document(document,target,dry_run=True)
    assert not target.exists()


def test_0004_upgrade_backs_up_and_preserves_existing_business_rows(tmp_path):
    from app.cli import migrate_production
    from app.db.models import Work
    from test_foundation import add_work
    settings=Settings(data_dir=tmp_path)
    command.upgrade(migration_config(settings.database_path),'0004_emby_media')
    database=Database(settings.database_path)
    with database.sessions.begin() as session:
        from app.db.models import Instance,ResourceNote,MediaBinding
        session.get(Instance,1).mode='production'
        # Freeze the old fixture shape; current CollectionSnapshot has new columns.
        work_id=str(uuid4())
        from sqlalchemy import text
        session.execute(text("INSERT INTO works(id,bangumi_subject_id,name,name_cn,summary,metadata_checked_at,created_at) "
            "VALUES(:id,123456,'Keep','保留','','now','now')"), {'id':work_id})
        session.execute(text("INSERT INTO collection_snapshots(work_id,present,status,revision,missing_runs) "
            "VALUES(:id,1,'watching',3,0)"), {'id':work_id})
        session.add(ResourceNote(work_id=work_id,source_url='https://example.com/source',source_title='[Group] 1080p',
            tags={'resolution':'720p'},note='manual [sic] [?]',updated_at='2026-10-27T00:00:00Z'))
        session.add(MediaBinding(id=str(uuid4()),work_id=work_id,kind='season',emby_server_id='fixture-server',
            emby_item_id='fixture-season',season_number=1,episode_start=1,episode_end=8,confirmed_at='2026-10-27T00:00:00Z'))
    with sqlite3.connect(settings.database_path) as connection:
        tables=('works','collection_snapshots','resource_notes','media_bindings')
        columns={name:','.join(row[1] for row in connection.execute(f'PRAGMA table_info({name})')) for name in tables}
        before={name:connection.execute(f'SELECT * FROM {name}').fetchall() for name in tables}
    backup=migrate_production(settings)
    with sqlite3.connect(backup) as connection:
        assert connection.execute('SELECT version_num FROM alembic_version').fetchone()[0]=='0004_emby_media'
    with sqlite3.connect(settings.database_path) as connection:
        assert connection.execute('SELECT version_num FROM alembic_version').fetchone()[0]=='0009_collection_updated'
        assert {name:connection.execute(f'SELECT {columns[name]} FROM {name}').fetchall() for name in tables}==before
        assert connection.execute('PRAGMA foreign_key_check').fetchall()==[]
        for name in ('watch_baselines','watch_runs','watch_records','resume_points','history_mutations'):
            assert connection.execute(f'SELECT count(*) FROM {name}').fetchone()[0]==0
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute('UPDATE resource_notes SET note=?',('x'*2001,))
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute('UPDATE resource_notes SET source_url=?',('https://example.com/'+'x'*4096,))
    database.engine.dispose()


def test_database_constraints_current_run_foreign_scope_and_null_anchor_uniqueness(history):
    app,client,work_id,other=history
    run=seed_run(app,work_id)
    database=app.state.database
    with database.sessions() as session:
        session.add(WatchRun(id=str(uuid4()),work_id=work_id,state='paused',result=None,
            start_time=UNKNOWN,end_time=UNKNOWN,revision=1,created_at='2026-10-27T00:00:00Z',state_reason='explicit'))
        with pytest.raises(IntegrityError): session.commit()
        session.rollback()
        for _ in range(2):
            session.add(ResumePoint(id=str(uuid4()),work_id=work_id,run_id=None,episode_id=101,
                revision=1,updated_at='2026-10-27T00:00:00Z'))
        with pytest.raises(IntegrityError): session.commit()
        session.rollback()
        session.add(ResumePoint(id=str(uuid4()),work_id=other,run_id=run,episode_id=104,
            revision=1,updated_at='2026-10-27T00:00:00Z'))
        with pytest.raises(IntegrityError): session.commit()


def test_scale_1000_works_10000_records_queries_and_size_limits(tmp_path):
    # Include creation identities as well as facts in the representative portable size.
    document=load_document(ROOT/'docs/contracts/export-v1.example.json')
    template=document['works'][0]; document['works']=[]
    history=document['history']; stamp='2026-10-27T00:00:00Z'
    for index in range(1000):
        work=copy.deepcopy(template); work.update(id=str(uuid4()),bangumi_subject_id=1000000+index,bindings=[])
        work['metadata']['summary']='合成规模数据'; document['works'].append(work)
        for number in range(10):
            row={'id':str(uuid4()),'work_id':work['id'],'run_id':None,'episode_id':None,'kind':'work_completed',
                'watch_time':wt('year',str(2010+number)),'recorded_at':stamp,
                'source':{'kind':'manual','import_id':None},'revision':1,'retracted':False}
            history['records'].append(row)
            history['mutations'].append({'request_key':str(uuid4()),'work_id':work['id'],'payload_hash':'a'*64,
                'result_http_status':201,'result_body':{'local_result':'saved','baseline':None,'run':None,'record':row,
                    'resume_point':None,'remote_operation_id':None,'remote_error':None}})
    raw=encode_document(document)
    assert len(raw)<MAX_EXPORT_BYTES
    print(f'SCALE: 1000 works, 10000 records and 10000 mutation identities; {len(raw)} bytes, limit {MAX_EXPORT_BYTES}.')
    target=tmp_path/'scale.sqlite3'; import_document(document,target)
    database=Database(target); statements=[]
    event.listen(database.engine,'before_cursor_execute',lambda conn,cursor,statement,*args:statements.append(statement))
    from app.services.history import timeline
    with database.sessions() as session:
        page=timeline(session,from_date='2018-01-01',to_date='2018-12-31',timezone='Asia/Singapore',limit=24,offset=24)
        assert page['total']==1000 and len(page['items'])==24
    assert len(statements)<=7  # Bounded SQL queries, no per-item work/record fetch.
    first=export_database(target)
    assert len(first['history']['records'])==10000 and len(encode_document(first))<MAX_EXPORT_BYTES
    second=tmp_path/'scale-again.sqlite3'; import_document(first,second)
    assert semantic(first)==semantic(export_database(second))
    oversized=copy.deepcopy(first); oversized['works'][0]['metadata']['summary']='x'*MAX_EXPORT_BYTES
    with pytest.raises(PortabilityError,match='20 MiB'):
        import_document(oversized,tmp_path/'oversized.sqlite3',dry_run=True)
    # Outgoing export must not produce an unimportable oversized JSON either.
    with database.engine.begin() as connection:
        from sqlalchemy import text
        connection.execute(text('UPDATE works SET summary=:large WHERE id=:key'),
            {'large':'x'*MAX_EXPORT_BYTES,'key':first['works'][0]['id']})
    with pytest.raises(PortabilityError,match='20 MiB'): export_database(target)
    database.engine.dispose()
