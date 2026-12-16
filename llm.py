"""Tiny client for the Google Gemini API (free tier works with a free key)."""
from __future__ import annotations

import requests

API_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
DEFAULT_MODEL = "gemini-flash-lite-latest"
OUTPUT_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "versions": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {"content": {"type": "STRING"}},
                "required": ["content"],
            },
        },
    },
    "required": ["versions"],
}


class LLMError(Exception):
    """Raised with a message that is safe and friendly to show to the user."""


def _friendly_error(status: int, body: dict | None) -> str:
    msg = ""
    if isinstance(body, dict):
        msg = str(body.get("error", {}).get("message", ""))
    if status == 429:
        return ("Free limit reached for now (too many requests). Wait a minute and try again. "
                "If it keeps happening, you've used today's free quota - try again tomorrow.")
    if status in (400, 401, 403):
        if "API key" in msg or status in (401, 403):
            return "The API key was rejected. Check that GEMINI_API_KEY is correct."
        return f"The request was rejected: {msg or 'bad request'}"
    if status == 404:
        return ("The AI model isn't available right now (Google renames and retires models "
                "often). The developer needs to update the model name.")
    if status >= 500:
        return "Google's server is busy right now. Please try again in a moment."
    return f"Unexpected error ({status}): {msg}"


def _generate_one(system, user, api_key, model, temperature, timeout, http,
                  response_schema: dict | None = None) -> str:
    payload = {
        "system_instruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": user}]}],
        "generationConfig": {"temperature": temperature, "maxOutputTokens": 4096},
    }
    if response_schema:
        payload["generationConfig"].update({
            "responseMimeType": "application/json",
            "responseSchema": response_schema,
        })
    headers = {"Content-Type": "application/json", "x-goog-api-key": api_key}
    url = API_URL.format(model=model.strip() or DEFAULT_MODEL)

    try:
        resp = http.post(url, json=payload, headers=headers, timeout=timeout)
    except requests.RequestException:
        raise LLMError("Could not reach Google. Check your internet connection.")
    try:
        body = resp.json()
    except ValueError:
        body = None
    if resp.status_code == 200:
        return _extract_text(body)
    raise LLMError(_friendly_error(resp.status_code, body))


def generate(
    system: str,
    user: str,
    api_key: str,
    model: str = DEFAULT_MODEL,
    temperature: float = 0.9,
    timeout: int = 60,
    session: requests.Session | None = None,
    response_schema: dict | None = None,
) -> str:
    if not api_key:
        raise LLMError("No API key found. Add GEMINI_API_KEY (see README).")
    http = session or requests
    return _generate_one(
        system, user, api_key, model, temperature, timeout, http, response_schema
    )


def _extract_text(body: dict | None) -> str:
    if not isinstance(body, dict):
        raise LLMError("Empty response from the AI. Try again.")
    candidates = body.get("candidates") or []
    if not candidates:
        reason = body.get("promptFeedback", {}).get("blockReason")
        if reason:
            raise LLMError("The AI declined this request. Try rewording the product details.")
        raise LLMError("The AI returned nothing. Try again.")
    parts = candidates[0].get("content", {}).get("parts", [])
    text = "".join(p.get("text", "") for p in parts).strip()
    if not text:
        raise LLMError("The AI returned an empty answer. Try again.")
    return text
