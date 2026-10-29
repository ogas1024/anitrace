"""Read-only Emby protocol. Never fetch paths, streams or playback URLs."""
from datetime import datetime, timezone
from contextlib import contextmanager
from email.utils import parsedate_to_datetime
import math
import json
import re
import threading
import time
from urllib.parse import quote

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.api.errors import ApiError


class EmbyError(ApiError):
    def __init__(self, code='UPSTREAM_UNAVAILABLE', message='Emby 暂时不可读，请稍后刷新。', status=502):
        super().__init__(status, code, message)


class DTO(BaseModel):
    model_config = ConfigDict(strict=True, extra='ignore')


class MediaSource(DTO):
    # Deliberately omit paths, URLs and request headers from the internal DTO.
    Type: str | None = None
    Id: str | None = None
    Protocol: str | None = None
    ItemId: str | None = None


class Item(DTO):
    Id: str = Field(min_length=1, max_length=200)
    Name: str = ''
    OriginalTitle: str | None = None
    Type: str
    ServerId: str | None = None
    ProductionYear: int | None = None
    PremiereDate: str | None = None
    ProviderIds: dict[str, str] = Field(default_factory=dict)
    IndexNumber: int | None = Field(default=None, ge=0)
    IndexNumberEnd: int | None = Field(default=None, ge=0)
    ParentIndexNumber: int | None = Field(default=None, ge=0)
    ParentId: str | None = None
    SeriesId: str | None = None
    SeasonId: str | None = None
    LocationType: str | None = None
    IsVirtualItem: bool | None = None
    MediaSources: list[MediaSource] | None = None
    UserData: 'UserItemData | None' = None


    @property
    def tmdb(self):
        value = next((v for k, v in self.ProviderIds.items() if k.casefold() == 'tmdb'), None)
        return value if value and re.fullmatch(r'[1-9][0-9]*', value) else None

    @property
    def actual(self):
        if self.IsVirtualItem is True or self.LocationType == 'Virtual':
            return False
        if self.LocationType in {'FileSystem', 'Remote'}:
            return True
        if self.MediaSources:
            protocols = {'File', 'Http', 'Rtmp', 'Rtsp', 'Udp', 'Rtp', 'Ftp', 'Mms'}
            if any(source.Type == 'Default' and source.Id and source.Protocol in protocols
                   and source.ItemId in {None, self.Id} for source in self.MediaSources):
                return True
            if all(source.Type == 'Placeholder' for source in self.MediaSources):
                return False
        return None


class Page(DTO):
    Items: list[Item]
    TotalRecordCount: int = Field(ge=0, le=100000)


class UserItemData(DTO):
    Played: bool = False
    PlayCount: int = Field(default=0, ge=0)
    LastPlayedDate: str | None = None
    PlaybackPositionTicks: int = Field(default=0, ge=0)


Item.model_rebuild()


class FolderReference(DTO):
    Id: str = Field(min_length=1, max_length=200)


class LibraryPage(DTO):
    Items: list[FolderReference]
    TotalRecordCount: int = Field(ge=0)


class Server(DTO):
    Id: str = Field(min_length=1, max_length=200)
    ServerName: str = ''


class Emby:
    def __init__(self, base_url, token, library_ids=(), *, transport=None):
        base_url = base_url.rstrip('/')
        if not base_url.endswith('/emby'):
            base_url += '/emby'
        self.client = httpx.Client(base_url=base_url + '/', headers={'X-Emby-Token': token, 'Accept': 'application/json'},
            timeout=httpx.Timeout(15, connect=5), follow_redirects=False, trust_env=False, transport=transport)
        self.library_ids = library_ids
        self.cooldown_until = 0.0
        self.auth_failed = False
        self.server_id = None
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.budgets = threading.local()

    @contextmanager
    def budget(self, seconds=45, attempts=160):
        previous = getattr(self.budgets, 'current', None)
        current = [time.monotonic() + seconds, attempts]
        if previous:
            current = [min(previous[0], current[0]), min(previous[1], attempts)]
        available = current[1]
        self.budgets.current = current
        try:
            yield
        finally:
            if previous:
                previous[1] -= available - current[1]
            self.budgets.current = previous

    def close(self):
        self.client.close()

    def read(self, path, params=None):
        # Serialize the pool boundary and share rate limiting across all reads.
        with self.lock:
            budget = getattr(self.budgets, 'current', None)
            if budget:
                if time.monotonic() >= budget[0] or budget[1] <= 0:
                    raise EmbyError('BUDGET_EXCEEDED', '本批 Emby 核对已达上限，请重试。', 503)
                budget[1] -= 1
            if self.stop.is_set():
                raise EmbyError('SYNC_INTERRUPTED', 'Emby 检查已停止。', 503)
            if time.monotonic() < self.cooldown_until:
                error = EmbyError('RATE_LIMITED', 'Emby 请求过于频繁，请稍后刷新。', 429)
                error.retry_after = max(1, math.ceil(self.cooldown_until - time.monotonic()))
                raise error
            deadline = min(time.monotonic() + 15, budget[0]) if budget else time.monotonic() + 15
            try:
                remaining = max(.01, deadline - time.monotonic())
                with self.client.stream('GET', path, params=params, timeout=httpx.Timeout(remaining, connect=min(5, remaining))) as response:
                    if response.status_code in {401, 403}:
                        self.auth_failed = True
                        raise EmbyError('PROVIDER_AUTH_FAILED', 'Emby 凭据失效或权限不足。', 503)
                    if response.status_code == 429:
                        raw_delay = response.headers.get('Retry-After', '')
                        try:
                            delay = float(raw_delay)
                        except ValueError:
                            try:
                                delay = (parsedate_to_datetime(raw_delay) - datetime.now(timezone.utc)).total_seconds()
                            except (ValueError, TypeError, OverflowError):
                                delay = 60
                        delay = max(1, math.ceil(delay)) if math.isfinite(delay) else 60
                        self.cooldown_until = time.monotonic() + delay
                        error = EmbyError('RATE_LIMITED', 'Emby 请求过于频繁，请稍后刷新。', 429)
                        error.retry_after = delay
                        raise error
                    if response.status_code != 200:
                        raise EmbyError()
                    raw = bytearray()
                    for chunk in response.iter_bytes():
                        raw.extend(chunk)
                        if len(raw) > 2_000_000 or time.monotonic() > deadline:
                            raise EmbyError()
                    return json.loads(raw)
            except (httpx.HTTPError, ValueError, UnicodeError):
                raise EmbyError() from None

    def server(self):
        try:
            server = Server.model_validate(self.read('System/Info'))
            self.server_id = server.Id
            return server
        except ValidationError:
            raise EmbyError() from None

    def all_items(self, *, media_details=False, **params):
        rows, total, offset = [], None, 0
        # Emby disables counts for search terms shorter than four characters,
        # even with EnableTotalRecordCount=true. Prove exhaustion by reading an
        # empty page; never interpret its zero count as a missing title.
        uncounted_search = False
        seen = set()
        for _ in range(1000):
            try:
                page = Page.model_validate(self.read('Items', params | {
                    'StartIndex': offset, 'Limit': 100, 'EnableTotalRecordCount': 'true',
                    'Fields': 'ProviderIds,OriginalTitle,PremiereDate' + (',MediaSources' if media_details else ''),
                    'SortBy': 'SortName', 'SortOrder': 'Ascending'}))
            except ValidationError:
                raise EmbyError() from None
            if total is None:
                total = page.TotalRecordCount
                uncounted_search = total == 0 and bool(page.Items) and 0 < len(params.get('SearchTerm', '')) < 4
            if page.TotalRecordCount != total or len(page.Items) > 100 or (not uncounted_search and offset + len(page.Items) > total):
                raise EmbyError('INCONSISTENT_SCAN', 'Emby 分页发生变化，请重新刷新。')
            for item in page.Items:
                if item.ServerId is not None and self.server_id is not None and item.ServerId != self.server_id:
                    raise EmbyError('IDENTITY_CHANGED', 'Emby 条目来自不同服务器。', 503)
                if item.Id in seen:
                    raise EmbyError('INCONSISTENT_SCAN', 'Emby 返回重复条目，请重新刷新。')
                seen.add(item.Id)
                rows.append(item)
            offset += len(page.Items)
            if uncounted_search and not page.Items:
                return rows
            if not uncounted_search and offset == total:
                return rows
            if not page.Items:
                break
        raise EmbyError('INCONSISTENT_SCAN', 'Emby 分页不完整，请重新刷新。')

    def libraries(self):
        try:
            result = LibraryPage.model_validate(self.read('Library/MediaFolders'))
            if len(result.Items) != result.TotalRecordCount:
                raise EmbyError('INCONSISTENT_SCAN')
            available = {x.Id for x in result.Items}
            if len(available) != len(result.Items):
                raise EmbyError('INCONSISTENT_SCAN')
            if self.library_ids and not set(self.library_ids) <= available:
                raise EmbyError('LIBRARY_UNAVAILABLE', '配置的 Emby 媒体库不可读。', 503)
            return list(self.library_ids) if self.library_ids else sorted(available)
        except ValidationError:
            raise EmbyError() from None

    def in_scope(self, item, libraries):
        if item.Id in libraries:
            return True
        try:
            parents = [FolderReference.model_validate(x) for x in self.read('Items/' + quote(item.Id, safe='') + '/Ancestors')]
            if {x.Id for x in parents} & set(libraries):
                return True
        except (ValidationError, TypeError):
            raise EmbyError() from None
        # CollectionFolder IDs can represent logical views, while Ancestors
        # returns physical folders. Ask the server to scope the name search,
        # then require the exact item ID/type; names alone never confirm scope.
        if item.Type in {'Movie', 'Series'} and item.Name.strip():
            return any(row.Id == item.Id for row in self.search(libraries, item.Name, kinds=item.Type))
        if item.Type == 'Season' and item.SeriesId:
            series = self.all_items(Ids=item.SeriesId)
            # Do not recursively follow an untrusted chain of Season IDs.
            if len(series) != 1 or series[0].Id != item.SeriesId or series[0].Type != 'Series':
                return False
            return self.in_scope(series[0], libraries) and any(
                row.Id == item.Id and row.IndexNumber == item.IndexNumber for row in self.seasons(series[0].Id))
        return False

    def item(self, item_id, libraries):
        items = self.all_items(Ids=item_id, media_details=True)
        if not items:
            return None
        if len(items) != 1 or items[0].Id != item_id or not self.in_scope(items[0], libraries):
            raise EmbyError('TARGET_UNREADABLE', '目标不在可读的 Emby 媒体库中。')
        return items[0]

    def search(self, libraries, q=None, tmdb=None, kinds='Movie,Series'):
        rows = {}
        params = {'IncludeItemTypes': kinds, 'Recursive': 'true'}
        if q:
            params['SearchTerm'] = q
        if tmdb:
            params['AnyProviderIdEquals'] = 'tmdb.' + tmdb
        for library in libraries:
            for item in self.all_items(**params, ParentId=library):
                if item.Type not in kinds.split(','):
                    raise EmbyError('INCONSISTENT_SCAN')
                rows[item.Id] = item
        return list(rows.values())

    def inventory(self, libraries):
        """Complete authorized movie/series listing, without per-title searches."""
        rows = {}
        for library in libraries:
            for item in self.all_items(ParentId=library, IncludeItemTypes='Movie,Series', Recursive='true', media_details=True):
                if item.Type not in {'Movie', 'Series'}:
                    raise EmbyError('INCONSISTENT_SCAN')
                if item.Id in rows and rows[item.Id] != item:
                    raise EmbyError('INCONSISTENT_SCAN')
                rows[item.Id] = item
        return list(rows.values())

    def seasons(self, series_id):
        rows = self.all_items(ParentId=series_id, IncludeItemTypes='Season', Recursive='false')
        if any(x.Type != 'Season' or x.SeriesId != series_id for x in rows):
            raise EmbyError('INCONSISTENT_SCAN')
        return rows

    def episodes(self, season_id):
        rows = self.all_items(ParentId=season_id, IncludeItemTypes='Episode', Recursive='false', media_details=True)
        if any(x.Type != 'Episode' or x.SeasonId != season_id for x in rows):
            raise EmbyError('INCONSISTENT_SCAN')
        return rows

    def user_item(self, user_id, item_id):
        try:
            result = Item.model_validate(self.read('Users/' + quote(user_id, safe='') + '/Items/' + quote(item_id, safe='')))
            if result.Id != item_id or result.ServerId not in {None, self.server_id}:
                raise EmbyError('IDENTITY_CHANGED', 'Emby 用户媒体身份不一致。', 503)
            return result
        except ValidationError:
            raise EmbyError() from None
