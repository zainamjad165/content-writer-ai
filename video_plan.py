"""Turn a written script into a plan for a video: what shows, for how long, with which words.

Pure logic with no network and no video work, so it is quick to test and the app can show the plan
before anything is made."""
from __future__ import annotations

import re
from dataclasses import dataclass

from exports import parse_shot_list
from prompt import Brief

MAX_SEGMENTS = 14
MAX_TOTAL_SECONDS = 90
MIN_SEGMENT_SECONDS = 1.0
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?\u061f\u06d4])\s+")

STOPWORDS = {
    "a", "an", "the", "and", "or", "of", "to", "in", "on", "at", "for", "with", "by", "from", "into",
    "onto", "over", "is", "are", "it", "its", "his", "her", "their", "them", "then", "while", "as",
    "up", "out", "off", "down", "across", "between", "next", "near", "behind", "through",
}
PRODUCT_WORDS = {"product", "packshot", "logo", "unboxing"}
SOURCE_CHOICES = ("Auto", "My product image", "AI illustration", "Text card")


@dataclass
class Segment:
    start: float
    end: float
    visual: str = ""
    voiceover: str = ""
    on_screen: str = ""
    kind: str = "lifestyle"            # "product", "cta" or "lifestyle"
    time_label: str = ""

    @property
    def duration(self) -> float:
        return max(self.end - self.start, MIN_SEGMENT_SECONDS)


def target_seconds(brief: Brief) -> int:
    match = re.match(r"\s*(\d+)\s*sec", brief.length or "", re.IGNORECASE)
    return min(int(match.group(1)), MAX_TOTAL_SECONDS) if match else 30


def stem(word: str) -> str:
    """Plural to singular, so 'shoes' matches 'shoe' but 'runner' does not match 'running'."""
    word = word.lower()
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 4 and word.endswith("es") and word[:-2].endswith(("s", "x", "z", "ch", "sh")):
        return word[:-2]
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def product_tokens(product: str) -> set:
    """The words (singular) that say 'this is the product itself'. Short words like 'car' are ignored
    because they appear everywhere."""
    return {stem(w) for w in re.findall(r"[a-z]+", (product or "").lower()) if len(w) >= 4 and w not in STOPWORDS}


def classify(segment: Segment, index: int, total: int, product: str) -> str:
    words = set(re.findall(r"[a-z]+", segment.visual.lower()))
    if index == total - 1:
        return "cta"
    if words & PRODUCT_WORDS or {stem(w) for w in words if len(w) >= 4} & product_tokens(product):
        return "product"
    return "lifestyle"


def _split_sentences(text: str) -> list:
    parts = [p.strip() for p in SENTENCE_SPLIT_RE.split(" ".join(text.split())) if p.strip()]
    return parts or [text.strip()]


def plan_segments(text: str, brief: Brief) -> list:
    """Segments from a shot list, or from plain voiceover text spread over the reel length."""
    if not (text or "").strip():
        return []
    shots = parse_shot_list(text)
    segments = []
    if shots:
        for shot in shots[:MAX_SEGMENTS]:
            nums = [int(n) for n in re.findall(r"\d+", shot["time"])]
            start, end = (nums + [0, 0])[:2]
            segments.append(
                Segment(
                    float(start),
                    float(end),
                    shot["visual"],
                    shot["voiceover"],
                    shot["on_screen"],
                    time_label=shot["time"],
                )
            )
    else:
        sentences = _split_sentences(text)[:MAX_SEGMENTS]
        total = float(target_seconds(brief))
        weights = [max(len(s.split()), 1) for s in sentences]
        clock = 0.0
        for sentence, weight in zip(sentences, weights):
            length = max(total * weight / sum(weights), 1.5)
            segments.append(Segment(clock, clock + length, "", sentence, sentence))
            clock += length
    for index, segment in enumerate(segments):
        segment.kind = classify(segment, index, len(segments), brief.product)
    return segments


def assign_sources(segments: list, n_images: int, overrides: dict | None = None,
                   illustrations: bool = False) -> list:
    """Choose an uploaded picture, scene-aware local illustration, or text card per segment."""
    overrides = overrides or {}
    out, image_count = [], 0
    for index, segment in enumerate(segments):
        choice = overrides.get(index, "Auto")
        if choice == "Text card":
            source = {"type": "card"}
        elif choice == "My product image":
            source = {"type": "image", "image_index": index % n_images} if n_images else {"type": "card"}
        elif choice == "AI illustration" and illustrations:
            source = {"type": "illustration"}
        elif choice == "Auto" and illustrations and segment.kind == "lifestyle":
            source = {"type": "illustration"}
        elif n_images:
            source = {"type": "image", "image_index": image_count % n_images}
            image_count += 1
        elif illustrations:
            source = {"type": "illustration"}
        else:
            source = {"type": "card"}
        out.append(source)
    return out


def final_durations(segments: list, audio_seconds: list | None = None, pad: float = 0.25,
                    fit_to_audio: bool = False) -> list:
    """Use planned timing, or actual narration timing when fit_to_audio is enabled."""
    durations = []
    for i, segment in enumerate(segments):
        length = segment.duration
        spoken = audio_seconds[i] if audio_seconds and i < len(audio_seconds) else 0
        if spoken:
            length = (max(spoken + pad, MIN_SEGMENT_SECONDS)
                      if fit_to_audio else max(length, spoken + pad))
        durations.append(round(length, 2))
    total = sum(durations)
    if total > MAX_TOTAL_SECONDS:
        scale = MAX_TOTAL_SECONDS / total
        durations = [max(round(d * scale, 2), MIN_SEGMENT_SECONDS) for d in durations]
    return durations
