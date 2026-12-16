import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from llm import LLMError, OUTPUT_SCHEMA, generate


class FakeResp:
    def __init__(self, status, body):
        self.status_code, self._body = status, body

    def json(self):
        return self._body


class FakeSession:
    def __init__(self, *responses):
        self.responses, self.calls = list(responses), []

    def post(self, url, json=None, headers=None, timeout=None):
        self.calls.append((url, json, headers))
        return self.responses.pop(0)


OK = {"candidates": [{"content": {"parts": [{"text": "Hello? "}, {"text": "World"}]}}]}


def test_success_joins_parts_and_sends_key_in_header():
    s = FakeSession(FakeResp(200, OK))
    assert generate("sys", "usr", "KEY", session=s) == "Hello? World"
    url, payload, headers = s.calls[0]
    assert headers["x-goog-api-key"] == "KEY" and "KEY" not in url
    assert payload["system_instruction"]["parts"][0]["text"] == "sys"


def test_structured_output_adds_gemini_json_schema():
    s = FakeSession(FakeResp(200, OK))
    generate("sys", "usr", "KEY", session=s, response_schema=OUTPUT_SCHEMA)
    generation_config = s.calls[0][1]["generationConfig"]
    assert generation_config["responseMimeType"] == "application/json"
    assert generation_config["responseSchema"] == OUTPUT_SCHEMA


def test_missing_key():
    with pytest.raises(LLMError, match="API key"):
        generate("s", "u", "")


@pytest.mark.parametrize("status,needle", [(429, "limit"), (403, "rejected"), (404, "model name")])
def test_friendly_errors(status, needle):
    with pytest.raises(LLMError, match=needle):
        generate("s", "u", "K", session=FakeSession(FakeResp(status, {"error": {"message": "x"}})))


def test_server_error_is_not_retried():
    s = FakeSession(FakeResp(503, {}), FakeResp(200, OK))
    with pytest.raises(LLMError, match="server is busy"):
        generate("s", "u", "K", session=s)
    assert len(s.calls) == 1


def test_blocked_prompt():
    with pytest.raises(LLMError, match="declined"):
        generate("s", "u", "K", session=FakeSession(
            FakeResp(200, {"promptFeedback": {"blockReason": "SAFETY"}})))


@pytest.mark.parametrize("status", [404, 429])
def test_model_errors_are_not_retried_or_fallen_back(status):
    s = FakeSession(FakeResp(status, {"error": {"message": "quota"}}), FakeResp(200, OK))
    with pytest.raises(LLMError):
        generate("s", "u", "K", model="model-a", session=s)
    assert len(s.calls) == 1 and "model-a" in s.calls[0][0]


def test_messages_no_longer_point_at_a_sidebar_that_does_not_exist():
    for status in (404, 429):
        with pytest.raises(LLMError) as info:
            generate("s", "u", "K", session=FakeSession(FakeResp(status, {})))
        assert "sidebar" not in str(info.value)
