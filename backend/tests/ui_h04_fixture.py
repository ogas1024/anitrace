"""Isolated H04 browser fixture, no real credentials or services. Port 18005."""
from pathlib import Path
import sys
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import uvicorn
from sqlalchemy import select
from app.db.models import CollectionSnapshot, HistoryImportPreview, Work
from app.services.history import new_record
from app.services.resources import utc_now
from ui_history_fixture import create_fixture


def create_h04_fixture():
    app = create_fixture(port=18005)
    with app.state.database.sessions.begin() as session:
        for index in range(29):
            key = str(uuid4())
            session.add(Work(id=key, bangumi_subject_id=20000 + index, name=f'Synthetic work {index + 1}',
                name_cn=('一部很长的作品名称与过去看过的回忆' * 8 if index == 0 else f'合成旧收藏 {index + 1:02d}'),
                summary='H04 合成验收资料', created_at=utc_now(), metadata_checked_at=utc_now()))
            session.flush()
            session.add(CollectionSnapshot(work_id=key, present=True, status='completed', revision=1, missing_runs=0))
            if index == 1:
                new_record(session, key, 'work_completed', {'precision': 'year', 'value': '2018', 'timezone': 'Asia/Singapore'})
    @app.post('/__h04/expire')
    def expire():
        with app.state.database.sessions.begin() as session:
            for row in session.scalars(select(HistoryImportPreview)):
                row.expires_at = '2000-01-01T00:00:00Z'
        return {'ok': True}
    return app


if __name__ == '__main__':
    uvicorn.run(create_h04_fixture(), host='127.0.0.1', port=18005, access_log=False)
