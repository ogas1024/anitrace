"""Official public v0 protocol boundary. No database or collection policy here."""
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import json
import logging
import math
import random
import re
import threading
import time
from typing import Literal
from urllib.parse import quote, urlsplit

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from app.api.errors import ApiError
from app.api.schemas import CollectionStatus

STATES: dict[int, CollectionStatus] = {1: 'wish', 2: 'completed', 3: 'watching', 4: 'on_hold', 5: 'dropped'}
TYPES = {value: key for key, value in STATES.items()}
logger = logging.getLogger('uvicorn.error')


class ProviderError(ApiError):
    def __init__(self, status=502, code='UPSTREAM_UNAVAILABLE', message='Bangumi 暂时不可读，请稍后重试。', *, uncertain=False):
        super().__init__(status, code, message)
        self.uncertain = uncertain


class DTO(BaseModel):
    model_config = ConfigDict(strict=True, extra='ignore', allow_inf_nan=False)


class Identity(DTO):
    id: int = Field(gt=0)
    username: str = Field(min_length=1)


class Images(DTO):
    large: str = ''
    common: str = ''
    medium: str = ''


class Rating(DTO):
    score: float | None = None
    rank: int | None = None
    total: int = 0


class Subject(DTO):
    id: int = Field(gt=0)
    type: int
    name: str
    name_cn: str = ''
    summary: str | None = None
    short_summary: str = ''
    date: str | None = None
    platform: str | None = None
    images: Images | None = None
    rating: Rating | None = None
    score: float | None = None
    rank: int | None = None

    @property
    def image_url(self) -> str | None:
        if not self.images:
            return None
        for value in (self.images.large, self.images.common, self.images.medium):
            try:
                parsed = urlsplit(value)
            except ValueError:
                continue
            if parsed.scheme == 'https' and parsed.hostname == 'lain.bgm.tv' and parsed.username is None and parsed.password is None:
                return value
        return None


class RemoteCollection(DTO):
    subject_id: int = Field(gt=0)
    subject_type: Literal[2]
    type: Literal[1, 2, 3, 4, 5]
    subject: Subject | None = None
    updated_at: str | None = None

    @field_validator('updated_at')
    @classmethod
    def normalize_updated_at(cls, value):
        if value is None:
            return None
        timestamp = datetime.fromisoformat(value)
        if timestamp.tzinfo is None:
            raise ValueError('Collection update time requires a timezone')
        return timestamp.astimezone(timezone.utc).isoformat(timespec='microseconds')

    @property
    def status(self) -> CollectionStatus:
        return STATES[self.type]


class CollectionPage(DTO):
    total: int = Field(ge=0, le=100000)
    limit: int = Field(ge=1, le=50)
    offset: int = Field(ge=0)
    data: list[RemoteCollection]


class SearchPage(DTO):
    total: int = Field(ge=0)
    limit: int = Field(ge=1)
    offset: int = Field(ge=0)
    data: list[Subject]


class EpisodeDetail(DTO):
    id: int = Field(gt=0)
    subject_id: int = Field(gt=0)
    type: int = Field(ge=0, le=6)
    sort: float
    name: str
    name_cn: str = ''


EPISODE_STATES = {0: 'uncollected', 1: 'wish', 2: 'completed', 3: 'dropped'}
EPISODE_TYPES = {value: key for key, value in EPISODE_STATES.items()}


class Episode(DTO):
    id: int = Field(gt=0)
    subject_id: int | None = Field(default=None, gt=0)
    type: int = Field(ge=0, le=6)
    sort: float
    name: str
    name_cn: str = ''
    airdate: str | None = None


class EpisodeCollection(DTO):
    episode: Episode
    type: int = Field(ge=0, le=3)
    updated_at: int = Field(ge=0)


class EpisodePage(DTO):
    total: int = Field(ge=0, le=2000)
    limit: int = Field(ge=1, le=1000)
    offset: int = Field(ge=0)
    data: list[EpisodeCollection] | list[Episode]


class RequestBudget:
    def __init__(self, provider, seconds, attempts, *, read_timeout=None, operation_id=None):
        self.deadline = provider.clock() + seconds
        self.remaining = attempts
        self.read_timeout = read_timeout
        self.operation_id = operation_id

    def consume(self):
        if self.remaining <= 0:
            raise ProviderError(502, 'REQUEST_BUDGET_EXCEEDED', '本次章节请求已达到上限，请稍后刷新。')
        self.remaining -= 1


def validate_ua(value: str | None) -> bool:
    return bool(value and value.isascii() and not any(ord(c) < 32 or ord(c) == 127 for c in value) and len(value) <= 256 and
                re.match(r'^[A-Za-z0-9_.-]+/AniTrace(?:/[A-Za-z0-9_.-]+)?(?: .*|$)', value))


class Bangumi:
    def __init__(self, token: str, user_agent: str, *, use_env_proxy=False, proxy_url=None, transport=None, sleep=time.sleep, clock=time.monotonic):
        if not validate_ua(user_agent):
            raise ValueError('Bangumi User-Agent 须含开发者标识和 AniTrace 应用名。')
        self.client = httpx.Client(base_url='https://api.bgm.tv', follow_redirects=False,
                                   headers={'Authorization': f'Bearer {token}', 'User-Agent': user_agent, 'Accept': 'application/json'},
                                   timeout=httpx.Timeout(15, connect=5), transport=transport, proxy=proxy_url or None,
                                   trust_env=use_env_proxy and proxy_url is None)
        self.sleep, self.clock = sleep, clock
        self.cooldown_until = 0.0
        self.cooldown_lock = threading.Lock()
        self.auth_failed = False
        self.cache: dict[tuple, tuple[float, object]] = {}
        # One read lock coalesces identical reads; credentials never enter cache keys.
        self.read_lock = threading.RLock()
        self.budgets = threading.local()

    def close(self):
        self.client.close()

    def _request(self, method, path, *, params=None, body=None, write=False, deadline=None):
        deadline = min(deadline or self.clock() + 15, self.clock() + 15)
        budget = getattr(self.budgets, 'current', None)
        if budget is not None:
            deadline = min(deadline, budget.deadline)
        for attempt in range(1 if write else 3):
            if budget is not None:
                budget.consume()
            if self.clock() < self.cooldown_until:
                error = ProviderError(429, 'RATE_LIMITED', 'Bangumi 请求过于频繁，请稍后刷新。')
                error.retry_after = max(1, math.ceil(self.cooldown_until - self.clock()))
                raise error
            started = self.clock()
            attempt_deadline = deadline
            if not write and budget is not None and budget.read_timeout is not None:
                # Leave room for a fresh connection if a foreground read stalls.
                attempt_deadline = min(deadline, started + budget.read_timeout)
            remaining = attempt_deadline - started
            if remaining <= 0:
                raise ProviderError()
            status = None
            transport_error = None
            try:
                with self.client.stream(method, path, params=params, json=body,
                        timeout=httpx.Timeout(remaining, connect=min(5, remaining))) as response:
                    status = response.status_code
                    if status == 429:
                        delay = 60.0
                        raw = response.headers.get('Retry-After', '')
                        try:
                            delay = max(0, float(raw))
                        except ValueError:
                            try:
                                delay = max(0, (parsedate_to_datetime(raw) - datetime.now(timezone.utc)).total_seconds())
                            except (ValueError, TypeError, OverflowError):
                                pass
                        if not math.isfinite(delay):
                            delay = 60
                        until = self.clock() + max(1, delay) + random.uniform(0, 1)
                        with self.cooldown_lock:
                            self.cooldown_until = max(self.cooldown_until, until)
                        error = ProviderError(429, 'RATE_LIMITED', 'Bangumi 请求过于频繁，请稍后刷新。')
                        error.retry_after = max(1, math.ceil(delay + 1))
                        raise error
                    if status in (401, 403):
                        self.auth_failed = True
                        raise ProviderError(503, 'PROVIDER_AUTH_FAILED', 'Bangumi 令牌无效、已过期或权限不足，请更新凭据后刷新收藏。')
                    if status == 404:
                        raise ProviderError(404, 'NOT_FOUND', 'Bangumi 条目或收藏不可读。')
                    if 400 <= status < 500:
                        raise ProviderError(502, 'UPSTREAM_REJECTED', 'Bangumi 拒绝了此次请求。')
                    if status >= 500:
                        if write:
                            raise ProviderError(uncertain=True)
                        raise httpx.ReadError('transient')
                    if write:
                        # The upstream subject-create POST returns an empty 202.
                        # The service still verifies the target with a separate GET.
                        if status == 204 or (method == 'POST' and status == 202):
                            return None
                        raise ProviderError(uncertain=True)
                    if status != 200 or 'application/json' not in response.headers.get('content-type', ''):
                        raise ProviderError()
                    content = bytearray()
                    for chunk in response.iter_bytes():
                        content.extend(chunk)
                        if len(content) > 2_000_000:
                            raise ProviderError()
                        if self.clock() >= attempt_deadline:
                            if attempt_deadline < deadline:
                                raise httpx.ReadTimeout('Foreground read exceeded its attempt budget')
                            raise ProviderError()
                    return json.loads(content)
            except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout) as error:
                transport_error = type(error).__name__
                if write:
                    raise ProviderError() from None  # No request was transmitted.
            except (httpx.HTTPError, OSError) as error:
                transport_error = type(error).__name__
                if write:
                    raise ProviderError(uncertain=True) from None
            except (ValueError, UnicodeError):
                raise ProviderError(uncertain=write) from None
            finally:
                if budget is not None and budget.operation_id:
                    endpoint = 'identity' if path == '/v0/me' else 'collection'
                    logger.info('bangumi collection_request operation_id=%s endpoint=%s method=%s attempt=%d '
                        'http_status=%s transport_error=%s elapsed_ms=%d', budget.operation_id, endpoint, method,
                        attempt + 1, status, transport_error, (self.clock() - started) * 1000)
            if attempt < 2 and self.clock() + 0.25 * (2 ** attempt) < deadline:
                self.sleep(0.25 * (2 ** attempt))
            else:
                break
        raise ProviderError()

    def _read(self, model, method, path, *, params=None, body=None, ttl=0, deadline=None):
        deadline = deadline or self.clock() + 15
        def fetch():
            try:
                return model.model_validate(self._request(method, path, params=params, body=body, deadline=deadline))
            except ValidationError:
                raise ProviderError() from None

        if not ttl:
            return fetch()
        key = (method, path, json.dumps(params, sort_keys=True), json.dumps(body, sort_keys=True))
        if not self.read_lock.acquire(timeout=max(0, deadline - self.clock())):
            raise ProviderError()
        try:
            cached = self.cache.get(key)
            if cached and cached[0] > self.clock():
                return cached[1]
            result = fetch()
            if len(self.cache) >= 128:
                self.cache.pop(next(iter(self.cache)))
            self.cache[key] = (self.clock() + ttl, result)
            return result
        finally:
            self.read_lock.release()

    def me(self, *, deadline=None) -> Identity:
        return self._read(Identity, 'GET', '/v0/me', deadline=deadline)

    def collections(self, username: str, offset: int) -> CollectionPage:
        return self._read(CollectionPage, 'GET', f'/v0/users/{quote(username, safe="")}/collections',
                          params={'subject_type': 2, 'limit': 50, 'offset': offset})

    def collection(self, username: str, subject_id: int, *, deadline=None) -> RemoteCollection | None:
        try:
            value = self._read(RemoteCollection, 'GET', f'/v0/users/{quote(username, safe="")}/collections/{subject_id}', deadline=deadline)
            if value.subject_id != subject_id:
                raise ProviderError()
            return value
        except ProviderError as error:
            if error.status == 404:
                return None  # Service decides whether absence can be established.
            raise

    def subject(self, subject_id: int) -> Subject:
        value = self._read(Subject, 'GET', f'/v0/subjects/{subject_id}', ttl=86400)
        if value.id != subject_id:
            raise ProviderError()
        if value.type != 2:
            raise ProviderError(422, 'VALIDATION_ERROR', '仅支持 Bangumi 动画条目。')
        return value

    def episode(self, episode_id: int) -> EpisodeDetail:
        value = self._read(EpisodeDetail, 'GET', f'/v0/episodes/{episode_id}', ttl=86400)
        if value.id != episode_id:
            raise ProviderError()
        return value

    def episodes(self, subject_id: int, *, collected: bool, deadline=None, include_dates=False):
        """One complete bounded scan; no partial result and no process cache."""
        deadline = min(deadline or self.clock() + 15, self.clock() + 15)
        path = f'/v0/users/-/collections/{subject_id}/episodes' if collected else '/v0/episodes'
        offset, total, seen, rows = 0, None, set(), []
        for _ in range(20):
            params = {'limit': 100, 'offset': offset}
            if not collected:
                params['subject_id'] = subject_id
            page = self._read(EpisodePage, 'GET', path, params=params, deadline=deadline)
            if total is None:
                total = page.total
            if (page.total != total or page.offset != offset or len(page.data) > page.limit
                    or offset + len(page.data) > total or (offset < total and not page.data)):
                raise ProviderError(502, 'INCONSISTENT_SCAN', '章节分页不完整，保留上次快照。')
            for item in page.data:
                if collected != isinstance(item, EpisodeCollection):
                    raise ProviderError()
                episode = item.episode if collected else item
                if episode.id in seen or episode.subject_id not in (None, subject_id):
                    raise ProviderError(502, 'INCONSISTENT_SCAN', '章节身份重复或归属不符。')
                seen.add(episode.id)
                rows.append(dict(episode_id=episode.id, episode_type=episode.type, sort=episode.sort,
                    name=episode.name, name_cn=episode.name_cn,
                    episode_status=EPISODE_STATES[item.type] if collected else None, provider_updated_at=self.episode_updated_at(item) if collected else None))
                if include_dates:
                    rows[-1]['air_date'] = episode.airdate
            offset += len(page.data)
            if offset == total:
                return rows
        raise ProviderError(502, 'INCONSISTENT_SCAN', '章节分页超过本次读取上限。')

    @staticmethod
    def episode_updated_at(item):
        try:
            return (datetime.fromtimestamp(item.updated_at, timezone.utc).isoformat().replace('+00:00', 'Z')
                    if item.updated_at else None)
        except (ValueError, OverflowError, OSError):
            raise ProviderError() from None

    def episode_collection(self, subject_id, episode_id, *, deadline):
        item = self._read(EpisodeCollection, 'GET', f'/v0/users/-/collections/-/episodes/{episode_id}', deadline=deadline)
        if item.episode.id != episode_id or item.episode.subject_id not in (None, subject_id):
            raise ProviderError(502, 'EPISODE_MISMATCH', 'Bangumi 章节与所选作品不符。')
        if item.episode.subject_id is None:
            return None  # Verify membership through the subject-scoped list instead.
        return dict(episode_status=EPISODE_STATES[item.type], provider_updated_at=self.episode_updated_at(item))

    def write_episodes(self, subject_id, episode_ids, status, *, deadline=None):
        if len(episode_ids) == 1:
            self._request('PUT', f'/v0/users/-/collections/-/episodes/{episode_ids[0]}',
                          body={'type': EPISODE_TYPES[status]}, write=True, deadline=deadline)
        else:
            self._request('PATCH', f'/v0/users/-/collections/{subject_id}/episodes',
                body={'episode_id': episode_ids, 'type': EPISODE_TYPES[status]}, write=True, deadline=deadline)

    def search(self, q: str, limit: int, offset: int) -> SearchPage:
        # The experimental upstream can cap a page at 20 even when asked for
        # 24/50. Assemble the requested local page without skipping those rows.
        rows, total, cursor, seen = [], None, offset, set()
        deadline = self.clock() + 15
        while len(rows) < limit:
            result = self._read(SearchPage, 'POST', '/v0/search/subjects',
                params={'limit': min(20, limit - len(rows)), 'offset': cursor},
                body={'keyword': q, 'sort': 'match', 'filter': {'type': [2]}}, ttl=60, deadline=deadline)
            if total is None:
                total = result.total
            if (result.total != total or result.offset != cursor or result.limit > 50
                    or len(result.data) > result.limit or any(x.type != 2 for x in result.data)
                    or len({x.id for x in result.data}) != len(result.data)
                    or any(x.id in seen for x in result.data)
                    or (result.data and cursor + len(result.data) > total)):
                raise ProviderError()
            if not result.data:
                if cursor < total:
                    raise ProviderError()
                break
            selected = result.data[:limit - len(rows)]
            rows.extend(selected)
            seen.update(x.id for x in selected)
            cursor += len(selected)
            if cursor >= total:
                break
        return SearchPage(total=total, limit=limit, offset=offset, data=rows)

    def write(self, subject_id: int, status: CollectionStatus, *, exists: bool, deadline=None):
        self._request('PATCH' if exists else 'POST', f'/v0/users/-/collections/{subject_id}',
                      body={'type': TYPES[status]}, write=True, deadline=deadline)
