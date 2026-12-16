"""Per-account history and review persistence for Supabase Postgres."""
from __future__ import annotations

import csv
import io
from dataclasses import fields
from typing import Any

import requests

from auth import SupabaseConfig, SupabaseError, access_token
from feedback import FEEDBACK_COLUMNS
from prompt import Brief

HISTORY_LIMIT = 50
HISTORY_TABLE = "user_history"
REVIEWS_TABLE = "user_reviews"
_BRIEF_FIELDS = {field.name for field in fields(Brief) if field.init}


def brief_to_dict(brief: Brief) -> dict:
    return {field.name: getattr(brief, field.name)
            for field in fields(Brief) if field.init}


def brief_from_dict(data: dict[str, Any]) -> Brief:
    if not isinstance(data, dict):
        raise SupabaseError("A saved history item has invalid brief metadata.")
    try:
        values = {key: value for key, value in data.items() if key in _BRIEF_FIELDS}
        for key in ("product", "audience", "offer", "language", "length", "tone", "platform",
                    "avoid", "extra", "copy_type", "keywords", "format", "shots", "cta",
                    "target_market", "buyer_awareness"):
            if key in values and not isinstance(values[key], str):
                raise ValueError(f"{key} must be text")
        for key in ("qualities", "pain_points"):
            if key in values and (not isinstance(values[key], list)
                                  or any(not isinstance(item, str) for item in values[key])):
                raise ValueError(f"{key} must be a list of text")
        if "natural_mode" in values and not isinstance(values["natural_mode"], bool):
            raise ValueError("natural_mode must be a boolean")
        if "versions" in values and (not isinstance(values["versions"], int)
                                     or isinstance(values["versions"], bool)):
            raise ValueError("versions must be an integer")
        values.setdefault("qualities", [])
        values.setdefault("product", "")
        values.setdefault("audience", "")
        return Brief(**values)
    except (TypeError, ValueError) as error:
        raise SupabaseError("A saved history item has invalid brief metadata.") from error


def _request(config: SupabaseConfig, user: dict, method: str, table: str,
             params: dict | None = None, payload: dict | None = None) -> Any:
    token = access_token(config, user)
    headers = {
        "apikey": config.anon_key,
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Prefer": "return=representation",
    }
    try:
        response = requests.request(
            method,
            f"{config.url}/rest/v1/{table}",
            params=params,
            json=payload,
            headers=headers,
            timeout=20,
        )
    except requests.RequestException as error:
        raise SupabaseError("Could not connect to Supabase to save or load your account data.") from error
    try:
        data = response.json()
    except ValueError:
        data = None
    if response.status_code >= 400:
        detail = data.get("message") if isinstance(data, dict) else None
        raise SupabaseError(str(detail or "Supabase could not save or load your account data."))
    return data


def save_history_item(config: SupabaseConfig, user: dict, entry: dict) -> None:
    _request(config, user, "POST", HISTORY_TABLE, payload={
        "brief": brief_to_dict(entry["brief"]),
        "text": entry["text"],
        "note": entry.get("note", ""),
    })


def load_history(config: SupabaseConfig, user: dict) -> list[dict]:
    records = _request(
        config, user, "GET", HISTORY_TABLE,
        params={
            "select": "created_at,brief,text,note",
            "order": "created_at.desc,id.desc",
            "limit": str(HISTORY_LIMIT),
        },
    )
    if not isinstance(records, list):
        raise SupabaseError("Supabase returned an unexpected history response.")
    entries = []
    for record in records:
        if not isinstance(record, dict):
            raise SupabaseError("Supabase returned an invalid history item.")
        entries.append({
            "time": str(record.get("created_at") or ""),
            "brief": brief_from_dict(record.get("brief")),
            "text": str(record.get("text") or ""),
            "note": str(record.get("note") or ""),
        })
    return list(reversed(entries))


def save_review(config: SupabaseConfig, user: dict, review: dict) -> dict:
    result = _request(config, user, "POST", REVIEWS_TABLE, payload={"review": review})
    if isinstance(result, list) and result:
        return {**review, "id": result[0].get("id"), "created_at": result[0].get("created_at")}
    return review


def load_reviews(config: SupabaseConfig, user: dict) -> list[dict]:
    records = _request(
        config, user, "GET", REVIEWS_TABLE,
        params={
            "select": "id,created_at,review",
            "order": "created_at.desc,id.desc",
        },
    )
    if not isinstance(records, list):
        raise SupabaseError("Supabase returned an unexpected reviews response.")
    reviews = []
    for record in records:
        if not isinstance(record, dict) or not isinstance(record.get("review"), dict):
            raise SupabaseError("Supabase returned an invalid saved review.")
        reviews.append({
            **record["review"],
            "id": record.get("id"),
            "created_at": record.get("created_at"),
        })
    return reviews


def reviews_csv_bytes(reviews: list[dict]) -> bytes:
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=FEEDBACK_COLUMNS)
    writer.writeheader()
    for review in reviews:
        writer.writerow({column: review.get(column, "") for column in FEEDBACK_COLUMNS})
    return output.getvalue().encode("utf-8-sig")
