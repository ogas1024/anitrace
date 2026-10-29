"""AniTrace's narrow inbound adapter; optional native fields never imply completion."""
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator
from app.api.history_schemas import Id, Timestamp, StrictModel, WatchTime

ExternalId = Annotated[str, Field(pattern=r'^[A-Za-z0-9_-]{1,200}$')]
Ticks = Annotated[int, Field(ge=0, le=864000000000)]


class Native(BaseModel):
    model_config = ConfigDict(strict=True, extra='ignore')


class Identity(Native):
    Id: ExternalId


class EventItem(Identity):
    RunTimeTicks: Ticks | None = None


class Playback(Native):
    PlaySessionId: ExternalId | None = None
    PositionTicks: Ticks | None = None
    IsPaused: bool = False


class EventInput(Native):
    Event: Literal['playback.start', 'playback.progress', 'playback.pause', 'playback.unpause', 'playback.stop']
    Server: Identity
    User: Identity
    Item: EventItem
    Date: Timestamp | None = None
    PlaybackInfo: Playback = Field(default_factory=Playback)


class PreferenceInput(StrictModel):
    enabled: bool
    auto_record: bool
    sync_episodes: bool
    expected_revision: Annotated[int, Field(ge=0)]


class MappingInput(StrictModel):
    item_id: ExternalId
    episode_ids: Annotated[list[Annotated[int, Field(gt=0)]], Field(max_length=100)]
    expected_revision: Annotated[int, Field(ge=0)]
    active: bool = True

    @model_validator(mode='after')
    def unique(self):
        if len(set(self.episode_ids)) != len(self.episode_ids):
            raise ValueError('Duplicate chapters')
        self.episode_ids.sort()
        return self


class Mapping(StrictModel):
    id: Id
    work_id: Id
    item_id: ExternalId
    item_name: str
    episode_ids: list[int]
    revision: int
    active: bool
    confirmed_at: Timestamp


class Evidence(StrictModel):
    title: str = ''
    id: Id
    work_id: Id | None
    item_id: ExternalId
    source: Literal['webhook', 'import']
    event: str
    occurred_at: Timestamp | None
    received_at: Timestamp
    episode_ids: list[int]
    state: Literal['queued', 'pending', 'recorded', 'ignored']
    reason: str
    record_ids: list[Id]
    revision: int
    remote_operation_id: Id | None
    remote_error: str | None


class ResolveInput(StrictModel):
    expected_revision: Annotated[int, Field(ge=1)]
    action: Literal['confirm', 'ignore', 'link']
    record_ids: Annotated[list[Id], Field(max_length=100)] = Field(default_factory=list)
    watch_time: WatchTime | None = None

    @model_validator(mode='after')
    def explicit_link(self):
        if (self.action == 'link') != bool(self.record_ids) or len(set(self.record_ids)) != len(self.record_ids):
            raise ValueError('Link needs explicit unique records')
        if self.action != 'confirm' and self.watch_time is not None:
            raise ValueError('Only confirmation accepts a time')
        return self


class Status(StrictModel):
    mapped_media: int
    configured: bool
    webhook_configured: bool
    enabled: bool
    auto_record: bool
    sync_episodes: bool
    revision: int
    last_received_at: Timestamp | None


class EvidencePage(StrictModel):
    items: list[Evidence]
    total: int
    limit: int
    offset: int


class ImportItem(StrictModel):
    work_id: Id
    item_id: ExternalId
    name: str
    episode_ids: list[int]
    mapping_id: Id
    mapping_revision: int


class ImportPreview(StrictModel):
    source: Literal['emby']
    preview_id: Id
    expires_at: Timestamp
    items: list[ImportItem]
    total: int
    limit: int
    offset: int
    checked_media: int


class ImportResult(StrictModel):
    source: Literal['emby']
    local_result: Literal['saved', 'unchanged']
    created: int
    kept: int
