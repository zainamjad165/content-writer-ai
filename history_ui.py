"""Shared account history and review helpers for the workspace and history page."""
from __future__ import annotations

import uuid
from datetime import datetime

import streamlit as st

from app_config import get_setting
from auth import SupabaseConfig, SupabaseError
from feedback import DiscordExportError, history_messages, post_discord_result
import persistence
from prompt import Brief
from account_ui import clear_account_session


def load_account_data(config: SupabaseConfig | None) -> None:
    user = st.session_state.get("auth_user")
    if not user:
        st.session_state.setdefault("history", [])
        st.session_state.setdefault("saved_reviews", [])
        return
    if not config:
        clear_account_session()
        st.session_state["account_data_error"] = (
            "Supabase is not configured; please log in again later."
        )
        return
    if st.session_state.get("history_loaded_for") == user["user_id"]:
        return
    st.session_state["history"] = []
    st.session_state["saved_reviews"] = []
    errors = []
    try:
        st.session_state["history"] = persistence.load_history(config, user)
    except SupabaseError as error:
        errors.append(f"History: {error}")
    try:
        st.session_state["saved_reviews"] = persistence.load_reviews(config, user)
    except SupabaseError as error:
        errors.append(f"Reviews: {error}")
    if errors:
        st.session_state["account_data_error"] = " ".join(errors)
    else:
        st.session_state.pop("account_data_error", None)
    st.session_state["history_loaded_for"] = user["user_id"]


def make_review(brief: Brief, item: dict, rating: int, weak: str, rewrite: str) -> dict:
    return {
        "time": datetime.now().isoformat(timespec="seconds"),
        "copy_type": brief.copy_type,
        "format": brief.format,
        "platform": brief.platform,
        "product": brief.product,
        "audience": brief.audience,
        "qualities": "\n".join(brief.qualities),
        "offer": brief.offer,
        "pain_points": "\n".join(brief.pain_points),
        "cta": brief.cta,
        "shots": brief.shots,
        "extra": brief.extra,
        "avoid": brief.avoid,
        "keywords": brief.keywords,
        "language": brief.language,
        "length": brief.length,
        "tone": brief.tone,
        "version_note": item.get("note", ""),
        "script": item["text"],
        "rating": rating,
        "whats_weak": weak,
        "expert_rewrite": rewrite,
    }


def send_history_on_download() -> None:
    st.session_state.pop("history_discord_result", None)
    if not st.session_state.get("history_discord_consent"):
        return
    history = st.session_state.get("history", [])
    if not history:
        st.session_state["history_discord_result"] = ("error", "There is no history to send.")
        return
    webhook_url = get_setting("DISCORD_WEBHOOK_URL")
    if not webhook_url:
        st.session_state["history_discord_result"] = (
            "error", "Discord sharing is not configured for this app."
        )
        return
    try:
        messages = history_messages(st.session_state.setdefault("sid", uuid.uuid4().hex[:6]), history)
        result = post_discord_result(webhook_url, messages)
        if not result.success:
            reasons = ", ".join(dict.fromkeys(result.failures))
            raise DiscordExportError(
                f"Discord confirmed {result.sent} of {result.total} history messages. "
                f"Some may already be in the channel; check before retrying. ({reasons})"
            )
    except DiscordExportError as error:
        st.session_state["history_discord_result"] = ("error", str(error))
    else:
        st.session_state["history_discord_result"] = (
            "success", "History results sent to Discord as separate messages."
        )
