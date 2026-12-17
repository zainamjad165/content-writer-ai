"""Fetch and cache portrait stock clips from free stock-video APIs."""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

import requests

from app_config import get_setting
from video_plan import stem

CACHE_TTL_SECONDS = 24 * 60 * 60
MAX_CLIP_BYTES = 40 * 1024 * 1024
MIN_VIDEO_HEIGHT = 720
REQUEST_TIMEOUT = (5, 15)
DEFAULT_CACHE_DIR = Path.home() / ".cache" / "content-writer-ai" / "stock"
STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "by", "for", "from", "in", "into", "is", "it",
    "of", "on", "or", "the", "then", "to", "with", "while", "camera", "close", "cut",
    "fade", "filming", "frame", "motion", "pan", "panning", "shot", "slow", "view", "wide",
    "zoom", "zooms", "product", "scene", "visual", "background", "badge", "logo", "through",
    "launch", "beginner", "beginners", "practice", "practices", "practicing", "practise",
    "practises", "practising", "lesson", "lessons", "course", "courses", "short", "simple",
    "using", "use", "uses", "playing",
    "out", "onto", "inside", "busy", "smoothly",
}
CONTRADICTORY_CONTEXT_TERMS = {
    "disposal", "dumpster", "garbage", "landfill", "litter", "recycle", "recycling",
    "rubbish", "trash", "waste",
}


@dataclass(frozen=True)
class StockClip:
    path: Path
    provider: str
    creator: str
    page_url: str
    video_id: str
    query: str


def search_keywords(visual: str) -> str:
    """Reduce a visual direction to a short, provider-friendly subject/action query."""
    visual = re.sub(r"^\s*VISUAL\s*:\s*", "", str(visual or ""), flags=re.IGNORECASE)
    visual = re.sub(r"\b(?:close[- ]?up|wide[- ]?angle|medium[- ]?shot|establishing[- ]?shot)\b", " ", visual, flags=re.IGNORECASE)
    words = re.findall(r"[a-z0-9]+", visual.lower())
    keywords = [word for word in words if word not in STOPWORDS and len(word) > 1]
    return " ".join(keywords[:10])[:100].strip()


def _cache_paths(cache_dir: Path, provider: str, query: str) -> tuple[Path, Path]:
    digest = hashlib.sha256(f"{provider}\0{query.lower()}".encode("utf-8")).hexdigest()
    return cache_dir / f"{digest}.json", cache_dir / f"{digest}.mp4"


def _clip_cache_path(cache_dir: Path, provider: str, video_id: str) -> Path:
    digest = hashlib.sha256(f"{provider}\0{video_id}".encode("utf-8")).hexdigest()
    return cache_dir / f"{digest}.mp4"


def _provider_exclusions(excluded_video_ids: set[str], provider: str) -> set[str]:
    prefix = f"{provider}:"
    return {
        video_id[len(prefix):] if video_id.startswith(prefix) else video_id
        for video_id in excluded_video_ids
        if ":" not in video_id or video_id.startswith(prefix)
    }


def _read_cache(metadata_path: Path, clip_path: Path) -> tuple[bool, dict | None]:
    if not metadata_path.exists():
        return False, None
    try:
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        age = time.time() - float(metadata["cached_at"])
        cached_clip_name = metadata.get("clip_file")
        cached_clip_path = (
            metadata_path.parent / cached_clip_name
            if isinstance(cached_clip_name, str) and Path(cached_clip_name).name == cached_clip_name
            else clip_path
        )
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError):
        metadata_path.unlink(missing_ok=True)
        clip_path.unlink(missing_ok=True)
        return False, None
    if age >= CACHE_TTL_SECONDS:
        metadata_path.unlink(missing_ok=True)
        cached_clip_path.unlink(missing_ok=True)
        if cached_clip_path != clip_path:
            clip_path.unlink(missing_ok=True)
        return False, None
    if metadata.get("matched") and not cached_clip_path.exists():
        return True, metadata
    return True, metadata


def _write_cache(metadata_path: Path, metadata: dict) -> None:
    temporary_path = metadata_path.with_name(
        f"{metadata_path.stem}.{uuid.uuid4().hex}.tmp",
    )
    try:
        temporary_path.write_text(
            json.dumps({**metadata, "cached_at": time.time()}),
            encoding="utf-8",
        )
        temporary_path.replace(metadata_path)
    finally:
        temporary_path.unlink(missing_ok=True)


def _trusted_url(url: str, provider: str) -> bool:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https":
        return False
    if provider == "Pexels":
        return host == "pexels.com" or host.endswith(".pexels.com")
    return host == "pixabay.com" or host.endswith(".pixabay.com")


def _valid_page_url(url: str, provider: str, fallback: str) -> str:
    return url if _trusted_url(url, provider) else fallback


def _portrait_file(files: list[dict], *, allow_landscape: bool = False) -> dict | None:
    candidates = []
    for file in files:
        if not isinstance(file, dict):
            continue
        try:
            width, height = int(file.get("width", 0)), int(file.get("height", 0))
        except (TypeError, ValueError):
            continue
        url = str(file.get("link") or file.get("url") or "")
        file_type = str(file.get("file_type") or "video/mp4").lower()
        if (
            width <= 0
            or height < MIN_VIDEO_HEIGHT
            or (height <= width and not allow_landscape)
            or file_type != "video/mp4"
            or not url
        ):
            continue
        landscape_penalty = int(height <= width)
        candidates.append((landscape_penalty, abs(height - 1080), -height, file, url))
    if not candidates:
        return None
    _, _, _, file, url = min(candidates, key=lambda item: (item[0], item[1], item[2]))
    return {**file, "url": url}


def _words(text: str) -> set[str]:
    return {
        stem(word) for word in re.findall(r"[a-z0-9]+", str(text or "").lower())
        if word not in STOPWORDS and len(word) > 1
    }


def _match_score(query_words: set[str], candidate_words: set[str]) -> int:
    overlap = query_words & candidate_words
    has_contradictory_context = bool(candidate_words & CONTRADICTORY_CONTEXT_TERMS)
    query_requests_context = bool(query_words & CONTRADICTORY_CONTEXT_TERMS)
    if has_contradictory_context and not query_requests_context:
        return 0
    if not query_words or len(overlap) < 2:
        return 0
    if len(overlap) / len(query_words) < 0.35:
        return 0
    return len(overlap)


def _pexels_match(
    payload: dict,
    query: str,
    excluded_video_ids: set[str] | None = None,
) -> dict | None:
    excluded_video_ids = excluded_video_ids or set()
    query_words = _words(query)
    matches = []
    for video in payload.get("videos") or []:
        if not isinstance(video, dict):
            continue
        video_id = str(video.get("id") or "")
        if video_id and video_id in excluded_video_ids:
            continue
        score = _match_score(query_words, _words(urlparse(str(video.get("url") or "")).path))
        if not score:
            continue
        video_file = _portrait_file(video.get("video_files") or [])
        if not video_file:
            continue
        video_url = str(video.get("url") or "https://www.pexels.com/videos/")
        user = video.get("user")
        matches.append((score, {
            "video_url": video_file["url"],
            "creator": str(user.get("name") or "Pexels contributor")
            if isinstance(user, dict)
            else "Pexels contributor",
            "page_url": _valid_page_url(video_url, "Pexels", "https://www.pexels.com/videos/"),
            "video_id": video_id,
        }))
    return max(matches, key=lambda match: match[0])[1] if matches else None


def _pixabay_match(
    payload: dict,
    query: str,
    excluded_video_ids: set[str] | None = None,
) -> dict | None:
    query_words = _words(query)
    excluded_video_ids = excluded_video_ids or set()
    matches = []
    for video in payload.get("hits") or []:
        if not isinstance(video, dict):
            continue
        video_id = str(video.get("id") or "")
        if video_id and video_id in excluded_video_ids:
            continue
        score = _match_score(query_words, _words(video.get("tags", "")))
        if not score:
            continue
        files = video.get("videos") or {}
        video_file = _portrait_file(
            [file for file in files.values() if isinstance(file, dict)],
            allow_landscape=True,
        )
        if not video_file:
            continue
        matches.append((score, {
            "video_url": video_file["url"],
            "creator": str(video.get("user") or "Pixabay contributor"),
            "page_url": _valid_page_url(
                str(video.get("pageURL") or ""),
                "Pixabay",
                "https://pixabay.com/videos/",
            ),
            "video_id": video_id,
        }))
    return max(matches, key=lambda match: match[0])[1] if matches else None


def _response_json(session, url: str, **kwargs) -> dict:
    response = session.get(url, timeout=REQUEST_TIMEOUT, **kwargs)
    try:
        response.raise_for_status()
        payload = response.json()
    finally:
        response.close()
    if not isinstance(payload, dict):
        raise ValueError("The stock API returned an invalid response.")
    return payload


def _search_provider(
    session,
    provider: str,
    api_key: str,
    query: str,
    excluded_video_ids: set[str] | None = None,
) -> dict | None:
    excluded_video_ids = excluded_video_ids or set()
    if provider == "Pexels":
        payload = _response_json(
            session,
            "https://api.pexels.com/videos/search",
            headers={"Authorization": api_key},
            params={
                "query": query,
                "orientation": "portrait",
                "size": "medium",
                "per_page": 8,
            },
        )
        return _pexels_match(payload, query, excluded_video_ids)
    payload = _response_json(
        session,
        "https://pixabay.com/api/videos/",
        params={
            "key": api_key,
            "q": query,
            "safesearch": "true",
            "per_page": 12,
        },
    )
    return _pixabay_match(payload, query, excluded_video_ids)


def _download_clip(session, provider: str, url: str, clip_path: Path) -> None:
    if not _trusted_url(url, provider):
        raise ValueError("The stock provider returned an unsupported video URL.")
    response = session.get(url, timeout=REQUEST_TIMEOUT, stream=True)
    temporary_path = clip_path.with_name(f"{clip_path.stem}.{uuid.uuid4().hex}.part")
    try:
        response.raise_for_status()
        if not _trusted_url(str(getattr(response, "url", url) or url), provider):
            raise ValueError("The stock provider redirected to an unsupported video URL.")
        content_length = response.headers.get("Content-Length")
        if content_length and int(content_length) > MAX_CLIP_BYTES:
            raise ValueError("The stock clip is too large to download.")
        total = 0
        with temporary_path.open("wb") as target:
            for chunk in response.iter_content(chunk_size=64 * 1024):
                if not chunk:
                    continue
                total += len(chunk)
                if total > MAX_CLIP_BYTES:
                    raise ValueError("The stock clip is too large to download.")
                target.write(chunk)
        if total < 1024:
            raise ValueError("The stock provider returned an empty video.")
        temporary_path.replace(clip_path)
    finally:
        response.close()
        temporary_path.unlink(missing_ok=True)


def _validate_clip(path: Path) -> None:
    import imageio_ffmpeg

    try:
        result = subprocess.run(
            [
                imageio_ffmpeg.get_ffmpeg_exe(),
                "-hide_banner",
                "-loglevel",
                "error",
                "-i",
                str(path),
                "-map",
                "0:v:0",
                "-frames:v",
                "1",
                "-f",
                "null",
                "-",
            ],
            capture_output=True,
            text=True,
            timeout=20,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise ValueError("The stock provider returned an unreadable video.") from error
    if result.returncode:
        raise ValueError("The stock provider returned an unreadable video.")


def _provider_clip(
    session,
    provider: str,
    api_key: str,
    query: str,
    cache_dir: Path,
    excluded_video_ids: set[str] | None = None,
) -> tuple[StockClip | None, str | None]:
    excluded_video_ids = _provider_exclusions(excluded_video_ids or set(), provider)
    metadata_path, legacy_clip_path = _cache_paths(cache_dir, provider, query)
    cached, metadata = _read_cache(metadata_path, legacy_clip_path)
    if cached and metadata:
        if not metadata.get("matched"):
            return None, "no portrait clip matched"
        match = metadata
        if match.get("video_id") and match["video_id"] in excluded_video_ids:
            cached = False
    if not cached:
        match = _search_provider(
            session,
            provider,
            api_key,
            query,
            excluded_video_ids,
        )
        if not match:
            if not excluded_video_ids:
                _write_cache(metadata_path, {"matched": False, "query": query})
            return None, "no portrait clip matched"
        if not _trusted_url(match["video_url"], provider):
            return None, "provider returned an unsupported video URL"
        clip_path = _clip_cache_path(cache_dir, provider, match["video_id"])
        _write_cache(
            metadata_path,
            {
                "matched": True,
                "provider": provider,
                "query": query,
                "clip_file": clip_path.name,
                **match,
            },
        )
    else:
        clip_name = metadata.get("clip_file")
        clip_path = (
            metadata_path.parent / clip_name
            if isinstance(clip_name, str) and Path(clip_name).name == clip_name
            else legacy_clip_path
        )
    if not clip_path.exists():
        _download_clip(session, provider, match["video_url"], clip_path)
    try:
        _validate_clip(clip_path)
    except ValueError:
        clip_path.unlink(missing_ok=True)
        metadata_path.unlink(missing_ok=True)
        raise
    return StockClip(
        path=clip_path,
        provider=provider,
        creator=match["creator"],
        page_url=match["page_url"],
        video_id=match["video_id"],
        query=query,
    ), None


def fetch_stock_clip(
    visual: str,
    *,
    duration: float = 1.0,
    cache_dir: Path | None = None,
    api_keys: dict[str, str] | None = None,
    session=None,
    exclude_video_ids: set[str] | None = None,
) -> tuple[StockClip | None, str | None]:
    """Fetch one portrait MP4, preferring Pexels and falling back to Pixabay."""
    del duration
    query = search_keywords(visual)
    if not query:
        return None, "empty visual direction"
    if api_keys is None:
        api_keys = configured_api_keys()
    excluded_video_ids = {
        str(video_id) for video_id in (exclude_video_ids or set()) if video_id
    }
    configured = [
        (provider, str(api_keys.get(provider) or "").strip())
        for provider in ("Pexels", "Pixabay")
        if str(api_keys.get(provider) or "").strip()
    ]
    if not configured:
        return None, "not configured"

    cache_dir = Path(cache_dir) if cache_dir else DEFAULT_CACHE_DIR
    cache_dir.mkdir(parents=True, exist_ok=True)
    client = session
    owns_session = client is None
    if owns_session:
        client = requests.Session()
    errors = []
    try:
        for provider, api_key in configured:
            try:
                clip, reason = _provider_clip(
                    client,
                    provider,
                    api_key,
                    query,
                    cache_dir,
                    excluded_video_ids,
                )
            except (requests.RequestException, OSError, TypeError, ValueError):
                errors.append(provider)
                continue
            if clip:
                return clip, None
            if reason == "no portrait clip matched":
                continue
            errors.append(provider)
    finally:
        if owns_session:
            client.close()
    if errors:
        return None, "stock provider unavailable"
    return None, "no portrait clip matched"


def configured_api_keys() -> dict[str, str]:
    return {
        "Pexels": get_setting("PEXELS_API_KEY").strip(),
        "Pixabay": get_setting("PIXABAY_API_KEY").strip(),
    }
