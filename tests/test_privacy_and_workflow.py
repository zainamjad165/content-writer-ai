from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def test_the_privacy_page_discloses_what_the_tool_really_does():
    text = (ROOT / "PRIVACY.md").read_text(encoding="utf-8")
    for needle in ("Google", "free tier", "developer", "current app session", "Microsoft",
                   "We don't sell your data", "not legal advice", "Children",
                   "opt in", "deletion", "History CSV", "configured Discord webhook",
                   "public webpage", "page text", "Gemini"):
        assert needle in text, needle
    assert "[YOUR" not in text and "TBD" not in text        # no placeholders left


def test_the_workflow_runs_the_tests_from_the_repo_root():
    workflow = ROOT / ".github" / "workflows" / "tests.yml"
    assert workflow.exists()
    yaml = pytest.importorskip("yaml")
    data = yaml.safe_load(workflow.read_text(encoding="utf-8"))
    job = next(iter(data["jobs"].values()))
    uses = [s["uses"] for s in job["steps"] if "uses" in s]
    assert any(u.startswith("actions/checkout@v") for u in uses)
    assert any(u.startswith("actions/setup-python@v") for u in uses)
    assert any("pytest" in s.get("run", "") for s in job["steps"])