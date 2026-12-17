"""From a finished script to a video, using uploaded pictures or text cards."""
from __future__ import annotations

import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import requests
import stock_media
from prompt import Brief
from video_assets import AssetError, media_duration, synthesize, voice_for
from video_plan import MAX_TOTAL_SECONDS, assign_sources, final_durations, plan_segments
from video_render import RenderError, default_ffmpeg, render_video

MAX_IMAGES = 6


@dataclass
class VideoRequest:
    text: str
    brief: Brief
    images: list = field(default_factory=list)          # raw bytes of the customer's pictures
    voice: bool = True
    voice_gender: str = "Female"
    captions: bool = True
    overrides: dict = field(default_factory=dict)       # segment index -> "My product image" etc.
    voice_name: str = ""                                # explicit Edge voice; blank keeps old default
    voice_rate: str = "+0%"                             # speed passed to edge-tts
    illustrations: bool = False                        # scene-aware local illustrations, no image API
    caption_overrides: dict = field(default_factory=dict)  # segment index -> caption, including ""
    preserve_scene_timing: bool = False                 # edited storyboard durations are minimums
    stock_videos: bool = True                            # fetch free stock B-roll automatically


@dataclass
class VideoResult:
    path: Path
    seconds: float
    notes: list
    plan: list
    credits: list = field(default_factory=list)


def describe_source(source: dict) -> str:
    if source["type"] == "video":
        return f"{source['provider']} stock footage"
    if source["type"] == "image":
        return f"Your product image {source['image_index'] + 1}"
    if source["type"] == "illustration":
        return "Free scene-aware illustration"
    if source["type"] == "endcard":
        return "Branded closing card"
    return "Text card"


def build_plan(request: VideoRequest) -> list:
    """What the video will contain, without making anything. Used to show the plan first."""
    segments = plan_segments(request.text, request.brief)
    sources = assign_sources(
        segments, len(request.images[:MAX_IMAGES]), request.overrides, request.illustrations,
    )
    stock_configured = (
        request.stock_videos
        and any(stock_media.configured_api_keys().values())
    )
    plan = []
    for index, (segment, source) in enumerate(zip(segments, sources)):
        automatic_stock = (
            stock_configured
            and segment.kind != "cta"
            and bool(segment.visual.strip())
            and source["type"] != "image"
            and request.overrides.get(index, "Auto") == "Auto"
        )
        display_source = (
            {"type": "endcard"}
            if segment.kind == "cta"
            else source
        )
        plan.append({
            "index": index,
            "time": f"{segment.start:g}-{segment.end:g}s",
            "visual": segment.visual,
            "voiceover": segment.voiceover,
            "on_screen": segment.on_screen,
            "kind": segment.kind,
            "source": (
                "Automatic stock footage or local fallback"
                if automatic_stock
                else describe_source(display_source)
            ),
        })
    return plan


def _texts(segment, captions: bool) -> tuple:
    """(big on-screen text, caption). Plain voiceover scripts only have captions."""
    if segment.on_screen:
        if segment.on_screen == segment.voiceover and captions:
            return "", segment.voiceover
        if not segment.visual:
            return "", (segment.voiceover if captions else "")
        return segment.on_screen, (segment.voiceover if captions else "")
    return "", (segment.voiceover if captions else "")


def _resolve_segment_source(segment, source, brief: Brief, duration: float,
                            paths: list, captions: bool, caption_override=None,
                            stock_clip=None) -> dict:
    bg, bg_path = "card", None
    if segment.kind == "cta":
        bg = "endcard"
        if source["type"] == "image":
            bg_path = paths[source["image_index"]]
    elif stock_clip:
        bg, bg_path = "video", stock_clip.path
    elif source["type"] == "image":
        bg, bg_path = "image", paths[source["image_index"]]
    elif source["type"] == "illustration":
        bg = "illustration"
    text, caption = _texts(segment, captions)
    if captions and caption_override is not None:
        caption = caption_override
    qualities = brief.qualities or []
    item = {
        "duration": duration,
        "bg": bg,
        "bg_path": bg_path,
        "text": text,
        "caption": caption,
        "visual": segment.visual or segment.voiceover,
        "voice": None,
        "card_title": brief.product,
        "card_benefit": str(qualities[0]) if qualities else "",
        "time_label": segment.time_label or f"{segment.start:g}-{segment.end:g}s",
        "scene_kind": segment.kind,
    }
    if stock_clip:
        item["stock_credit"] = {
            "provider": stock_clip.provider,
            "creator": stock_clip.creator,
            "page_url": stock_clip.page_url,
            "video_id": stock_clip.video_id,
            "query": stock_clip.query,
        }
    return item


def make_video(request: VideoRequest, workdir: Path | None = None, *, tts=None,
               ffmpeg_exe=None, progress=None) -> VideoResult:
    owns_workdir = workdir is None
    workdir = Path(workdir) if workdir else Path(tempfile.mkdtemp(prefix="video_"))
    workdir.mkdir(parents=True, exist_ok=True)
    try:
        return _make_video(request, workdir, tts, ffmpeg_exe, progress)
    except Exception:
        if owns_workdir:                      # nothing is left behind when it fails
            shutil.rmtree(workdir, ignore_errors=True)
        raise


def _make_video(request, workdir, tts, ffmpeg_exe, progress) -> VideoResult:
    exe = ffmpeg_exe or default_ffmpeg()
    brief, images = request.brief, request.images[:MAX_IMAGES]
    segments = plan_segments(request.text, brief)
    if not segments:
        raise RenderError("The script has nothing to turn into a video.")
    sources = assign_sources(segments, len(images), request.overrides, request.illustrations)
    notes = []
    say = progress or (lambda fraction, message: None)

    # ---- 1. voiceover (all or nothing, so the sound is never half there)
    voices, lengths = [None] * len(segments), None
    if request.voice:
        say(0.02, "Recording the voiceover")
        speech = [s.voiceover for s in segments]
        if speech:
            try:
                voice_name = request.voice_name or voice_for("English", request.voice_gender)
                for i, line in enumerate(speech):
                    if line.strip():
                        voices[i] = synthesize(
                            line,
                            voice_name,
                            workdir / f"voice_{i}.mp3",
                            rate=request.voice_rate,
                            tts_func=tts,
                        )
                lengths = [media_duration(v, exe) if v else 0 for v in voices]
            except AssetError as error:
                voices, lengths = [None] * len(segments), None
                notes.append(f"No voiceover: {error} The video has captions only.")
    voiceover_only = all(not segment.visual.strip() for segment in segments)
    if request.preserve_scene_timing and lengths is not None:
        required = [
            max(segment.duration, audio_length + 0.25)
            for segment, audio_length in zip(segments, lengths)
        ]
        if sum(required) > MAX_TOTAL_SECONDS:
            raise RenderError(
                f"The edited storyboard and voiceover exceed {MAX_TOTAL_SECONDS} seconds. "
                "Shorten the narration or reduce the scene durations."
            )
    durations = final_durations(
        segments,
        lengths,
        fit_to_audio=voiceover_only and not request.preserve_scene_timing,
    )
    extended = [
        index + 1
        for index, (segment, duration) in enumerate(zip(segments, durations))
        if request.preserve_scene_timing and duration > segment.duration + 0.01
    ]
    if extended:
        notes.append(
            "Voiceover extended scene(s) "
            + ", ".join(map(str, extended))
            + f" beyond their selected lengths (planned {sum(s.duration for s in segments):.1f}s, "
            + f"rendered {sum(durations):.1f}s). Shorten those voiceover lines or increase their durations."
        )

    # ---- 2. Stock footage and local visual fallbacks
    stock_clips = [None] * len(segments)
    stock_reasons = {}
    api_keys = stock_media.configured_api_keys() if request.stock_videos else {}
    configured_stock = any(api_keys.values())
    if request.stock_videos and configured_stock:
        say(0.2, "Finding matching free stock footage")
        used_video_ids = set()
        for index, (segment, source) in enumerate(zip(segments, sources)):
            if (
                segment.kind == "cta"
                or not segment.visual.strip()
                or source["type"] == "image"
                or request.overrides.get(index, "Auto") != "Auto"
            ):
                continue
            try:
                clip, reason = stock_media.fetch_stock_clip(
                    segment.visual,
                    duration=durations[index],
                    api_keys=api_keys,
                    exclude_video_ids=set(used_video_ids),
                )
            except (OSError, requests.RequestException, TypeError, ValueError):
                clip, reason = None, "stock provider unavailable"
            clip_identity = (
                f"{clip.provider}:{clip.video_id}"
                if clip and clip.video_id
                else ""
            )
            if clip_identity and clip_identity in used_video_ids:
                clip, reason = None, "duplicate clip"
            elif clip_identity:
                used_video_ids.add(clip_identity)
            stock_clips[index] = clip
            if not clip:
                stock_reasons[index] = reason or "no matching footage"
    elif request.stock_videos:
        stock_reasons = {
            index: "not configured"
            for index, (segment, source) in enumerate(zip(segments, sources))
            if segment.kind != "cta"
            and segment.visual.strip()
            and source["type"] != "image"
            and request.overrides.get(index, "Auto") == "Auto"
        }

    if stock_reasons:
        failed_scenes = ", ".join(str(index + 1) for index in stock_reasons)
        if not configured_stock:
            notes.append(
                "Stock footage API keys are not configured. Local visuals were used for "
                f"scene(s) {failed_scenes}; add PEXELS_API_KEY or PIXABAY_API_KEY to enable stock footage."
            )
        else:
            notes.append(
                "No matching stock footage was available for scene(s) "
                f"{failed_scenes}. Local visuals were used instead."
            )

    # ---- 3. pictures and text cards
    say(0.2, "Preparing pictures and illustrations")
    paths = []
    for i, data in enumerate(images):
        paths.append(workdir / f"upload_{i}.bin")
        paths[-1].write_bytes(data)
    items = []
    render_sources = []
    credits = []
    for i, (segment, source) in enumerate(zip(segments, sources)):
        stock_clip = stock_clips[i]
        item = _resolve_segment_source(
            segment,
            source,
            brief,
            durations[i],
            paths,
            request.captions,
            request.caption_overrides.get(i),
            stock_clip,
        )
        item["voice"] = voices[i]
        items.append(item)
        if stock_clip:
            source = {
                "type": "video",
                "provider": stock_clip.provider,
                "creator": stock_clip.creator,
                "page_url": stock_clip.page_url,
                "video_id": stock_clip.video_id,
                "query": stock_clip.query,
            }
            credit = {
                "provider": stock_clip.provider,
                "creator": stock_clip.creator,
                "page_url": stock_clip.page_url,
            }
            if credit not in credits:
                credits.append(credit)
        render_sources.append(
            {"type": "endcard"}
            if segment.kind == "cta"
            else source
        )

    # ---- 4. build it
    result = render_video(items, workdir / "video.mp4", workdir / "parts", ffmpeg_exe=exe,
                          progress=lambda f, m: say(0.35 + 0.65 * f, m))
    plan = [{"time": f"{s.start:g}-{s.end:g}s", "source": describe_source(src), "seconds": durations[i]}
            for i, (s, src) in enumerate(zip(segments, render_sources))]
    return VideoResult(result.path, result.seconds, notes, plan, credits)
