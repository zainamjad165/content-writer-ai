import csv
import io
import sys
from dataclasses import fields
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from brief_state import brief_to_state
from exports import history_csv, parse_shot_list, summary_lines, to_docx, to_markdown, to_text
from feedback import brief_lines
from prompt import Brief, LOCALIZATION_CHOICES, build_prompt

SHOT = """0-3s
VISUAL: Runner slams a shoe on a wet rock.
VOICEOVER: This rock ends most runs.
ON-SCREEN TEXT: WET ROCK TEST

3-10s
VISUAL: Slow motion close-up
of the sole gripping.
VOICEOVER: No slip, no wobble.
ON-SCREEN TEXT: GRIP | HOLDS"""

PLAIN = "Would your desk survive a workday?\n\nMine never did. Free shipping this week."


def shot_brief(**kw):
    base = dict(product="Trail shoes", audience="Runners", qualities=["Grips"], copy_type="script",
                format="Shot-by-shot (timestamps)", length="30 seconds", platform="Instagram Reels",
                tone="Funny", offer="20% off")
    base.update(kw)
    return Brief(**base)


def items():
    return [{"text": SHOT, "note": "Funny", "brief": shot_brief()},
            {"text": PLAIN, "note": "", "brief": shot_brief(format="Voiceover only", tone="Friendly")}]


def test_parse_shot_list_reads_every_field_and_joins_wrapped_lines():
    segments = parse_shot_list(SHOT)
    assert [s["time"] for s in segments] == ["0-3s", "3-10s"]
    assert segments[0] == {"time": "0-3s", "visual": "Runner slams a shoe on a wet rock.",
                           "voiceover": "This rock ends most runs.", "on_screen": "WET ROCK TEST"}
    assert segments[1]["visual"] == "Slow motion close-up of the sole gripping."


def test_parse_shot_list_returns_nothing_for_other_text():
    assert parse_shot_list(PLAIN) == []
    assert parse_shot_list("VISUAL: before any timestamp\n0-3s") != [] and \
        parse_shot_list("VISUAL: before any timestamp")  == []


def test_parse_shot_list_accepts_en_dash_timestamps():
    assert parse_shot_list("0\u20133s\nVISUAL: x\nVOICEOVER: y\nON-SCREEN TEXT: z")[0]["time"] == "0\u20133s"


def test_summary_lines_list_the_brief():
    lines = summary_lines(shot_brief())
    assert "Product: Trail shoes" in lines and "Tone: Funny" in lines and "Offer: 20% off" in lines
    assert "Format: Shot-by-shot (timestamps)" in lines


def test_text_export_has_every_version_with_its_details():
    text = to_text(items(), shot_brief())
    assert "Version 1 (Funny)" in text and "Version 2\n" in text
    assert "Product: Trail shoes" in text and SHOT in text and "Mine never did." in text
    assert text.endswith("\n")


def test_markdown_export_turns_shot_lists_into_a_table_and_escapes_pipes():
    md = to_markdown(items(), shot_brief())
    assert "| Time | Visual / camera | Voiceover | On-screen text |" in md
    assert "| 0-3s | Runner slams a shoe on a wet rock. | This rock ends most runs. | WET ROCK TEST |" in md
    assert "GRIP \\| HOLDS" in md
    assert "Mine never did. Free shipping this week." in md           # plain copy stays text


def test_word_export_has_headings_a_shot_table_and_paragraphs():
    from docx import Document
    data = to_docx(items(), shot_brief())
    doc = Document(io.BytesIO(data))
    headings = [p.text for p in doc.paragraphs if p.style.name.startswith("Heading")]
    assert "Version 1 (Funny)" in headings and "Version 2" in headings
    assert len(doc.tables) == 1
    rows = [[c.text for c in row.cells] for row in doc.tables[0].rows]
    assert rows[0] == ["Time", "Visual / camera", "Voiceover", "On-screen text"]
    assert rows[1] == ["0-3s", "Runner slams a shoe on a wet rock.", "This rock ends most runs.", "WET ROCK TEST"]
    texts = [p.text for p in doc.paragraphs]
    assert "Would your desk survive a workday?" in texts and "Mine never did. Free shipping this week." in texts


def test_word_export_is_skipped_when_python_docx_is_missing(monkeypatch):
    monkeypatch.setitem(sys.modules, "docx", None)
    assert to_docx(items(), shot_brief()) is None


def test_campaign_pack_history_csv_keeps_both_assets_and_prompt_preferences():
    campaign = shot_brief(
        copy_type="campaign",
        format="Voiceover only",
        natural_mode=True,
        target_market="UK",
    )
    pack = (
        "===VIDEO SCRIPT===\nVideo copy\n\n"
        "===AD COPY===\nAd copy"
    )
    history = [{"time": "now", "brief": campaign, "note": "", "text": pack}]
    rows = list(csv.DictReader(io.StringIO(history_csv(history).decode("utf-8-sig"))))
    assert rows[0]["type"] == "Full Campaign Pack"
    assert rows[0]["target_market"] == "UK" and rows[0]["natural_mode"] == "yes"
    assert rows[0]["text"] == pack


def test_removed_legacy_outputs_remain_archived_in_history_exports():
    legacy = shot_brief(copy_type="product", format="")
    history = [{"time": "now", "brief": legacy, "note": "", "text": "old product copy"}]
    rows = list(csv.DictReader(io.StringIO(history_csv(history).decode("utf-8-sig"))))

    assert "Type: Archived output" in summary_lines(legacy)
    assert rows[0]["type"] == "Archived output"
    assert rows[0]["format"] == "" and rows[0]["text"] == "old product copy"


def test_pre_localization_history_briefs_remain_usable_everywhere():
    current = shot_brief()
    values = {field.name: getattr(current, field.name)
              for field in fields(Brief) if field.init}
    values["qualities_clean"] = current.qualities_clean
    values["pain_points_clean"] = current.pain_points_clean
    legacy = SimpleNamespace(**values)

    assert "Target market / localization: Global / Neutral English" in summary_lines(legacy)
    assert "Zero-Cliché / Natural Mode: off" in summary_lines(legacy)
    assert brief_to_state(legacy)["target_market"] == LOCALIZATION_CHOICES[0]
    assert brief_to_state(legacy)["natural_mode"] is False
    assert "Target market / localization: Global / Neutral English" in brief_lines(legacy)

    rows = list(csv.DictReader(io.StringIO(history_csv([{
        "time": "now", "brief": legacy, "note": "", "text": "old result",
    }]).decode("utf-8-sig"))))
    assert rows[0]["target_market"] == LOCALIZATION_CHOICES[0]
    assert rows[0]["natural_mode"] == "no"

    system, user = build_prompt(legacy, rules="rules", examples=[])
    assert "clear, broadly understood English" in system
    assert "Zero-Cliché / Natural Mode: off" in user
