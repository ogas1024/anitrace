from sqlalchemy import Boolean, CheckConstraint, Float, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Work(Base):
    __tablename__ = "works"
    __table_args__ = (CheckConstraint("bangumi_subject_id > 0"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    bangumi_subject_id: Mapped[int] = mapped_column(Integer, unique=True)
    name: Mapped[str] = mapped_column(Text)
    name_cn: Mapped[str] = mapped_column(Text)
    summary: Mapped[str] = mapped_column(Text)
    image_url: Mapped[str | None] = mapped_column(Text)
    air_date: Mapped[str | None] = mapped_column(String(32))
    score: Mapped[float | None] = mapped_column(Float)
    rank: Mapped[int | None]
    metadata_checked_at: Mapped[str] = mapped_column(String(40))
    created_at: Mapped[str] = mapped_column(String(40))


class CollectionSnapshot(Base):
    __tablename__ = "collection_snapshots"
    __table_args__ = (
        CheckConstraint(
            "(present = 0 AND status IS NULL) OR "
            "(present = 1 AND status IS NOT NULL AND status IN "
            "('wish','watching','completed','on_hold','dropped'))"
        ),
        CheckConstraint("revision >= 0 AND missing_runs >= 0"),
    )

    work_id: Mapped[str] = mapped_column(ForeignKey("works.id"), primary_key=True)
    present: Mapped[bool] = mapped_column(Boolean)
    status: Mapped[str | None] = mapped_column(String(16))
    revision: Mapped[int] = mapped_column(Integer)
    missing_runs: Mapped[int] = mapped_column(Integer)
    confirmed_at: Mapped[str | None] = mapped_column(String(40))
    first_collected_locally_at: Mapped[str | None] = mapped_column(String(40))


class ResourceNote(Base):
    __tablename__ = "resource_notes"
    __table_args__ = (
        CheckConstraint("source_url IS NULL OR length(source_url) <= 4096"),
        CheckConstraint("length(note) <= 2000"),
    )

    work_id: Mapped[str] = mapped_column(ForeignKey("works.id"), primary_key=True)
    source_url: Mapped[str | None] = mapped_column(Text)
    note: Mapped[str] = mapped_column(Text)
    source_title: Mapped[str | None] = mapped_column(Text)
    tags: Mapped[dict] = mapped_column(JSON, default=dict, server_default="{}")
    updated_at: Mapped[str] = mapped_column(String(40))


class Instance(Base):
    __tablename__ = "instance"
    __table_args__ = (CheckConstraint("id = 1"), CheckConstraint("mode IN ('production','demo')"))
    id: Mapped[int] = mapped_column(primary_key=True)
    mode: Mapped[str] = mapped_column(String(16))


class LoginSession(Base):
    __tablename__ = "sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    username: Mapped[str] = mapped_column(String(100))
    credential_version: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[str] = mapped_column(String(40))
    expires_at: Mapped[str] = mapped_column(String(40), index=True)


class Preference(Base):
    __tablename__ = "preferences"
    __table_args__ = (CheckConstraint("id = 1"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    show_ratings: Mapped[bool] = mapped_column(Boolean, default=False)


class ProviderState(Base):
    __tablename__ = "provider_state"
    __table_args__ = (
        CheckConstraint("provider IN ('bangumi','emby')"),
        CheckConstraint("identity IS NULL OR length(identity) > 0"),
        CheckConstraint("provider != 'bangumi' OR identity IS NULL OR "
                        "(identity NOT GLOB '*[^0-9]*' AND identity GLOB '[1-9]*')"),
    )
    provider: Mapped[str] = mapped_column(String(16), primary_key=True)
    identity: Mapped[str | None] = mapped_column(String(200))
    account_label: Mapped[str | None] = mapped_column(String(200))
    config_fingerprint: Mapped[str | None] = mapped_column(String(64))
    last_attempt_at: Mapped[str | None] = mapped_column(String(40))
    last_success_at: Mapped[str | None] = mapped_column(String(40))
    error_code: Mapped[str | None] = mapped_column(String(64))


class Operation(Base):
    __tablename__ = "operations"
    __table_args__ = (
        CheckConstraint("kind IN ('collection_write','bangumi_sync','emby_sync')"),
        CheckConstraint("state IN ('queued','running','succeeded','failed','uncertain')"),
        CheckConstraint("(kind = 'collection_write' AND request_key IS NOT NULL AND work_id IS NOT NULL "
                        "AND target_status IS NOT NULL AND target_status IN ('wish','watching','completed','on_hold','dropped') "
                        "AND expected_revision IS NOT NULL AND expected_revision >= 0 AND payload_hash IS NOT NULL) OR "
                        "(kind != 'collection_write' AND request_key IS NULL AND work_id IS NULL AND target_status IS NULL "
                        "AND expected_revision IS NULL AND payload_hash IS NULL)"),
        CheckConstraint("(state IN ('queued','running','uncertain') AND finished_at IS NULL) OR "
                        "(state IN ('succeeded','failed') AND finished_at IS NOT NULL)"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    kind: Mapped[str] = mapped_column(String(24))
    state: Mapped[str] = mapped_column(String(16), index=True)
    request_key: Mapped[str | None] = mapped_column(String(36), unique=True)
    work_id: Mapped[str | None] = mapped_column(ForeignKey("works.id"))
    target_status: Mapped[str | None] = mapped_column(String(16))
    expected_revision: Mapped[int | None] = mapped_column(Integer)
    payload_hash: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[str] = mapped_column(String(40))
    finished_at: Mapped[str | None] = mapped_column(String(40))
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(Text)
    result_http_status: Mapped[int | None] = mapped_column(Integer)
    result_body: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))


class MediaBinding(Base):
    __tablename__ = 'media_bindings'
    __table_args__ = (
        CheckConstraint("kind IN ('movie','season')"),
        CheckConstraint("length(emby_server_id) > 0"),
        CheckConstraint("(kind = 'movie' AND season_number IS NULL AND episode_start IS NULL AND episode_end IS NULL) OR "
                        "(kind = 'season' AND season_number IS NOT NULL AND season_number >= 0 AND "
                        "((episode_start IS NULL AND episode_end IS NULL) OR "
                        "(episode_start IS NOT NULL AND episode_end IS NOT NULL AND episode_start >= 0 AND episode_end >= episode_start)))"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    work_id: Mapped[str] = mapped_column(ForeignKey('works.id'), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    emby_server_id: Mapped[str] = mapped_column(String(200))
    emby_item_id: Mapped[str | None] = mapped_column(String(200))
    tmdb_id: Mapped[str | None] = mapped_column(String(200))
    season_number: Mapped[int | None]
    episode_start: Mapped[int | None]
    episode_end: Mapped[int | None]
    confirmed_at: Mapped[str] = mapped_column(String(40))


class MediaObservation(Base):
    __tablename__ = 'media_observations'
    __table_args__ = (
        CheckConstraint("state IN ('present','absent','unknown')"),
        CheckConstraint("last_known_state IS NULL OR last_known_state IN ('present','absent')"),
    )
    binding_id: Mapped[str] = mapped_column(ForeignKey('media_bindings.id', ondelete='CASCADE'), primary_key=True)
    state: Mapped[str] = mapped_column(String(16))
    last_known_state: Mapped[str | None] = mapped_column(String(16))
    checked_at: Mapped[str | None] = mapped_column(String(40))
    attempted_at: Mapped[str] = mapped_column(String(40))
    reason: Mapped[str | None] = mapped_column(String(64))
    config_fingerprint: Mapped[str] = mapped_column(String(64))
