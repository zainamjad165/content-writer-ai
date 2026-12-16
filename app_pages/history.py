"""History and saved reviews for the current guest session or signed-in account."""
from pathlib import Path

import streamlit as st

from account_ui import render_workspace_access
from app_routes import WORKSPACE_PAGE
from app_config import BASE_DIR, get_setting
from brief_state import apply_brief
from feedback import feedback_csv_bytes
from exports import history_csv
from history_ui import load_account_data, send_history_on_download
from persistence import reviews_csv_bytes
from prompt import COPY_TYPES
from studio_ui import remember_form_state, restore_form_state

FEEDBACK_FILE = Path(get_setting("FEEDBACK_FILE", str(BASE_DIR / "feedback" / "feedback.csv")))


def reuse_brief(position: int) -> None:
    history = st.session_state.get("history", [])
    if 0 <= position < len(history):
        apply_brief(st.session_state, history[position]["brief"])
        remember_form_state()
        st.switch_page(WORKSPACE_PAGE)

restore_form_state(active_page="history")
history_requested = st.session_state.pop("history_requested", False)
config = render_workspace_access(active_page="history")
load_account_data(config)
if st.session_state.get("account_data_error"):
    st.error(f"Could not restore your account data: {st.session_state['account_data_error']}")
    if st.button("Retry loading saved account data", key="retry_history_data"):
        st.session_state.pop("history_loaded_for", None)
        st.rerun()

is_account = bool(st.session_state.get("auth_user"))
history = st.session_state.get("history", [])
reviews = st.session_state.get("saved_reviews", [])
st.title("Saved History")
st.caption(
    "Your recent work and feedback, restored when you sign in."
    if is_account else
    "Guest work is temporary to this app session and is not saved to an account."
)

history_tab, review_tab = st.tabs(["Generated History", "Saved Reviews"])
with history_tab:
    st.subheader("Recent generated work")
    history_scope = "saved" if is_account else "in this session"
    st.caption(f"Showing up to the 50 most recent items · {len(history)} {history_scope}")
    if history:
        for position in range(len(history) - 1, -1, -1):
            entry = history[position]
            brief = entry["brief"]
            copy_type = COPY_TYPES.get(brief.copy_type)
            type_label = copy_type.label if copy_type else "Archived output"
            title = f"{type_label} · {brief.product or 'Untitled brief'}"
            with st.expander(
                f"{entry['time'][:16].replace('T', ' ')} · {title}",
                expanded=history_requested and position == len(history) - 1,
            ):
                st.markdown(
                    f"**Audience:** {brief.audience or '—'}  \n"
                    f"**Platform:** {brief.platform or '—'} · **Tone:** {brief.tone or '—'}  \n"
                    f"**Length:** {brief.length or '—'}"
                )
                st.text_area(
                    "Text",
                    value=entry["text"],
                    height=120,
                    disabled=True,
                    key=f"hist_text_{position}",
                    label_visibility="collapsed",
                )
                st.button(
                    "Use this brief again",
                    key=f"hist_{position}",
                    icon=":material/replay:",
                    on_click=reuse_brief,
                    args=(position,),
                )
        if get_setting("DISCORD_WEBHOOK_URL"):
            st.checkbox(
                "Also send this history to Discord when downloading",
                key="history_discord_consent",
                help="This is optional. History is sent only after you check this box and download.",
            )
        else:
            st.caption("Discord sharing is unavailable until DISCORD_WEBHOOK_URL is configured.")
        st.download_button(
            "Download history (CSV)",
            history_csv(history),
            "history.csv",
            "text/csv",
            key="dl_history",
            on_click=send_history_on_download,
            icon=":material/download:",
        )
        upload_result = st.session_state.get("history_discord_result")
        if upload_result:
            if upload_result[0] == "success":
                st.success(upload_result[1])
            else:
                st.error(upload_result[1])
    else:
        st.info("Your generated results will appear here.")
        st.page_link(
            WORKSPACE_PAGE,
            label="Start a brief",
            icon=":material/edit_note:",
        )

local_reviews_csv = feedback_csv_bytes(FEEDBACK_FILE)
if local_reviews_csv:
    st.divider()
    st.download_button(
        "Download all reviews (CSV)",
        local_reviews_csv,
        "feedback.csv",
        "text/csv",
        key="dl_all_reviews",
        icon=":material/download:",
    )
    st.caption("This existing local reviews CSV is separate from your account's saved reviews.")

with review_tab:
    st.subheader("Saved reviews")
    if not is_account:
        st.info("Sign in to save and restore reviews across sessions.")
    elif reviews:
        for index, review in enumerate(reviews):
            with st.container(border=True):
                st.markdown(
                    f"**{review.get('rating', '?')}/5 · {review.get('copy_type', 'Result')} · "
                    f"{review.get('product', 'Untitled brief')}**"
                )
                st.caption(
                    f"{review.get('time', '')[:16].replace('T', ' ')} · "
                    f"{review.get('platform', '')} · {review.get('tone', '')}"
                )
                if review.get("whats_weak"):
                    st.markdown(f"**What could be better:** {review['whats_weak']}")
                if review.get("expert_rewrite"):
                    st.code(review["expert_rewrite"], language=None, wrap_lines=True)
        st.download_button(
            "Download my saved reviews (CSV)",
            reviews_csv_bytes(reviews),
            "my-reviews.csv",
            "text/csv",
            key="dl_account_reviews",
            icon=":material/download:",
        )
    else:
        st.info("Reviews you save from a generated result will appear here.")

remember_form_state()
