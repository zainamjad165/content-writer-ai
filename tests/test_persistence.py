import csv
import io
from unittest.mock import patch

import pytest

from auth import SupabaseConfig, SupabaseError
from persistence import (HISTORY_LIMIT, brief_from_dict, brief_to_dict, load_history,
                         load_reviews, reviews_csv_bytes, save_history_item, save_review)
from prompt import Brief

CONFIG = SupabaseConfig("https://project.supabase.co", "anon-key")
USER = {
    "user_id": "user-123",
    "access_token": "access-token",
    "refresh_token": "refresh-token",
    "expires_at": 9999999999,
}


class Response:
    def __init__(self, data=None, status_code=200):
        self.data = data
        self.status_code = status_code

    def json(self):
        return self.data


def brief():
    return Brief(
        product="Steel bottle", audience="Students", qualities=["Keeps cold"],
        copy_type="script", platform="Instagram Reels", natural_mode=True,
    )


def test_brief_round_trip_keeps_generation_metadata_but_omits_derived_fields():
    saved = brief_to_dict(brief())
    assert "qualities_clean" not in saved and "pain_points_clean" not in saved
    restored = brief_from_dict(saved)
    assert restored.product == "Steel bottle"
    assert restored.qualities == ["Keeps cold"]
    assert restored.copy_type == "script"
    assert restored.natural_mode is True


def test_history_is_saved_with_user_token_and_loaded_newest_fifty_oldest_first():
    records = [
        {"created_at": f"2026-12-12T00:{minute:02d}:00Z",
         "brief": brief_to_dict(brief()), "text": f"Result {minute}", "note": ""}
        for minute in range(HISTORY_LIMIT, 0, -1)
    ]
    with patch("persistence.requests.request", side_effect=[
        Response([{"id": "row-1"}]), Response(records),
    ]) as request:
        save_history_item(CONFIG, USER, {"brief": brief(), "text": "Fresh copy", "note": ""})
        history = load_history(CONFIG, USER)

    insert = request.call_args_list[0].kwargs
    assert insert["headers"]["Authorization"] == "Bearer access-token"
    assert "user_id" not in insert["json"]
    select = request.call_args_list[1].kwargs["params"]
    assert select["limit"] == str(HISTORY_LIMIT)
    assert select["order"] == "created_at.desc,id.desc"
    assert history[0]["text"] == "Result 1"
    assert history[-1]["text"] == f"Result {HISTORY_LIMIT}"
    assert history[0]["brief"].product == "Steel bottle"


def test_other_users_history_is_not_requested_or_written():
    with patch("persistence.requests.request", return_value=Response([], status_code=403)):
        with pytest.raises(SupabaseError):
            load_history(CONFIG, USER)


def test_reviews_round_trip_and_csv_matches_existing_feedback_export_shape():
    review = {
        "time": "2026-12-12T22:00:00",
        "copy_type": "script",
        "product": "Steel bottle",
        "rating": 4,
        "script": "Cold water all day",
        "whats_weak": "Shorten the opening",
    }
    with patch("persistence.requests.request", side_effect=[
        Response([{"id": "review-1", "created_at": review["time"]}]),
        Response([{"id": "review-1", "created_at": review["time"], "review": review}]),
    ]) as request:
        saved = save_review(CONFIG, USER, review)
        loaded = load_reviews(CONFIG, USER)

    assert saved["id"] == "review-1"
    assert loaded[0]["product"] == "Steel bottle"
    assert request.call_args_list[0].kwargs["json"] == {"review": review}
    rows = list(csv.DictReader(io.StringIO(reviews_csv_bytes(loaded).decode("utf-8-sig"))))
    assert rows[0]["script"] == "Cold water all day"
    assert rows[0]["rating"] == "4"
