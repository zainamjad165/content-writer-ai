import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import stock_media


class FakeResponse:
    def __init__(self, *, payload=None, content=b"", url="", headers=None):
        self.payload = payload
        self.content = content
        self.url = url
        self.headers = headers or {}
        self.closed = False

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload

    def iter_content(self, chunk_size):
        for offset in range(0, len(self.content), chunk_size):
            yield self.content[offset:offset + chunk_size]

    def close(self):
        self.closed = True


class FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []
        self.closed = False

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return self.responses.pop(0)

    def close(self):
        self.closed = True


def test_search_keywords_removes_camera_and_filler_words():
    assert stock_media.search_keywords(
        "VISUAL: A close-up of a woman walking through a crowded city market at sunrise."
    ) == "woman walking crowded city market sunrise"
    assert stock_media.search_keywords(
        "A beginner practices a Spanish greeting at home using a phone"
    ) == "spanish greeting home phone"


def test_match_words_normalize_plural_scene_terms():
    assert stock_media._words("bottles, bags and papers") == {"bottle", "bag", "paper"}


def test_pexels_portrait_clips_are_downloaded_and_cached_for_24_hours(tmp_path, monkeypatch):
    monkeypatch.setattr(stock_media, "_validate_clip", lambda path: None)
    clip_url = "https://videos.pexels.com/video-files/123/720/1280.mp4"
    payload = {
        "videos": [
            {
                "id": 123,
                "url": "https://www.pexels.com/video/a-person-walking-123/",
                "user": {"name": "Creator"},
                "video_files": [
                    {
                        "link": "https://videos.pexels.com/video-files/123/1920/1080.mp4",
                        "width": 1920,
                        "height": 1080,
                        "file_type": "video/mp4",
                    },
                    {
                        "link": clip_url,
                        "width": 720,
                        "height": 1280,
                        "file_type": "video/mp4",
                    },
                ],
            }
        ]
    }
    session = FakeSession([
        FakeResponse(payload=payload, url="https://api.pexels.com/videos/search"),
        FakeResponse(content=b"x" * 2048, url=clip_url),
    ])

    clip, reason = stock_media.fetch_stock_clip(
        "A person walking through a park.",
        cache_dir=tmp_path,
        api_keys={"Pexels": "key"},
        session=session,
    )
    cached, cached_reason = stock_media.fetch_stock_clip(
        "A person walking through a park.",
        cache_dir=tmp_path,
        api_keys={"Pexels": "key"},
        session=session,
    )

    assert reason is cached_reason is None
    assert clip == cached
    assert clip.path.read_bytes() == b"x" * 2048
    assert clip.creator == "Creator"
    assert clip.page_url == "https://www.pexels.com/video/a-person-walking-123/"
    assert len(session.calls) == 2
    metadata = next(tmp_path.glob("*.json"))
    cached_data = json.loads(metadata.read_text(encoding="utf-8"))
    assert cached_data["matched"] is True
    assert cached_data["provider"] == "Pexels"
    assert cached_data["query"] == "person walking park"
    assert cached_data["cached_at"] > 0


def test_pexels_skips_unrelated_first_result_when_matching_scene_tags_exist():
    payload = {
        "videos": [
            {
                "id": 1,
                "url": "https://www.pexels.com/video/a-guitarist-at-a-concert-1/",
                "user": {"name": "First creator"},
                "video_files": [{
                    "link": "https://videos.pexels.com/video-files/1.mp4",
                    "width": 720,
                    "height": 1280,
                    "file_type": "video/mp4",
                }],
            },
            {
                "id": 2,
                "url": "https://www.pexels.com/video/a-traveler-ordering-coffee-at-a-cafe-2/",
                "user": {"name": "Relevant creator"},
                "video_files": [{
                    "link": "https://videos.pexels.com/video-files/2.mp4",
                    "width": 720,
                    "height": 1280,
                    "file_type": "video/mp4",
                }],
            },
        ],
    }

    match = stock_media._pexels_match(payload, "traveler coffee cafe")

    assert match["video_id"] == "2"
    assert match["creator"] == "Relevant creator"


def test_pexels_rejects_trash_footage_even_with_several_shared_scene_words():
    match = stock_media._pexels_match(
        {
            "videos": [{
                "id": 3,
                "url": "https://www.pexels.com/video/plastic-bottle-trash-bag-stack-of-papers-3/",
                "video_files": [{
                    "link": "https://videos.pexels.com/video-files/3.mp4",
                    "width": 720,
                    "height": 1280,
                    "file_type": "video/mp4",
                }],
            }],
        },
        "bottle tossed sideways stack papers inside busy canvas bag",
    )

    assert match is None


def test_pixabay_landscape_hd_clip_can_be_cropped_to_portrait(tmp_path, monkeypatch):
    monkeypatch.setattr(stock_media, "_validate_clip", lambda path: None)
    clip_url = "https://cdn.pixabay.com/video/123/medium.mp4"
    session = FakeSession([
        FakeResponse(
            payload={
                "hits": [{
                    "id": 456,
                    "user": "Pixabay creator",
                    "tags": "runner, mountain, trail, running",
                    "pageURL": "https://pixabay.com/videos/id-456/",
                    "videos": {
                        "medium": {
                            "url": clip_url,
                            "width": 1280,
                            "height": 720,
                        },
                    },
                }],
            },
            url="https://pixabay.com/api/videos/",
        ),
        FakeResponse(content=b"p" * 2048, url=clip_url),
    ])

    clip, reason = stock_media.fetch_stock_clip(
        "A runner on a mountain trail.",
        cache_dir=tmp_path,
        api_keys={"Pixabay": "key"},
        session=session,
    )

    assert reason is None
    assert clip.provider == "Pixabay"
    assert clip.creator == "Pixabay creator"
    assert clip.path.exists()


def test_pixabay_selects_the_clip_with_relevant_tags_instead_of_first_result():
    payload = {
        "hits": [
            {
                "id": 1,
                "tags": "guitar, music, concert",
                "videos": {
                    "large": {
                        "url": "https://cdn.pixabay.com/video/guitar.mp4",
                        "width": 1280,
                        "height": 720,
                    },
                },
            },
            {
                "id": 2,
                "tags": "cafe, coffee, drink, restaurant",
                "videos": {
                    "large": {
                        "url": "https://cdn.pixabay.com/video/cafe.mp4",
                        "width": 1280,
                        "height": 720,
                    },
                },
            },
        ],
    }

    match = stock_media._pixabay_match(
        payload,
        stock_media.search_keywords("A traveler practices ordering a drink at a cafe counter."),
    )

    assert match["video_id"] == "2"
    assert match["video_url"] == "https://cdn.pixabay.com/video/cafe.mp4"


def test_pixabay_rejects_results_without_a_matching_scene_tag():
    match = stock_media._pixabay_match(
        {
            "hits": [{
                "id": 1,
                "tags": "guitar, music, concert",
                "videos": {
                    "large": {
                        "url": "https://cdn.pixabay.com/video/guitar.mp4",
                        "width": 1280,
                        "height": 720,
                    },
                },
            }],
        },
        "spanish greeting phone",
    )

    assert match is None


def test_pixabay_rejects_trash_footage_even_with_several_shared_scene_words():
    match = stock_media._pixabay_match(
        {
            "hits": [{
                "id": 1,
                "tags": "plastic bottles, trash bag, papers, stack, recycling, garbage",
                "videos": {
                    "large": {
                        "url": "https://cdn.pixabay.com/video/trash-bag.mp4",
                        "width": 1280,
                        "height": 720,
                    },
                },
            }],
        },
        "bottle tossed sideways stack papers inside busy canvas bag",
    )

    assert match is None


def test_pixabay_fetch_skips_previously_used_video_and_keeps_both_clips_cached(tmp_path, monkeypatch):
    monkeypatch.setattr(stock_media, "_validate_clip", lambda path: None)
    clip_urls = [
        "https://cdn.pixabay.com/video/cafe-one.mp4",
        "https://cdn.pixabay.com/video/cafe-two.mp4",
    ]
    payload = {
        "hits": [
            {
                "id": 11,
                "user": "Creator one",
                "tags": "cafe, coffee, drink",
                "pageURL": "https://pixabay.com/videos/id-11/",
                "videos": {"large": {"url": clip_urls[0], "width": 1280, "height": 720}},
            },
            {
                "id": 22,
                "user": "Creator two",
                "tags": "cafe, coffee, drink",
                "pageURL": "https://pixabay.com/videos/id-22/",
                "videos": {"large": {"url": clip_urls[1], "width": 1280, "height": 720}},
            },
        ],
    }
    session = FakeSession([
        FakeResponse(payload=payload, url="https://pixabay.com/api/videos/"),
        FakeResponse(content=b"first clip " * 200, url=clip_urls[0]),
        FakeResponse(payload=payload, url="https://pixabay.com/api/videos/"),
        FakeResponse(content=b"second clip " * 200, url=clip_urls[1]),
    ])

    first, first_reason = stock_media.fetch_stock_clip(
        "VISUAL: A traveler orders coffee at a cafe.",
        cache_dir=tmp_path,
        api_keys={"Pixabay": "key"},
        session=session,
    )
    second, second_reason = stock_media.fetch_stock_clip(
        "VISUAL: A traveler orders coffee at a cafe.",
        cache_dir=tmp_path,
        api_keys={"Pixabay": "key"},
        session=session,
        exclude_video_ids={first.video_id},
    )

    assert first_reason is second_reason is None
    assert first.video_id == "11"
    assert second.video_id == "22"
    assert first.path != second.path
    assert first.path.read_bytes().startswith(b"first clip")
    assert second.path.read_bytes().startswith(b"second clip")
    assert len(session.calls) == 4


def test_missing_keys_fall_back_without_network_or_cache(tmp_path):
    clip, reason = stock_media.fetch_stock_clip(
        "A product on a desk.",
        cache_dir=tmp_path,
        api_keys={},
    )

    assert clip is None
    assert reason == "not configured"
    assert list(tmp_path.iterdir()) == []


def test_no_match_is_cached_for_24_hours(tmp_path):
    session = FakeSession([
        FakeResponse(payload={"videos": []}, url="https://api.pexels.com/videos/search"),
    ])

    first, first_reason = stock_media.fetch_stock_clip(
        "A person walking outside.",
        cache_dir=tmp_path,
        api_keys={"Pexels": "key"},
        session=session,
    )
    second, second_reason = stock_media.fetch_stock_clip(
        "A person walking outside.",
        cache_dir=tmp_path,
        api_keys={"Pexels": "key"},
        session=session,
    )

    assert first is second is None
    assert first_reason == second_reason == "no portrait clip matched"
    assert len(session.calls) == 1


def test_expired_stock_cache_entries_are_removed(tmp_path):
    metadata = tmp_path / "cache.json"
    clip_path = tmp_path / "cache.mp4"
    metadata.write_text(
        json.dumps({"matched": True, "cached_at": time.time() - stock_media.CACHE_TTL_SECONDS - 1}),
        encoding="utf-8",
    )
    clip_path.write_bytes(b"old clip")

    cached, value = stock_media._read_cache(metadata, clip_path)

    assert cached is False
    assert value is None
    assert not metadata.exists()
    assert not clip_path.exists()


def test_unreadable_download_is_rejected_and_not_left_in_the_cache(tmp_path, monkeypatch):
    clip_url = "https://videos.pexels.com/video-files/123/720/1280.mp4"
    session = FakeSession([
        FakeResponse(
            payload={
                "videos": [{
                    "id": 123,
                    "url": "https://www.pexels.com/video/person-walking-outside-123/",
                    "user": {"name": "Creator"},
                    "video_files": [{
                        "link": clip_url,
                        "width": 720,
                        "height": 1280,
                        "file_type": "video/mp4",
                    }],
                }],
            },
            url="https://api.pexels.com/videos/search",
        ),
        FakeResponse(content=b"x" * 2048, url=clip_url),
    ])
    monkeypatch.setattr(
        stock_media,
        "_validate_clip",
        lambda path: (_ for _ in ()).throw(ValueError("unreadable")),
    )

    clip, reason = stock_media.fetch_stock_clip(
        "A person walking outside.",
        cache_dir=tmp_path,
        api_keys={"Pexels": "key"},
        session=session,
    )

    assert clip is None
    assert reason == "stock provider unavailable"
    assert not list(tmp_path.glob("*.mp4"))
