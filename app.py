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
    navigation_group_for_path,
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

page = st.navigation(
    {
        "": [WELCOME_PAGE],
        "Create": [WORKSPACE_PAGE, STEP2_PAGE],
        "Studio": [OUTPUT_PAGE, VIDEO_PAGE, HISTORY_PAGE],
    },
    position="hidden",
)

active_group = navigation_group_for_path(page.url_path)
if st.session_state.get("_navigation_page_path") != page.url_path:
    st.session_state["create-section-navigation"] = False
    st.session_state["studio-section-navigation"] = False
    st.session_state["_navigation_page_path"] = page.url_path

if active_group:
    with st.container(horizontal=True, key="app-navigation"):
        with st.popover(
            "Create",
            type="primary" if active_group == "Create" else "tertiary",
            help=(
                "Current section."
                if active_group == "Create"
                else "Open the Create workflow pages."
            ),
            icon=":material/edit_note:",
            key="create-section-navigation",
            on_change="rerun",
        ):
            st.page_link(WORKSPACE_PAGE)
            st.page_link(STEP2_PAGE)

        with st.popover(
            "Studio",
            type="primary" if active_group == "Studio" else "tertiary",
            help=(
                "Current section."
                if active_group == "Studio"
                else "Open the Studio pages."
            ),
            icon=":material/preview:",
            key="studio-section-navigation",
            on_change="rerun",
        ):
            st.page_link(OUTPUT_PAGE)
            st.page_link(VIDEO_PAGE)
            st.page_link(HISTORY_PAGE)

page.run()
