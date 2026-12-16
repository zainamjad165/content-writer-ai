"""Editable storyboard state and conversion back to the video pipeline's shot-list format."""
from __future__ import annotations

from dataclasses import dataclass
from uuid import uuid4

from prompt import Brief
from video_plan import MAX_SEGMENTS, MAX_TOTAL_SECONDS, plan_segments


@dataclass
class EditableScene:
    scene_id: str
    seconds: int
    visual: str
    voiceover: str
    on_screen: str
    caption: str
    source: str = "Auto"


def initial_scenes(text: str, brief: Brief) -> list[EditableScene]:
    scenes = [
        EditableScene(
            scene_id=uuid4().hex[:12],
            seconds=max(1, int(round(segment.duration))),
            visual=segment.visual,
            voiceover=segment.voiceover,
            on_screen=segment.on_screen,
            caption=segment.voiceover,
        )
        for segment in plan_segments(text, brief)
    ]
    total = sum(scene.seconds for scene in scenes)
    if total > MAX_TOTAL_SECONDS:
        for scene in sorted(scenes, key=lambda item: item.seconds, reverse=True):
            reduction = min(scene.seconds - 1, total - MAX_TOTAL_SECONDS)
            scene.seconds -= reduction
            total -= reduction
            if total <= MAX_TOTAL_SECONDS:
                break
    return scenes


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
    total = sum(scene.seconds for scene in scenes)
    if total > MAX_TOTAL_SECONDS:
        raise ValueError(f"Scene durations cannot total more than {MAX_TOTAL_SECONDS} seconds.")

    lines, start = [], 0

    def clean(value: str) -> str:
        return " ".join((value or "").split())

    for scene in scenes:
        fields = (scene.visual, scene.voiceover, scene.on_screen, scene.caption)
        if not any((value or "").strip() for value in fields):
            raise ValueError("Each scene needs a visual direction, voiceover, on-screen text, or caption.")
        end = start + scene.seconds
        lines.extend((
            f"{start}-{end}s",
            f"VISUAL: {clean(scene.visual)}",
            f"VOICEOVER: {clean(scene.voiceover)}",
            f"ON-SCREEN TEXT: {clean(scene.on_screen)}",
            "",
        ))
        start = end
    return "\n".join(lines).strip()
