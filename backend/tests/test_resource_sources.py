import pytest

from app.providers.resource_pages import TITLE_READERS
from app.providers.demo import DEMO_WORK_ID


@pytest.mark.parametrize("url", [
    "https://mikanani.me/Home/Episode/synthetic",
    "https://nyaa.si/view/123",
    "https://future.example/releases/1",
    "https://dmhy.org.evil.example/topics/view/123.html",
    "http://127.0.0.1/private",
])
def test_unregistered_site_returns_manual_fallback_without_network_or_writes(client, url):
    work_url = f"/api/v1/works/{DEMO_WORK_ID}"
    before = client.get(work_url).json()
    response = client.post("/api/v1/resources/inspect", json={"source_url":url})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "SOURCE_UNSUPPORTED"
    assert client.get(work_url).json() == before
    # The autouse no_real_http fixture fails on any attempted network transport.


def test_new_reader_uses_same_api_and_parser(client, monkeypatch):
    async def synthetic_reader(url):
        assert url == "https://synthetic.example/release/1"
        return "[SubsPlease] Synthetic Anime - 01 (1080p) [ABC01234]"

    monkeypatch.setitem(TITLE_READERS, "synthetic.example", synthetic_reader)
    from_url = client.post("/api/v1/resources/inspect", json={"source_url":"https://synthetic.example/release/1"})
    from_title = client.post("/api/v1/resources/inspect", json={"title":"[SubsPlease] Synthetic Anime - 01 (1080p) [ABC01234]"})
    assert from_url.status_code == 200 and from_url.json() == from_title.json()
    tags = from_url.json()["tags"]
    assert tags["release_groups"] == ["SubsPlease"] and tags["resolution"] == "1080p"
    assert tags["video_codec"] is None and tags["subtitle_languages"] == []


def test_registered_reader_rejects_non_topic_before_network(client):
    response = client.post("/api/v1/resources/inspect", json={"source_url":"https://dmhy.org/topics/list/"})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
