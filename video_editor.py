"""Editable storyboard state and conversion back to the video pipeline's shot-list format."""
from __future__ import annotations

from dataclasses import dataclass
from uuid import uuid4

from prompt import Brief
from video_plan import MAX_SEGMENTS, MAX_TOTAL_SECONDS, plan_segments

DEFAULT_SCENE_SECONDS = 1


@dataclass
class EditableScene:
    scene_id: str
    seconds: int
    visual: str
    voiceover: str
    on_screen: str
    caption: str
    source: str = "Auto"
    script_start: int | None = None
    script_end: int | None = None


def new_scene() -> EditableScene:
    return EditableScene(
        scene_id=uuid4().hex[:12],
        seconds=DEFAULT_SCENE_SECONDS,
        visual="",
        voiceover="",
        on_screen="",
        caption="",
    )


def initial_scenes(text: str, brief: Brief) -> list[EditableScene]:
    return [
        EditableScene(
            scene_id=uuid4().hex[:12],
            seconds=DEFAULT_SCENE_SECONDS,
            visual=segment.visual,
            voiceover=segment.voiceover,
            on_screen=segment.on_screen,
            caption=segment.voiceover,
            script_start=int(segment.start),
            script_end=int(segment.end),
        )
        for segment in plan_segments(text, brief)
    ]


def scene_edits_changed(scenes: list[EditableScene], original: list[EditableScene]) -> bool:
    def values(items: list[EditableScene]) -> list[tuple]:
        return [
            (scene.seconds, scene.visual, scene.voiceover, scene.on_screen, scene.caption, scene.source)
            for scene in items
        ]

    return values(scenes) != values(original)


def serialize_scenes(scenes: list[EditableScene]) -> str:
    if not scenes:
        raise ValueError("Add at least one scene before building the video.")
    if len(scenes) > MAX_SEGMENTS:
        raise ValueError(f"A video can contain at most {MAX_SEGMENTS} scenes.")

    if any(
        not isinstance(scene.seconds, int) or isinstance(scene.seconds, bool) or scene.seconds < 1
        for scene in scenes
    ):
        raise ValueError("Each scene must be at least one whole second long.")
    durations = []
    for scene in scenes:
        script_duration = (
            scene.script_end - scene.script_start
            if scene.script_start is not None
            and scene.script_end is not None
            and scene.script_end > scene.script_start
            else None
        )
        durations.append(
            script_duration
            if scene.seconds == DEFAULT_SCENE_SECONDS and script_duration is not None
            else scene.seconds
        )
    total = sum(durations)
    if total > MAX_TOTAL_SECONDS:
        raise ValueError(f"Scene durations cannot total more than {MAX_TOTAL_SECONDS} seconds.")

    lines, start = [], 0

    def clean(value: str) -> str:
        return " ".join((value or "").split())

    for scene, duration in zip(scenes, durations):
        fields = (scene.visual, scene.voiceover, scene.on_screen, scene.caption)
        if not any((value or "").strip() for value in fields):
            raise ValueError("Each scene needs a visual direction, voiceover, on-screen text, or caption.")
        if start == 0:
            segment_start = scene.script_start if scene.script_start == 0 else 0
        elif (
            scene.seconds == DEFAULT_SCENE_SECONDS
            and scene.script_start is not None
            and scene.script_start >= start
        ):
            segment_start = scene.script_start
        else:
            segment_start = start
        end = segment_start + duration
        if end > MAX_TOTAL_SECONDS:
            raise ValueError(f"Scene durations cannot total more than {MAX_TOTAL_SECONDS} seconds.")
        lines.extend((
            f"{segment_start}-{end}s",
            f"VISUAL: {clean(scene.visual)}",
            f"VOICEOVER: {clean(scene.voiceover)}",
            f"ON-SCREEN TEXT: {clean(scene.on_screen)}",
            "",
        ))
        start = end
    return "\n".join(lines).strip()
