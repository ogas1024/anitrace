from sqlalchemy import (Boolean, CheckConstraint, Float, ForeignKey, ForeignKeyConstraint,
                        Index, Integer, JSON, String, Text, UniqueConstraint, text)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Work(Base):
    __tablename__ = "works"
    __table_args__ = (CheckConstraint("bangumi_subject_id > 0"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    bangumi_subject_id: Mapped[int] = mapped_column(Integer, unique=True)
    tmdb_override: Mapped[str | None] = mapped_column(Text)
    tmdb_mapping_target: Mapped[str | None] = mapped_column(Text)
    tmdb_search_target: Mapped[str | None] = mapped_column(Text)
    tmdb_suggestions: Mapped[list | None] = mapped_column(JSON, nullable=True)
    tmdb_checked_at: Mapped[str | None] = mapped_column(String(40))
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
    bangumi_updated_at: Mapped[str | None] = mapped_column(String(40))
    first_collected_locally_at: Mapped[str | None] = mapped_column(String(40))
    history_hint: Mapped[str | None] = mapped_column(String(40))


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
    updated_at: Mapped[str | None] = mapped_column(String(40))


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


class AssociationJob(Base):
    __tablename__ = "association_jobs"
    kind: Mapped[str] = mapped_column(String(8), primary_key=True)
    interval_days: Mapped[int] = mapped_column(Integer, default=1)
    search_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    state: Mapped[str] = mapped_column(String(12), default="idle")
    attempted_at: Mapped[str | None] = mapped_column(String(40))
    succeeded_at: Mapped[str | None] = mapped_column(String(40))
    message: Mapped[str | None] = mapped_column(Text)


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
    episode_writes_blocked: Mapped[bool] = mapped_column(Boolean, server_default='0', default=False)


class Operation(Base):
    __tablename__ = "operations"
    __table_args__ = (
        CheckConstraint("kind IN ('collection_write','watch_action','episode_write','bangumi_sync','emby_sync')"),
        CheckConstraint("state IN ('queued','running','succeeded','failed','uncertain')"),
        CheckConstraint("(kind = 'collection_write' AND request_key IS NOT NULL AND work_id IS NOT NULL "
                        "AND target_status IS NOT NULL AND target_status IN ('wish','watching','completed','on_hold','dropped') "
                        "AND expected_revision IS NOT NULL AND expected_revision >= 0 AND payload_hash IS NOT NULL) OR "
                        "(kind IN ('watch_action','episode_write') AND request_key IS NOT NULL AND work_id IS NOT NULL "
                        "AND expected_revision IS NOT NULL AND expected_revision >= 0 AND payload_hash IS NOT NULL "
                        "AND ((kind = 'watch_action' AND target_status IS NOT NULL AND target_status IN ('watching','completed','on_hold','dropped')) "
                        "OR (kind = 'episode_write' AND target_status IS NULL))) OR "
                        "(kind IN ('bangumi_sync','emby_sync') AND request_key IS NULL AND work_id IS NULL AND target_status IS NULL "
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


class WatchEpisode(Base):
    """Verified identity retained independently of disposable chapter snapshots."""
    __tablename__ = 'watch_episodes'
    __table_args__ = (UniqueConstraint('episode_id', 'work_id'),
                      CheckConstraint('episode_id > 0 AND episode_type BETWEEN 0 AND 6'))
    episode_id: Mapped[int] = mapped_column(primary_key=True)
    work_id: Mapped[str] = mapped_column(ForeignKey('works.id'), index=True)
    episode_type: Mapped[int]
    sort: Mapped[float] = mapped_column(Float)
    name: Mapped[str] = mapped_column(Text)
    name_cn: Mapped[str] = mapped_column(Text)


class WatchBaseline(Base):
    __tablename__ = 'watch_baselines'
    __table_args__ = (CheckConstraint('revision >= 1'),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    work_id: Mapped[str] = mapped_column(ForeignKey('works.id'), unique=True)
    watch_time: Mapped[dict] = mapped_column(JSON)
    source: Mapped[dict] = mapped_column(JSON)
    revision: Mapped[int]
    time_lower: Mapped[float | None] = mapped_column(Float)
    time_upper: Mapped[float | None] = mapped_column(Float)
    date_lower: Mapped[str | None] = mapped_column(String(10))
    date_upper: Mapped[str | None] = mapped_column(String(10))


class WatchRun(Base):
    __tablename__ = 'watch_runs'
    __table_args__ = (
        UniqueConstraint('id', 'work_id'),
        CheckConstraint("state IN ('draft','active','paused','ended')"),
        CheckConstraint("(state = 'ended' AND result IS NOT NULL AND result IN ('completed','abandoned','unknown')) OR "
                        "(state != 'ended' AND result IS NULL)"),
        CheckConstraint('revision >= 1'),
        CheckConstraint("state_reason IN ('explicit','external_state')"),
        Index('uq_watch_runs_current', 'work_id', unique=True,
              sqlite_where=text("state IN ('active','paused')")),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    work_id: Mapped[str] = mapped_column(ForeignKey('works.id'), index=True)
    state: Mapped[str] = mapped_column(String(16))
    result: Mapped[str | None] = mapped_column(String(16))
    start_time: Mapped[dict] = mapped_column(JSON)
    end_time: Mapped[dict] = mapped_column(JSON)
    revision: Mapped[int]
    created_at: Mapped[str] = mapped_column(String(40))
    state_reason: Mapped[str] = mapped_column(String(24), default='explicit')


class WatchRecord(Base):
    __tablename__ = 'watch_records'
    __table_args__ = (
        ForeignKeyConstraint(['run_id', 'work_id'], ['watch_runs.id', 'watch_runs.work_id']),
        ForeignKeyConstraint(['episode_id', 'work_id'], ['watch_episodes.episode_id', 'watch_episodes.work_id']),
        CheckConstraint("kind IN ('started','paused','resumed','abandoned','episode_completed','work_completed')"),
        CheckConstraint("(kind = 'episode_completed' AND episode_id IS NOT NULL) OR "
                        "(kind != 'episode_completed' AND episode_id IS NULL)"),
        CheckConstraint('revision >= 1'),
        Index('uq_watch_records_completion', 'run_id', unique=True,
              sqlite_where=text("kind = 'work_completed' AND retracted = 0 AND run_id IS NOT NULL AND "
                                "COALESCE(json_extract(source, '$.work_completion_confirmed'), 1) = 1")),
        Index('ix_watch_records_timeline', 'retracted', 'time_upper', 'time_lower', 'id'),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    work_id: Mapped[str] = mapped_column(ForeignKey('works.id'), index=True)
    run_id: Mapped[str | None] = mapped_column(String(36), index=True)
    episode_id: Mapped[int | None]
    kind: Mapped[str] = mapped_column(String(24))
    watch_time: Mapped[dict] = mapped_column(JSON)
    recorded_at: Mapped[str] = mapped_column(String(40))
    source: Mapped[dict] = mapped_column(JSON)
    revision: Mapped[int]
    retracted: Mapped[bool]
    time_lower: Mapped[float | None] = mapped_column(Float)
    time_upper: Mapped[float | None] = mapped_column(Float)
    date_lower: Mapped[str | None] = mapped_column(String(10))
    date_upper: Mapped[str | None] = mapped_column(String(10))


class ResumePoint(Base):
    __tablename__ = 'resume_points'
    __table_args__ = (
        ForeignKeyConstraint(['run_id', 'work_id'], ['watch_runs.id', 'watch_runs.work_id']),
        ForeignKeyConstraint(['episode_id', 'work_id'], ['watch_episodes.episode_id', 'watch_episodes.work_id']),
        CheckConstraint('revision >= 1'),
        CheckConstraint('position_seconds IS NULL OR position_seconds BETWEEN 0 AND 86400'),
        Index('uq_resume_points_run', 'work_id', 'run_id', unique=True, sqlite_where=text('run_id IS NOT NULL')),
        Index('uq_resume_points_independent', 'work_id', unique=True, sqlite_where=text('run_id IS NULL')),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    work_id: Mapped[str] = mapped_column(ForeignKey('works.id'))
    run_id: Mapped[str | None] = mapped_column(String(36))
    episode_id: Mapped[int]
    position_seconds: Mapped[float | None] = mapped_column(Float)
    revision: Mapped[int]
    updated_at: Mapped[str] = mapped_column(String(40))
    source: Mapped[str] = mapped_column(String(16), default='manual', server_default='manual')


class HistoryMutation(Base):
    __tablename__ = 'history_mutations'
    __table_args__ = (CheckConstraint('result_http_status IN (200,201)'),)
    request_key: Mapped[str] = mapped_column(String(36), primary_key=True)
    work_id: Mapped[str] = mapped_column(ForeignKey('works.id'))
    payload_hash: Mapped[str] = mapped_column(String(64))
    result_http_status: Mapped[int]
    result_body: Mapped[dict] = mapped_column(JSON)


class HistoryImport(Base):
    __tablename__ = 'history_imports'
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    created_at: Mapped[str] = mapped_column(String(40))
    result_body: Mapped[dict] = mapped_column(JSON)


class HistoryImportIdentity(Base):
    """Permanent Bangumi baseline suppression, including covered/retracted history."""
    __tablename__ = 'history_import_identities'
    account_id: Mapped[str] = mapped_column(String(200), primary_key=True)
    work_id: Mapped[str] = mapped_column(ForeignKey('works.id'), primary_key=True)
    import_id: Mapped[str] = mapped_column(ForeignKey('history_imports.id'))


class HistoryImportRequest(Base):
    __tablename__ = 'history_import_requests'
    request_key: Mapped[str] = mapped_column(String(36), primary_key=True)
    import_id: Mapped[str] = mapped_column(ForeignKey('history_imports.id'))
    result_body: Mapped[dict] = mapped_column(JSON)


class HistoryImportPreview(Base):
    """Disposable, local snapshot. Never portable or an outbound work queue."""
    __tablename__ = 'history_import_previews'
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    account_id: Mapped[str] = mapped_column(String(200))
    snapshot_hash: Mapped[str] = mapped_column(String(64))
    history_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[str] = mapped_column(String(40), index=True)
    items: Mapped[list] = mapped_column(JSON)
    counts: Mapped[dict] = mapped_column(JSON)


class EpisodeSnapshot(Base):
    __tablename__ = 'episode_snapshots'
    __table_args__ = (CheckConstraint('revision >= 1'),)
    work_id: Mapped[str] = mapped_column(ForeignKey('works.id'), primary_key=True)
    revision: Mapped[int]
    items: Mapped[list] = mapped_column(JSON)
    checked_at: Mapped[str] = mapped_column(String(40))
    collected: Mapped[bool] = mapped_column(Boolean)
    refresh_error: Mapped[str | None] = mapped_column(String(64))
    config_fingerprint: Mapped[str] = mapped_column(String(64))


class WatchIntent(Base):
    """Durable user intention and dedupe identity, never an outbound work queue."""
    __tablename__ = 'watch_intents'
    __table_args__ = (
        ForeignKeyConstraint(['run_id', 'work_id'], ['watch_runs.id', 'watch_runs.work_id']),
        CheckConstraint("kind IN ('watch_action','episode_write')"),
        CheckConstraint("local_result IN ('saved','unchanged','pending')"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    work_id: Mapped[str] = mapped_column(ForeignKey('works.id'), index=True)
    request_key: Mapped[str] = mapped_column(String(36), unique=True)
    payload_hash: Mapped[str] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(24))
    payload: Mapped[dict] = mapped_column(JSON)
    run_id: Mapped[str | None] = mapped_column(String(36))
    record_id: Mapped[str | None] = mapped_column(ForeignKey('watch_records.id'))
    local_result: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[str] = mapped_column(String(40))
    remote_before: Mapped[str | None] = mapped_column(String(16))
    episode_results: Mapped[list] = mapped_column(JSON)
    result_http_status: Mapped[int | None]
    result_body: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    episode_side_effect: Mapped[bool] = mapped_column(Boolean, server_default='0', default=False)


class EmbyWatchMapping(Base):
    __tablename__ = 'emby_watch_mappings'
    __table_args__ = (UniqueConstraint('server_id', 'user_id', 'item_id', 'work_id'), CheckConstraint('revision >= 1'),
        Index('uq_emby_watch_mapping_active', 'server_id', 'user_id', 'item_id', unique=True, sqlite_where=text('active = 1')))
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    work_id: Mapped[str] = mapped_column(ForeignKey('works.id'), index=True)
    server_id: Mapped[str] = mapped_column(String(200))
    user_id: Mapped[str] = mapped_column(String(200))
    item_id: Mapped[str] = mapped_column(String(200))
    binding_signature: Mapped[str] = mapped_column(String(64))
    episode_ids: Mapped[list] = mapped_column(JSON)
    item_name: Mapped[str] = mapped_column(Text)
    revision: Mapped[int]
    active: Mapped[bool]
    confirmed_at: Mapped[str] = mapped_column(String(40))


class EmbyWatchEvidence(Base):
    __tablename__ = 'emby_watch_evidence'
    __table_args__ = (CheckConstraint('revision >= 1'),
        CheckConstraint("state IN ('queued','pending','recorded','ignored')"),
        Index('ix_emby_watch_evidence_session', 'server_id', 'user_id', 'item_id', 'session_id'))
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    dedupe_key: Mapped[str] = mapped_column(String(64), unique=True)
    server_id: Mapped[str] = mapped_column(String(200))
    user_id: Mapped[str] = mapped_column(String(200))
    item_id: Mapped[str] = mapped_column(String(200))
    session_id: Mapped[str | None] = mapped_column(String(200))
    work_id: Mapped[str | None] = mapped_column(ForeignKey('works.id'), index=True)
    mapping_id: Mapped[str | None] = mapped_column(ForeignKey('emby_watch_mappings.id'))
    mapping_revision: Mapped[int | None]
    episode_ids: Mapped[list] = mapped_column(JSON)
    source: Mapped[str] = mapped_column(String(16))
    event: Mapped[str] = mapped_column(String(24))
    occurred_at: Mapped[str | None] = mapped_column(String(40))
    received_at: Mapped[str] = mapped_column(String(40))
    position_ticks: Mapped[int | None]
    runtime_ticks: Mapped[int | None]
    paused: Mapped[bool]
    state: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str] = mapped_column(String(64))
    record_ids: Mapped[list] = mapped_column(JSON)
    revision: Mapped[int]
    remote_operation_id: Mapped[str | None] = mapped_column(String(36))
    remote_error: Mapped[str | None] = mapped_column(String(64))


class EmbyWatchPreference(Base):
    __tablename__ = 'emby_watch_preferences'
    id: Mapped[int] = mapped_column(primary_key=True)
    enabled: Mapped[bool]
    auto_record: Mapped[bool]
    sync_episodes: Mapped[bool]
    revision: Mapped[int]
    context_hash: Mapped[str] = mapped_column(String(64))


class EmbyWatchPreview(Base):
    __tablename__ = 'emby_watch_previews'
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    context_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[str] = mapped_column(String(40))
    items: Mapped[list] = mapped_column(JSON)
    applied_at: Mapped[str | None] = mapped_column(String(40))
    result_body: Mapped[dict | None] = mapped_column(JSON)


class EmbyWatchRequest(Base):
    __tablename__ = 'emby_watch_requests'
    request_key: Mapped[str] = mapped_column(String(36), primary_key=True)
    preview_id: Mapped[str] = mapped_column(String(36))
    result_body: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[str] = mapped_column(String(40))
