"""Content Writer AI entrypoint and page router."""
from __future__ import annotations

import hmac

import streamlit as st

from app_config import get_setting, load_dotenv
from app_routes import (
    HISTORY_PAGE,
    OUTPUT_PAGE,
    STEP2_PAGE,
    VIDEO_PAGE,
    WELCOME_PAGE,
    WORKSPACE_PAGE,
)
from ui import FAVICON_PATH, inject_stitch_styles

load_dotenv()
st.set_page_config(page_title="Content Writer AI", page_icon=str(FAVICON_PATH), layout="wide")
inject_stitch_styles()


def password_gate() -> None:
    password = get_setting("APP_PASSWORD")
    if not password or st.session_state.get("authed"):
        return
    st.title("Content Writer AI")
    entered = st.text_input("Password", type="password")
    if entered:
        if hmac.compare_digest(entered, password):
            st.session_state["authed"] = True
            st.rerun()
        else:
            st.error("Wrong password.")
    st.stop()


password_gate()

st.navigation(
    [
        WELCOME_PAGE,
        WORKSPACE_PAGE,
        STEP2_PAGE,
        OUTPUT_PAGE,
        VIDEO_PAGE,
        HISTORY_PAGE,
    ],
    position="top",
).run()
