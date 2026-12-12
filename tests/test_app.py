import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from streamlit.testing.v1 import AppTest

from llm import LLMError

APP = str(Path(__file__).resolve().parent.parent / "app.py")

GOOD = ("Why settle for warm water? This steel bottle keeps drinks cold for 24 hours and the lid "
        "never leaks, so your bag stays dry. Get free delivery today. Tap the link and order now.")


def fresh():
    return AppTest.from_file(APP).run(timeout=30)


def fill(at):
    at.text_input(key="product").set_value("Steel bottle")
    at.text_input(key="audience").set_value("Students")
    at.text_area(key="qualities").set_value("Keeps cold 24 hours\nLeak-proof lid")
    return at


def test_the_page_loads_with_the_outcome_picker():
    at = fresh()
    assert not at.exception
    assert any(r.key == "copy_type_label" for r in at.radio)
    assert {s.value for s in at.subheader} >= {
        "Step 1: Choose a format",
        "Step 2: Tell us about your product",
    }
    assert not at.toggle


def test_a_result_appears_after_generating():
    with patch("llm.generate", return_value=GOOD):
        at = fill(fresh())
        at.button(key="submit").click().run(timeout=30)
    assert not at.exception
    assert any(GOOD[:20] in c.value for c in at.code)


def test_selected_tones_are_generated_in_one_request_without_refinement_actions():
    response = f"{GOOD}\n===VERSION===\n{GOOD}"
    with patch("llm.generate", return_value=response) as generate:
        at = fill(fresh())
        at.multiselect(key="tones").set_value(["Friendly", "Professional"])
        at.button(key="submit").click().run(timeout=30)
    assert not at.exception
    assert generate.call_count == 1
    assert len(at.code) == 2
    assert all("Refine" not in button.label and "Fix" not in button.label for button in at.button)
    assert all("Review version" not in expander.label for expander in at.expander)


def test_missing_essentials_are_reported():
    at = fresh()
    at.button(key="submit").click().run(timeout=30)
    assert not at.exception
    assert at.warning


def test_a_model_error_is_shown_not_crashed():
    with patch("llm.generate", side_effect=LLMError("Free limit reached. Try again soon.")):
        at = fill(fresh())
        at.button(key="submit").click().run(timeout=30)
    assert not at.exception
    assert any("limit" in e.value.lower() for e in at.error)


def test_loading_an_example_fills_the_form():
    at = fresh()
    at.button(key="load_example").click().run(timeout=30)
    assert at.text_input(key="product").value
    assert at.text_area(key="qualities").value


def test_history_download_sends_a_formatted_result_only_after_explicit_consent(monkeypatch):
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", "https://discord.test/webhook")
    with patch("llm.generate", return_value=GOOD):
        at = fill(fresh())
        at.button(key="submit").click().run(timeout=30)

    response = type("Response", (), {"status_code": 204})()
    with patch("feedback.requests.post", return_value=response) as post:
        at.download_button(key="dl_history").click().run(timeout=30)
        assert not post.called

        at.checkbox(key="history_discord_consent").set_value(True)
        at.download_button(key="dl_history").click().run(timeout=30)

    assert not at.exception
    assert post.call_count == 1
    message = post.call_args.kwargs["json"]["content"]
    assert "History result 1 of 1" in message
    assert "Product: Steel bottle" in message
    assert "COPY:" in message and GOOD in message
    assert "files" not in post.call_args.kwargs
    assert any("History results sent to Discord as separate messages." in item.value
               for item in at.success)


def test_logging_consent_defaults_off():
    at = fresh()
    boxes = [c for c in at.checkbox if c.key == "share_consent"]
    assert not boxes or boxes[0].value is False