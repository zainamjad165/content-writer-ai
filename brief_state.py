"""Convert briefs to the widget values used by the app form."""
from __future__ import annotations

from prompt import TONES, Brief, get_copy_type


def brief_to_state(brief: Brief) -> dict:
    """Form values (by widget key) that recreate a brief. Only valid choices are included."""
    ct = get_copy_type(brief.copy_type)
    values = {
        "copy_type_label": ct.label, "product": brief.product, "audience": brief.audience,
        "qualities": "\n".join(brief.qualities_clean), "offer": brief.offer,
        "pain_points": "\n".join(brief.pain_points_clean), "cta": brief.cta, "avoid": brief.avoid,
        "extra": brief.extra,
        "language": "English",
        "tones": [brief.tone] if brief.tone in TONES else [TONES[0]],
    }
    if brief.length in ct.lengths:
        values[f"{ct.key}_length"] = brief.length
    if brief.platform in ct.platforms:
        values[f"{ct.key}_platform"] = brief.platform
    if ct.formats and brief.format in ct.formats:
        values[f"{ct.key}_format"] = brief.format
    if ct.formats:
        values[f"{ct.key}_shots"] = brief.shots
    if ct.keywords_label:
        values[f"{ct.key}_keywords"] = brief.keywords
    for key, toggle in ct.toggles.items():
        values[f"{ct.key}_{key}"] = bool(brief.toggles.get(key, toggle.default))
    return values


def apply_brief(state, brief: Brief) -> None:
    for key, value in brief_to_state(brief).items():
        state[key] = value
