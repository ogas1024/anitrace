import argparse
from pathlib import Path

from alembic import command

from app.db.models import Work
from app.db.session import Database, migration_config
from app.demo import DEMO_DATABASE
from app.providers.demo import DEMO_WORK_ID, get_demo_subject
from app.services.resources import utc_now


def initialize_demo(path: Path, *, include_catalog: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    command.upgrade(migration_config(path), "head")
    database = Database(path)
    try:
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


def main() -> None:
    parser = argparse.ArgumentParser(description="AniTrace 本地示范工具")
    parser.add_argument("command", choices=["init-demo"])
    args = parser.parse_args()
    if args.command == "init-demo":
        initialize_demo(DEMO_DATABASE, include_catalog=True)
        print(f"本地合成示范已就绪：{DEMO_DATABASE}")
        print(f"示范条目：{DEMO_WORK_ID}；重复初始化不会覆盖资源备注。")


if __name__ == "__main__":
    main()
