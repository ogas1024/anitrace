"""Strict local history contracts; no provider state is accepted as a fact."""
import calendar
import re
from datetime import date, datetime, time, timezone
from typing import Annotated, Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator
from app.api.schemas import Collection, CollectionStatus, WorkCard


class StrictModel(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid', allow_inf_nan=False)


def canonical_id(value: str) -> str:
    return str(UUID(value))


Id = Annotated[str, AfterValidator(canonical_id)]
Revision = Annotated[int, Field(ge=0)]
EpisodeId = Annotated[int, Field(gt=0)]


def valid_zone(value: str) -> str:
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError):
        raise ValueError('Invalid IANA timezone') from None
    return value


Zone = Annotated[str, AfterValidator(valid_zone)]


def valid_timestamp(value: str) -> str:
    parsed = datetime.fromisoformat(value)
    if 'T' not in value or parsed.tzinfo is None:
        raise ValueError('Offset required')
    try:
        return parsed.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z')
    except OverflowError:
        raise ValueError('UTC timestamp outside supported calendar') from None


Timestamp = Annotated[str, AfterValidator(valid_timestamp), Field(json_schema_extra={'format': 'date-time'})]


class UnknownTime(StrictModel):
    precision: Literal['unknown']


class ExactTime(StrictModel):
    precision: Literal['exact']
    value: str = Field(pattern=r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$',
                       json_schema_extra={'format': 'date-time'})
    timezone: Zone

    @model_validator(mode='after')
    def normalize(self):
        if not re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})', self.value, flags=re.ASCII):
            raise ValueError('Expected RFC3339 instant')
        value = datetime.fromisoformat(self.value)
        if value.tzinfo is None:
            raise ValueError('Offset required')
        try:
            self.value = value.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z')
        except OverflowError:
            raise ValueError('UTC timestamp outside supported calendar') from None
        return self


class CalendarTime(StrictModel):
    model_config = ConfigDict(strict=True, extra='forbid', allow_inf_nan=False, json_schema_extra={
        'allOf': [
            {'if': {'properties': {'precision': {'const': precision}}},
             'then': {'properties': {'value': rule}}}
            for precision, rule in (
                ('day', {'pattern': r'^\d{4}-\d{2}-\d{2}$', 'format': 'date'}),
                ('month', {'pattern': r'^\d{4}-(0[1-9]|1[0-2])$'}),
                ('year', {'pattern': r'^\d{4}$'}))]})
    precision: Literal['day', 'month', 'year']
    value: str
    timezone: Zone

    @model_validator(mode='after')
    def check_date(self):
        expected = {'day': 10, 'month': 7, 'year': 4}[self.precision]
        suffix = {'day': '', 'month': '-01', 'year': '-01-01'}[self.precision]
        if len(self.value) != expected or not (self.value + suffix).isascii():
            raise ValueError('Invalid calendar value')
        parsed = date.fromisoformat(self.value + suffix)
        if parsed.isoformat()[:expected] != self.value:
            raise ValueError('Noncanonical date')
        return self


class RangeTime(StrictModel):
    precision: Literal['range']
    from_date: str = Field(pattern=r'^\d{4}-\d{2}-\d{2}$', json_schema_extra={'format': 'date'})
    to_date: str = Field(pattern=r'^\d{4}-\d{2}-\d{2}$', json_schema_extra={'format': 'date'})
    timezone: Zone

    @model_validator(mode='after')
    def check_range(self):
        start, end = date.fromisoformat(self.from_date), date.fromisoformat(self.to_date)
        if start.isoformat() != self.from_date or end.isoformat() != self.to_date or start > end:
            raise ValueError('Invalid date range')
        return self


WatchTime = Annotated[UnknownTime | ExactTime | CalendarTime | RangeTime, Field(discriminator='precision')]
UNKNOWN = {'precision': 'unknown'}


def bounds(value: dict) -> tuple[float | None, float | None, str | None, str | None]:
    """UTC bounds for ordering; calendar bounds retain their literal meaning."""
    precision = value['precision']
    if precision == 'unknown':
        return None, None, None, None
    if precision == 'exact':
        stamp = datetime.fromisoformat(value['value']).timestamp()
        return stamp, stamp, None, None
    if precision == 'range':
        start, end = date.fromisoformat(value['from_date']), date.fromisoformat(value['to_date'])
    else:
        raw = value['value']
        start = date.fromisoformat(raw + {'day': '', 'month': '-01', 'year': '-01-01'}[precision])
        month = 12 if precision == 'year' else start.month
        end = date(start.year, month, calendar.monthrange(start.year, month)[1]) if precision != 'day' else start
    zone = ZoneInfo(value['timezone'])
    return (datetime.combine(start, time.min, zone).timestamp(),
            datetime.combine(end, time.max, zone).timestamp(), start.isoformat(), end.isoformat())


class Source(StrictModel):
    kind: Literal['manual', 'bangumi_baseline', 'emby']
    import_id: Id | None = None
    work_completion_confirmed: bool = Field(default=True, exclude_if=lambda value: value is True)


class BaselineInput(StrictModel):
    previously_watched: Literal[True]
    watch_time: WatchTime
    expected_revision: Revision

    @model_validator(mode='before')
    @classmethod
    def strict_true(cls, value):
        if isinstance(value, dict) and value.get('previously_watched') is not True:
            raise ValueError('Explicit true required')
        return value


class RecordInput(StrictModel):
    kind: Literal['episode_completed', 'work_completed']
    watch_time: WatchTime
    run_id: Id | None = None
    episode_id: EpisodeId | None = None
    sync_episode: bool = False
    expected_episode_revision: Revision | None = None

    @model_validator(mode='after')
    def check_kind(self):
        if (self.kind == 'episode_completed') != (self.episode_id is not None):
            raise ValueError('Episode identity must match kind')
        if self.sync_episode:
            if self.kind != 'episode_completed' or self.expected_episode_revision is None:
                raise ValueError('Chapter sync requires chapter and revision')
        elif 'expected_episode_revision' in self.model_fields_set:
            raise ValueError('Revision only applies to chapter sync')
        return self


class RecordPatch(StrictModel):
    expected_revision: Revision
    watch_time: WatchTime | None = None
    run_id: Id | None = None
    episode_id: EpisodeId | None = None

    @model_validator(mode='after')
    def nonempty(self):
        if not self.model_fields_set - {'expected_revision'}:
            raise ValueError('Empty patch')
        if 'watch_time' in self.model_fields_set and self.watch_time is None:
            raise ValueError('Use unknown time instead of null')
        return self


class RetractInput(StrictModel):
    expected_revision: Revision


class RunPatch(StrictModel):
    expected_revision: Revision
    start_time: WatchTime | None = None
    end_time: WatchTime | None = None
    result: Literal['completed', 'abandoned', 'unknown'] | None = None

    @model_validator(mode='after')
    def nonempty(self):
        if not self.model_fields_set - {'expected_revision'} or any(
                getattr(self, key) is None for key in self.model_fields_set - {'expected_revision'}):
            raise ValueError('Empty or null patch')
        return self


class ResumeInput(StrictModel):
    run_id: Id | None
    episode_id: EpisodeId
    position_seconds: Annotated[float, Field(ge=0, le=86400)] | None
    expected_revision: Revision
    complete_through: bool = False
    sync_episode: bool = False
    expected_episode_revision: Revision | None = None
    watch_time: WatchTime | None = None

    @model_validator(mode='after')
    def completion_scope(self):
        if self.complete_through:
            if self.position_seconds is not None or self.expected_episode_revision is None:
                raise ValueError('Cumulative completion requires a chapter snapshot and no partial position')
        elif self.sync_episode or self.model_fields_set & {'expected_episode_revision', 'watch_time'}:
            raise ValueError('Chapter sync only applies to cumulative completion')
        return self


class RecordRevision(StrictModel):
    id: Id
    revision: Annotated[int, Field(ge=1)]


class EpisodeUndoInput(StrictModel):
    run_id: Id | None
    episode_id: EpisodeId
    records: Annotated[list[RecordRevision], Field(max_length=2000)]

    @model_validator(mode='after')
    def unique_records(self):
        if len({row.id for row in self.records}) != len(self.records):
            raise ValueError('Duplicate records')
        self.records.sort(key=lambda row: row.id)
        return self


class Baseline(StrictModel):
    id: Id
    work_id: Id
    watch_time: WatchTime
    source: Source
    revision: Annotated[int, Field(ge=1)]
    previously_watched: Literal[True] = True


class Run(StrictModel):
    id: Id
    work_id: Id
    state: Literal['draft', 'active', 'paused', 'ended']
    result: Literal['completed', 'abandoned', 'unknown'] | None
    start_time: WatchTime
    end_time: WatchTime
    revision: Annotated[int, Field(ge=1)]

    @model_validator(mode='after')
    def lifecycle(self):
        if (self.state == 'ended') != (self.result is not None):
            raise ValueError('Invalid run lifecycle')
        if self.state != 'ended' and self.end_time.precision != 'unknown':
            raise ValueError('Unfinished run cannot have end time')
        start, end = bounds(self.start_time.model_dump()), bounds(self.end_time.model_dump())
        if start[0] is not None and end[1] is not None and start[0] > end[1]:
            raise ValueError('Start definitely later than end')
        return self


class Record(StrictModel):
    id: Id
    work_id: Id
    run_id: Id | None
    episode_id: EpisodeId | None
    kind: Literal['started', 'paused', 'resumed', 'abandoned', 'episode_completed', 'work_completed']
    watch_time: WatchTime
    recorded_at: Timestamp
    source: Source
    revision: Annotated[int, Field(ge=1)]
    retracted: bool

    @model_validator(mode='after')
    def identity(self):
        if (self.kind == 'episode_completed') != (self.episode_id is not None) or self.source.kind not in {'manual', 'emby'}:
            raise ValueError('Invalid record identity/source')
        if not self.source.work_completion_confirmed and (self.source.kind != 'emby' or self.kind != 'work_completed' or self.run_id is None):
            raise ValueError('Only an Emby movie observation may leave a run unfinished')
        return self


class ResumePoint(StrictModel):
    id: Id
    work_id: Id
    run_id: Id | None
    episode_id: EpisodeId
    position_seconds: Annotated[float, Field(ge=0, le=86400)] | None
    revision: Annotated[int, Field(ge=1)]
    updated_at: Timestamp
    source: Literal['manual', 'emby'] = 'manual'


class MutationResult(StrictModel):
    local_result: Literal['saved', 'unchanged']
    baseline: Baseline | None = None
    run: Run | None = None
    record: Record | None = None
    resume_point: ResumePoint | None = None
    remote_operation_id: Id | None = None
    remote_error: str | None = None


class EpisodeIdentity(StrictModel):
    episode_id: EpisodeId
    work_id: Id
    episode_type: Annotated[int, Field(ge=0, le=6)]
    sort: float
    name: str
    name_cn: str


class PortableRun(Run):
    created_at: Timestamp
    state_reason: Literal['explicit', 'external_state']


class PortableMutation(StrictModel):
    request_key: Id
    work_id: Id
    payload_hash: Annotated[str, Field(pattern='^[0-9a-f]{64}$')]
    result_http_status: Literal[200, 201]
    result_body: MutationResult


class ImportCounts(StrictModel):
    create_baseline: Annotated[int, Field(ge=0, le=10000)]
    keep_existing: Annotated[int, Field(ge=0, le=10000)]
    covered_by_history: Annotated[int, Field(ge=0, le=10000)]


class ImportResult(StrictModel):
    import_id: Id
    local_result: Literal['saved', 'unchanged']
    created: Annotated[int, Field(ge=0, le=10000)]
    kept: Annotated[int, Field(ge=0, le=10000)]
    covered: Annotated[int, Field(ge=0, le=10000)]


class PortableImport(StrictModel):
    id: Id
    created_at: Timestamp
    result_body: ImportResult


class PortableImportIdentity(StrictModel):
    account_id: Annotated[str, Field(pattern=r'^[1-9][0-9]*$', max_length=200)]
    work_id: Id
    import_id: Id


class PortableImportRequest(StrictModel):
    request_key: Id
    import_id: Id
    result_body: ImportResult


class ImportPreviewInput(StrictModel):
    source: Literal['bangumi_baseline', 'emby']
    mode: Literal['preview']


class ImportApplyInput(StrictModel):
    source: Literal['bangumi_baseline', 'emby']
    mode: Literal['apply']
    preview_id: Id


ImportInput = Annotated[ImportPreviewInput | ImportApplyInput, Field(discriminator='mode')]


class PortableHistory(StrictModel):
    episodes: list[EpisodeIdentity]
    baselines: list[Baseline]
    runs: list[PortableRun]
    records: list[Record]
    resume_points: list[ResumePoint]
    mutations: list[PortableMutation]
    intents: list['PortableIntent'] = Field(default_factory=list)
    imports: list[PortableImport] = Field(default_factory=list)
    import_identities: list[PortableImportIdentity] = Field(default_factory=list)
    import_requests: list[PortableImportRequest] = Field(default_factory=list)
    emby_mappings: list['PortableMapping'] = Field(default_factory=list)
    emby_evidence: list['PortableEvidence'] = Field(default_factory=list)
    emby_requests: list['PortableEmbyRequest'] = Field(default_factory=list)


class WorkSummary(StrictModel):
    id: Id
    bangumi_subject_id: int
    name: str
    name_cn: str
    image_url: str | None


class ImportItem(StrictModel):
    work: WorkSummary
    action: Literal['create_baseline', 'keep_existing', 'covered_by_history']


class ImportPreview(StrictModel):
    preview_id: Id
    expires_at: Timestamp
    counts: ImportCounts
    items: list[ImportItem]
    total: int
    limit: int
    offset: int


class TimelineRecord(Record):
    episode: EpisodeIdentity | None = None
    item_type: Literal['record'] = 'record'
    work: WorkSummary


class TimelineBaseline(Baseline):
    item_type: Literal['baseline'] = 'baseline'
    work: WorkSummary


class Timeline(StrictModel):
    items: list[Annotated[TimelineRecord | TimelineBaseline, Field(discriminator='item_type')]]
    total: int
    limit: int
    offset: int
    unknown_total: int


class Watching(StrictModel):
    run_progress: list['RunProgress']
    episodes: list[EpisodeIdentity]
    baseline: Baseline | None
    runs: list[Run]
    current_run: Run | None
    resume_point: ResumePoint | None
    hint: Literal['external_state', 'rewatch_or_state_correction'] | None
    total: int
    limit: int
    offset: int


class Viewing(StrictModel):
    number: Annotated[int, Field(ge=1)]
    run: Run | None
    completion: Record | None

    @model_validator(mode='after')
    def basis(self):
        if (self.run is None) == (self.completion is None):
            raise ValueError('A viewing has exactly one local basis')
        if self.completion and (self.completion.kind != 'work_completed' or self.completion.run_id is not None):
            raise ValueError('A separate viewing must be an independent whole-work completion')
        return self


class Viewings(StrictModel):
    items: list[Viewing]
    total: int
    limit: int
    offset: int
    loose_episode_count: int


EpisodeStatus = Literal['uncollected', 'wish', 'completed', 'dropped']


class ActionInput(StrictModel):
    action: Literal['start', 'rewatch', 'pause', 'resume', 'finish', 'abandon']
    watch_time: WatchTime
    expected_collection_revision: Revision
    run_id: Id | None
    expected_revision: Revision | None

    @model_validator(mode='after')
    def scope(self):
        if self.action in {'start', 'rewatch'}:
            if self.run_id is not None or self.expected_revision is not None:
                raise ValueError('New run cannot refer to an old run')
        elif (self.run_id is None) != (self.expected_revision is None) or (
                self.run_id is None and self.action != 'finish'):
            raise ValueError('Existing run and revision required')
        return self


class StateInput(StrictModel):
    """Persisted context for a canonical collection-state change."""
    action: Literal['set_state']
    status: CollectionStatus
    expected_collection_revision: Revision
    watch_time: WatchTime


class StateResult(StrictModel):
    work: WorkCard
    operation_id: Id


class EpisodeInput(StrictModel):
    episode_ids: Annotated[list[EpisodeId], Field(min_length=1, max_length=100)]
    status: EpisodeStatus
    expected_episode_revision: Revision

    @model_validator(mode='after')
    def unique_ids(self):
        if len(set(self.episode_ids)) != len(self.episode_ids):
            raise ValueError('Duplicate episode IDs')
        self.episode_ids = sorted(self.episode_ids)
        return self


class EpisodeIntentInput(EpisodeInput):
    # Cumulative progress may span the provider's full bounded chapter scan.
    # Transport still dispatches batches of at most 100, without retrying writes.
    episode_ids: Annotated[list[EpisodeId], Field(min_length=1, max_length=2000)]
    # Local cumulative-batch time, retained for durable request verification.
    # It is never sent to Bangumi; absent on legacy/ordinary chapter intentions.
    completion_watch_time: WatchTime | None = None


class EpisodeItem(StrictModel):
    episode_id: EpisodeId
    episode_type: Annotated[int, Field(ge=0, le=6)]
    sort: float
    name: str
    name_cn: str
    episode_status: EpisodeStatus | None
    provider_updated_at: Timestamp | None
    run_completed: bool = False
    completed_records: list[RecordRevision] = Field(default_factory=list)


class Episodes(StrictModel):
    items: list[EpisodeItem]
    total: int
    limit: int
    offset: int
    episode_revision: Revision
    checked_at: Timestamp
    stale: bool
    refresh_error: str | None


class EpisodeResult(StrictModel):
    episode_id: EpisodeId
    state: Literal['confirmed', 'unchanged', 'failed', 'uncertain']
    error_code: str | None = None


class ActionResult(StrictModel):
    intent_id: Id
    local_result: Literal['saved', 'unchanged', 'pending']
    run: Run | None
    record: Record | None
    operation_id: Id
    collection: Collection


class StoredIntentErrorDetail(StrictModel):
    code: str
    message: str
    operation_id: Id


class StoredIntentError(StrictModel):
    error: StoredIntentErrorDetail


class PortableIntent(StrictModel):
    id: Id
    work_id: Id
    request_key: Id
    payload_hash: Annotated[str, Field(pattern='^[0-9a-f]{64}$')]
    kind: Literal['watch_action', 'episode_write']
    payload: ActionInput | StateInput | EpisodeIntentInput
    run_id: Id | None
    record_id: Id | None
    local_result: Literal['saved', 'unchanged', 'pending']
    created_at: Timestamp
    remote_before: Literal['wish', 'watching', 'completed', 'on_hold', 'dropped'] | None
    episode_results: list[EpisodeResult]
    result_http_status: Annotated[int, Field(ge=200, le=599)] | None
    result_body: ActionResult | StateResult | StoredIntentError | None
    episode_side_effect: bool = False




class RunProgress(StrictModel):
    run_id: Id
    completed_episode_count: int


class CalendarDay(StrictModel):
    date: str
    record_count: int
    work_count: int


class HistoryCalendar(StrictModel):
    from_date: str
    to_date: str
    timezone: Zone
    days: list[CalendarDay]

Watching.model_rebuild()


class PortableMapping(StrictModel):
    id: Id
    work_id: Id
    server_id: Annotated[str, Field(pattern=r'^[A-Za-z0-9_-]{1,200}$')]
    user_id: Annotated[str, Field(pattern=r'^[A-Za-z0-9_-]{1,200}$')]
    item_id: Annotated[str, Field(pattern=r'^[A-Za-z0-9_-]{1,200}$')]
    binding_signature: Annotated[str, Field(pattern=r'^[a-f0-9]{64}$')]
    episode_ids: Annotated[list[EpisodeId], Field(max_length=100)]
    item_name: str
    revision: Annotated[int, Field(ge=1)]
    active: bool
    confirmed_at: Timestamp


class PortableEvidence(StrictModel):
    id: Id
    dedupe_key: Annotated[str, Field(pattern=r'^[a-f0-9]{64}$')]
    server_id: Annotated[str, Field(pattern=r'^[A-Za-z0-9_-]{1,200}$')]
    user_id: Annotated[str, Field(pattern=r'^[A-Za-z0-9_-]{1,200}$')]
    item_id: Annotated[str, Field(pattern=r'^[A-Za-z0-9_-]{1,200}$')]
    session_id: Annotated[str, Field(pattern=r'^[A-Za-z0-9_-]{1,200}$')] | None
    work_id: Id | None
    mapping_id: Id | None
    mapping_revision: Annotated[int, Field(ge=1)] | None
    episode_ids: Annotated[list[EpisodeId], Field(max_length=100)]
    source: Literal['webhook', 'import']
    event: Literal['playback.start', 'playback.progress', 'playback.pause', 'playback.unpause', 'playback.stop', 'played_summary']
    occurred_at: Timestamp | None
    received_at: Timestamp
    position_ticks: Annotated[int, Field(ge=0, le=864000000000)] | None
    runtime_ticks: Annotated[int, Field(ge=0, le=864000000000)] | None
    paused: bool
    state: Literal['queued', 'pending', 'recorded', 'ignored']
    reason: Annotated[str, Field(max_length=64)]
    record_ids: Annotated[list[Id], Field(max_length=100)]
    revision: Annotated[int, Field(ge=1)]
    remote_operation_id: Id | None
    remote_error: Annotated[str, Field(max_length=64)] | None





class PortableEmbyImportResult(StrictModel):
    source: Literal['emby']
    local_result: Literal['saved', 'unchanged']
    created: Annotated[int, Field(ge=0, le=500)]
    kept: Annotated[int, Field(ge=0, le=500)]


class PortableEmbyRequest(StrictModel):
    request_key: Id
    preview_id: Id
    result_body: PortableEmbyImportResult
    created_at: Timestamp

PortableHistory.model_rebuild()
