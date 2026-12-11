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


def test_dark_mode_can_be_toggled():
    at = fresh()
    at.toggle(key="dark_mode").set_value(True).run()
    assert not at.exception
    assert next(t for t in at.toggle if t.key == "dark_mode").value


def test_a_result_appears_after_generating():
    with patch("llm.generate", return_value=GOOD):
        at = fill(fresh())
        at.button(key="submit").click().run(timeout=30)
    assert not at.exception
    assert any(GOOD[:20] in c.value for c in at.code)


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


def test_logging_consent_defaults_off():
    at = fresh()
    boxes = [c for c in at.checkbox if c.key == "share_consent"]
    assert not boxes or boxes[0].value is False