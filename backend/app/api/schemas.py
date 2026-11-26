from datetime import datetime
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import AnyHttpUrl, BaseModel, ConfigDict, Field, field_validator, model_validator

from app.providers.tmdb import BASE, canonical_target
from app.resources.tags import ResourceTags

CollectionStatus = Literal["wish", "watching", "completed", "on_hold", "dropped"]

CollectionSort = Literal["default", "score_desc", "score_asc", "name_asc", "name_desc", "updated_asc", "updated_desc"]


class ResourceInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    source_url: str | None = Field(max_length=4096, description="无账号密码的完整 HTTP(S) URL；协议存为小写；null 清空。不请求来源网站。")
    note: str = Field(max_length=2000)
    source_title: str | None = Field(default=None, min_length=1, max_length=1000)
    tags: ResourceTags = Field(default_factory=ResourceTags)

    @field_validator("source_title")
    @classmethod
    def nonblank_title(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("Title cannot be blank")
        return value

    @field_validator("source_url")
    @classmethod
    def validate_source_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in value):
            raise ValueError("URL cannot contain whitespace or control characters")
        if "\\" in value:
            raise ValueError("URL cannot contain backslashes")
        scheme, separator, rest = value.partition("://")
        if not separator or scheme.lower() not in {"http", "https"}:
            raise ValueError("URL must start with http:// or https://")
        value = scheme.lower() + "://" + rest
        AnyHttpUrl(value)  # Validate without fetching or rewriting the rest of the URL.
        parsed = urlsplit(value)
        if not parsed.hostname:
            raise ValueError("URL must start with http:// or https:// and include a host")
        if parsed.username is not None or parsed.password is not None:
            raise ValueError("URL cannot contain credentials")
        return value


class Resource(BaseModel):
    source_url: str | None
    note: str
    source_title: str | None = None
    tags: ResourceTags = Field(default_factory=ResourceTags)
    updated_at: datetime | None


class ResourceInspectInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    source_url: str | None = Field(default=None, max_length=4096)
    title: str | None = Field(default=None, min_length=1, max_length=1000)

    @model_validator(mode="after")
    def one_input(self):
        if (self.source_url is None) == (self.title is None) or (self.title is not None and not self.title.strip()):
            raise ValueError("Supply exactly one nonblank title or source URL")
        return self


class Collection(BaseModel):
    present: bool
    status: CollectionStatus | None
    revision: int


class Media(BaseModel):
    state: Literal["unlinked", "present", "absent", "unknown"]
    last_known_state: Literal["present", "absent"] | None
    checked_at: datetime | None
    stale: bool


class MediaBinding(BaseModel):
    id: UUID
    kind: Literal["movie", "season"]
    emby_server_id: str
    emby_item_id: str | None
    tmdb_id: str | None
    season_number: int | None
    episode_start: int | None
    episode_end: int | None
    confirmed_at: datetime


class ExternalLink(BaseModel):
    label: str
    url: str


class TmdbLinkInput(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    url: str | None = Field(max_length=2048)

    @field_validator('url')
    @classmethod
    def canonical_url(cls, value: str | None) -> str | None:
        return BASE + canonical_target(value) if value is not None else None


class WorkLinks(BaseModel):
    tmdb_source: Literal['manual', 'emby', 'wikidata', 'tmdb'] | None = None
    bangumi: str | None = None
    tmdb: list[ExternalLink] = Field(default_factory=list)
    emby: list[ExternalLink] = Field(default_factory=list)


class WorkCard(BaseModel):
    id: UUID
    bangumi_subject_id: int
    title: str
    image_url: str | None
    air_date: str | None
    score: float | None
    rank: int | None
    collection: Collection
    media: Media


class WorkDetail(WorkCard):
    original_title: str
    summary: str
    resource: Resource
    bindings: list[MediaBinding]
    links: WorkLinks = Field(default_factory=WorkLinks)


class WorkPageResult(BaseModel):
    items: list[WorkCard]
    total: int
    limit: int
    offset: int


class Health(BaseModel):
    status: Literal["ok"]


class BindingInput(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid')
    kind: Literal['movie', 'season']
    emby_item_id: str = Field(min_length=1, max_length=200, pattern=r'^[A-Za-z0-9_-]+$')
    episode_start: int | None = Field(default=None, ge=0)
    episode_end: int | None = Field(default=None, ge=0)

    @model_validator(mode='after')
    def valid_range(self):
        if (self.episode_start is None) != (self.episode_end is None):
            raise ValueError('Range requires both endpoints')
        if self.episode_start is not None and (self.kind == 'movie' or self.episode_start > self.episode_end):
            raise ValueError('Invalid episode range')
        return self


class BindingsInput(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid')
    targets: list[BindingInput] = Field(max_length=20)

    @model_validator(mode='after')
    def unique_targets(self):
        keys = [(x.kind, x.emby_item_id, x.episode_start, x.episode_end) for x in self.targets]
        if len(keys) != len(set(keys)):
            raise ValueError('Duplicate target')
        return self


class BindingsResult(BaseModel):
    bindings: list[MediaBinding]


class MediaCandidate(BaseModel):
    item_id: str
    kind: Literal['movie', 'series', 'season']
    name: str
    year: int | None
    tmdb_id: str | None
    season_number: int | None
    series_item_id: str | None
    match_reason: str


class CandidatePage(BaseModel):
    items: list[MediaCandidate]
    total: int
    limit: int
    offset: int


class LinkSuggestion(BaseModel):
    work_id: UUID
    title: str
    air_date: str | None
    candidates: list[MediaCandidate]
    error_code: str | None = None
    linked: bool
    linked_label: str | None


class LinkPreview(BaseModel):
    preview_id: UUID
    items: list[LinkSuggestion]
    next_after: UUID | None
    remaining: int
    linked: int


class MediaLinkError(BaseModel):
    code: str
    message: str


class MediaLinkJob(BaseModel):
    id: UUID
    state: Literal['queued', 'running', 'succeeded', 'failed']
    phase: Literal['inventory', 'matching', 'verifying', 'confirming', 'done']
    media_total: int | None
    media_scanned: int
    works_total: int
    works_checked: int
    preview: LinkPreview | None
    can_apply: bool
    error: MediaLinkError | None


class LatestMediaLinkJob(BaseModel):
    job: MediaLinkJob | None


class LinkChoice(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    work_id: str = Field(pattern=r'^[0-9a-f-]{36}$')
    item_id: str = Field(min_length=1, max_length=200)


class LinkApplyInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    choices: list[LinkChoice] = Field(min_length=1, max_length=1000)

    @model_validator(mode='after')
    def unique_works(self):
        if len({x.work_id for x in self.choices}) != len(self.choices):
            raise ValueError('Duplicate work')
        return self


class LinkApplyResult(BaseModel):
    linked: int
