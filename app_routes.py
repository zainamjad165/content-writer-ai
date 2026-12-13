"""Shared Streamlit page definitions for app navigation and in-page switches."""
import streamlit as st

WELCOME_PAGE = st.Page(
    "app_pages/welcome.py",
    title="Login / Signup",
    icon=":material/login:",
    help="Sign in or create a free account, or continue as a guest.",
    url_path="login-signup",
    visibility="hidden",
)

WORKSPACE_PAGE = st.Page(
    "app_pages/workspace.py",
    title="Step 1",
    icon=":material/edit_note:",
    help="Choose a format and enter your core brief.",
    url_path="step-1",
)

STEP2_PAGE = st.Page(
    "app_pages/step2.py",
    title="Step 2",
    icon=":material/tune:",
    help="Add optional details and create your content.",
    url_path="step-2",
)

OUTPUT_PAGE = st.Page(
    "app_pages/script_output.py",
    title="Script Output",
    icon=":material/preview:",
    help="Review and copy your generated content.",
    url_path="script-output",
)

VIDEO_PAGE = st.Page(
    "app_pages/video_maker.py",
    title="Video Maker",
    icon=":material/movie_creation:",
    help="Build and download a vertical MP4 video.",
    url_path="video-maker",
)

HISTORY_PAGE = st.Page(
    "app_pages/history.py",
    title="Saved History",
    icon=":material/history:",
    help="Revisit generated work and saved reviews.",
    url_path="saved-history",
)


def navigation_group_for_path(url_path: str) -> str | None:
    if url_path in {WORKSPACE_PAGE.url_path, STEP2_PAGE.url_path}:
        return "Create"
    if url_path in {OUTPUT_PAGE.url_path, VIDEO_PAGE.url_path, HISTORY_PAGE.url_path}:
        return "Studio"
    return None
