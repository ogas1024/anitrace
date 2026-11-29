import asyncio

import httpx
import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.api.errors import ApiError
from app.db.session import Database, migration_config
from app.demo import create_demo_app
from app.main import create_app
from app.providers.dmhy import extract_title, fetch_title, topic_url
from app.providers.resource_http import MAX_BYTES
from app.resources.parser import parse_title
from app.resources.tags import ResourceTags
from app.providers.demo import DEMO_WORK_ID

TITLE = "[LoliHouse] 碧蓝之海 第三季 / Grand Blue S3 - 12 [WebRip 1080p HEVC-10bit AAC][简繁内封字幕]"
URL = "https://dmhy.org/topics/view/727597_LoliHouse_Grand_Blue_S3_-_12_WebRip_1080p_HEVC-10bit_AAC_END.html"
WORK = f"/api/v1/works/{DEMO_WORK_ID}"


def test_user_title_and_original_evidence():
    result = parse_title(TITLE)
    assert result.source_title == TITLE
    assert result.tags.model_dump() == {
        "release_groups": ["LoliHouse"], "resolution": "1080p", "source": "WebRip",
        "video_codec": "HEVC", "video_bit_depth": 10, "audio_codecs": ["AAC"],
        "subtitle_languages": ["zh-Hans", "zh-Hant"], "subtitle_types": ["softsub"],
    }
    assert result.warnings == []


@pytest.mark.parametrize("title,expected", [
    ("【VCB-Studio】示例 [ＢＤＲｉｐ １０８０Ｐ x265 FLAC][繁體外掛字幕]", {"source":"BDRip", "video_codec":"HEVC", "resolution":"1080p", "subtitle_languages":["zh-Hant"], "subtitle_types":["external"]}),
    ("[新番][示例字幕组&LoliHouse] 作品 [WEB-DL 4K AV1 E-AC3] [CHS&CHT]", {"release_groups":["示例字幕组", "LoliHouse"], "source":"WEB-DL", "resolution":"2160p", "audio_codecs":["EAC3"]}),
    ("[1080p] 动画 [HEVC / AVC][720p][8bit 10bit]", {"release_groups":[], "resolution":None, "video_codec":None, "video_bit_depth":None}),
    ("[整理搬运] 标题 2026 S3 - 12 END [双语] [JPN audio]", {"release_groups":[], "resolution":None, "subtitle_languages":[]}),
    ("作品 [简日双语内嵌][H.264 AAC]", {"subtitle_languages":["zh-Hans", "ja"], "subtitle_types":["hardsub"], "video_codec":"AVC"}),
    ("[陌生名称] Japanese Story [1080p WebRip HEVC]", {"release_groups":[], "subtitle_languages":[], "video_bit_depth":None}),
])
def test_variants_and_uncertainty(title, expected):
    result = parse_title(title)
    for key, value in expected.items():
        assert getattr(result.tags, key) == value


def test_conflicts_warn_and_empty_title_is_rejected():
    result = parse_title("[LoliHouse] [1080p 720p] [BDRip WebRip] [双语]")
    assert len(result.warnings) == 3
    assert result.tags.resolution is None and result.tags.source is None
    with pytest.raises(ValueError):
        parse_title(" " * 10)


def test_only_actual_topic_heading_is_used():
    assert extract_title('<title>wrong</title><h3>wrong</h3><div class="box topic-title"><h3>[A &amp; B] 示例</h3></div><h3>also wrong</h3>') == "[A & B] 示例"
    for html in ['<title>Challenge</title><h3>wrong</h3>', '<div class="topic-title"><h3></h3></div>', '<div class><h3>wrong</h3></div>']:
        with pytest.raises(ApiError, match="未找到"):
            extract_title(html)


@pytest.mark.parametrize("url", [
    "https://evil.example/topics/view/123.html", "https://dmhy.org.evil.example/topics/view/123.html",
    "http://127.0.0.1/", "https://user@dmhy.org/topics/view/123.html",
    "https://dmhy.org:8443/topics/view/123.html", "https://dmhy.org/topics/view/123.html?redirect=http://127.0.0.1",
    "https://dmhy.org/topics/view/123.html#extra", "https://dmhy.org/topics/view/%2e%2e/123.html",
    "https://dmhy.org/topics/view/123.html/../../private", "https://dmhy.org/topics/view/123.html\n",
    "https://dmhy.org/topics/list/", "https://dmhy.org/topics/view/0.html",
])
def test_fetch_rejects_unapproved_targets_before_transport(url):
    with pytest.raises(ApiError) as error:
        topic_url(url)
    assert error.value.status == 422


def test_fetch_is_fixed_origin_and_only_one_request():
    requests = []

    def handler(request):
        requests.append(request)
        assert request.url.host == "dmhy.org" and request.url.scheme == "https"
        assert "authorization" not in request.headers and "cookie" not in request.headers
        assert request.headers["accept-encoding"] == "identity"
        return httpx.Response(200, headers={"Content-Type":"text/html; charset=utf-8"},
                              text=f'<div class="topic-title"><h3>{TITLE}</h3></div>')

    assert asyncio.run(fetch_title(URL.replace("https://dmhy.org", "http://share.dmhy.org"), transport=httpx.MockTransport(handler))) == TITLE
    assert len(requests) == 1


@pytest.mark.parametrize("kind", ["redirect", "not_found", "wrong_type", "oversize", "timeout", "challenge", "compressed"])
def test_fetch_failure_is_bounded_and_never_follows_links(kind):
    requests = []

    def handler(request):
        requests.append(request)
        if kind == "timeout":
            raise httpx.ReadTimeout("synthetic upstream error", request=request)
        status, headers, body = 200, {"content-type":"text/html"}, b"<title>challenge</title>"
        if kind == "redirect":
            status, headers = 302, {"location":"http://127.0.0.1/private"}
        elif kind == "not_found":
            status = 404
        elif kind == "wrong_type":
            headers = {"content-type":"application/octet-stream"}
        elif kind == "oversize":
            body = b"x" * (MAX_BYTES + 1)
        elif kind == "compressed":
            # A valid empty gzip stream, rejected regardless of decoded content.
            import gzip
            body = gzip.compress(b"test")
            headers["content-encoding"] = "gzip"
        return httpx.Response(status, headers=headers, content=body)

    with pytest.raises(ApiError) as error:
        asyncio.run(fetch_title(URL, transport=httpx.MockTransport(handler)))
    assert error.value.code == "SOURCE_UNAVAILABLE"
    assert len(requests) == 1


def test_inspection_no_write_and_manual_correction_survives_restart(client, database_path, monkeypatch):
    before = client.get(WORK).json()
    parsed = client.post("/api/v1/resources/inspect", json={"title":TITLE})
    assert parsed.status_code == 200
    assert client.get(WORK).json() == before

    calls = []
    async def fake_fetch(url, *, proxy_url):
        calls.append(url)
        return TITLE
    monkeypatch.setattr("app.api.routes.fetch_title", fake_fetch)
    assert client.post("/api/v1/resources/inspect", json={"source_url":URL}).json() == parsed.json()
    assert calls == [URL]

    payload = {"source_url":URL, "note":"确认后的版本", "source_title":TITLE, "tags":parsed.json()["tags"]}
    payload["tags"]["resolution"] = "720p"  # User correction must never be reparsed on read/save.
    saved = client.put(WORK + "/resource", json=payload)
    assert saved.status_code == 200
    with TestClient(create_demo_app(database_path), base_url="http://127.0.0.1:8000",
                    client=("127.0.0.1", 50000), headers={"X-AniTrace-Demo":"1"}) as restarted:
        resource = restarted.get(WORK).json()["resource"]
        assert resource["source_title"] == TITLE and resource["tags"]["resolution"] == "720p"
        assert restarted.get(WORK).json()["collection"] == before["collection"]
        # Older callers supply only URL/note: replacement clears, never inherits old tags.
        cleared = restarted.put(WORK + "/resource", json={"source_url":"https://example.org/new", "note":""}).json()
        assert cleared["source_title"] is None and cleared["tags"] == ResourceTags().model_dump()


@pytest.mark.parametrize("payload", [{}, {"title":" "}, {"title":"x" * 1001}, {"title":"x", "source_url":URL}, {"title":3}])
def test_invalid_inspection_input(client, payload):
    assert client.post("/api/v1/resources/inspect", json=payload).status_code == 422


@pytest.mark.parametrize("tags", [{"resolution":"1080"}, {"release_groups":[""]}, {"audio_codecs":["AAC","AAC"]}, {"subtitle_types":["unknown"]}, {"surprise":True}])
def test_invalid_tags_do_not_destroy_existing(client, tags):
    saved = client.put(WORK + "/resource", json={"source_url":None, "note":"keep"}).json()
    assert client.put(WORK + "/resource", json={"source_url":None, "note":"erase", "tags":tags}).status_code == 422
    assert client.get(WORK).json()["resource"] == saved


def test_inspection_requires_auth(database_path):
    with TestClient(create_app(database_path)) as client:
        assert client.post("/api/v1/resources/inspect", json={"title":TITLE}).status_code == 401


def test_upgrade_preserves_existing_resource(tmp_path):
    path = tmp_path / "old.sqlite3"
    command.upgrade(migration_config(path), "0001_reference")
    database = Database(path)
    try:
        with database.engine.begin() as connection:
            connection.execute(text("INSERT INTO works (id,bangumi_subject_id,name,name_cn,summary,metadata_checked_at,created_at) VALUES (:id,900000001,'old','旧示例','','now','now')"), {"id":DEMO_WORK_ID})
            connection.execute(text("INSERT INTO resource_notes (work_id,source_url,note,updated_at) VALUES (:id,'https://example.org/keep','keep note','2026-10-25T00:00:00Z')"), {"id":DEMO_WORK_ID})
        command.upgrade(migration_config(path), "head")
        with database.engine.connect() as connection:
            row = connection.execute(text("SELECT source_url,note,source_title,tags FROM resource_notes")).one()
            assert tuple(row) == ("https://example.org/keep", "keep note", None, "{}")
    finally:
        database.engine.dispose()
