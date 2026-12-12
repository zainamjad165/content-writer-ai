"""From a finished script to a video, using uploaded pictures or text cards."""
from __future__ import annotations

import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from prompt import Brief
from text_utils import tidy_text
from video_assets import AssetError, media_duration, synthesize, voice_for
from video_plan import assign_sources, final_durations, plan_segments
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


@dataclass
class VideoResult:
    path: Path
    seconds: float
    notes: list
    plan: list


def describe_source(source: dict) -> str:
    if source["type"] == "image":
        return f"Your product image {source['image_index'] + 1}"
    return "Text card"


def build_plan(request: VideoRequest) -> list:
    """What the video will contain, without making anything. Used to show the plan first."""
    segments = plan_segments(request.text, request.brief)
    sources = assign_sources(segments, len(request.images[:MAX_IMAGES]), request.overrides)
    return [{"index": i, "time": f"{s.start:g}-{s.end:g}s", "visual": s.visual, "voiceover": s.voiceover,
             "on_screen": s.on_screen, "kind": s.kind, "source": describe_source(src)}
            for i, (s, src) in enumerate(zip(segments, sources))]


def _texts(segment, captions: bool) -> tuple:
    """(big on-screen text, caption). Plain voiceover scripts only have captions."""
    if segment.on_screen and segment.on_screen != segment.voiceover:
        return segment.on_screen, (segment.voiceover if captions else "")
    return "", (segment.voiceover if captions else "")


def _resolve_segment_source(segment, source, brief: Brief, duration: float,
                            paths: list, captions: bool) -> dict:
    bg, bg_path = "card", None
    if source["type"] == "image":
        bg, bg_path = "image", paths[source["image_index"]]
    text, caption = _texts(segment, captions)
    return {"duration": duration, "bg": bg, "bg_path": bg_path, "text": text, "caption": caption,
            "voice": None, "card_title": brief.product}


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
    sources = assign_sources(segments, len(images), request.overrides)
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
    durations = final_durations(
        segments,
        lengths,
        fit_to_audio=voiceover_only,
    )

    # ---- 2. pictures and text cards
    say(0.2, "Preparing pictures and cards")
    paths = []
    for i, data in enumerate(images):
        paths.append(workdir / f"upload_{i}.bin")
        paths[-1].write_bytes(data)
    items = []
    for i, (segment, source) in enumerate(zip(segments, sources)):
        item = _resolve_segment_source(
            segment, source, brief, durations[i], paths, request.captions
        )
        item["voice"] = voices[i]
        items.append(item)

    # ---- 3. build it
    result = render_video(items, workdir / "video.mp4", workdir / "parts", ffmpeg_exe=exe,
                          progress=lambda f, m: say(0.35 + 0.65 * f, m))
    plan = [{"time": f"{s.start:g}-{s.end:g}s", "source": describe_source(src), "seconds": durations[i]}
            for i, (s, src) in enumerate(zip(segments, sources))]
    return VideoResult(result.path, result.seconds, notes, plan)
