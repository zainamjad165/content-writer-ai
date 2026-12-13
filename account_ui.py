"""Account, guest-mode, and workspace access screens."""
from __future__ import annotations

import streamlit as st

import auth
from app_routes import HISTORY_PAGE, WELCOME_PAGE, WORKSPACE_PAGE
from auth import SupabaseConfig, SupabaseError
from ui import LOGO_PATH


def supabase_config() -> tuple[SupabaseConfig | None, str]:
    try:
        return auth.config_from_secrets(st.secrets), ""
    except SupabaseError as error:
        return None, str(error)


def clear_account_session() -> None:
    for key in ("auth_user", "workspace_mode", "history", "history_loaded_for", "saved_reviews",
                "account_data_error", "history_persistence_error", "result", "video_result",
                "signup_password", "login_password", "signup_error", "login_error",
                "_studio_form_state", "_studio_active_page", "guest_signin_prompt_open",
                "_step1_validation_attempted"):
        st.session_state.pop(key, None)
    private_fields = {
        "product", "audience", "qualities", "offer", "pain_points", "cta", "avoid", "extra",
        "keywords", "tones", "language", "natural_mode", "target_market", "product_url",
        "buyer_awareness", "page_context", "page_context_url", "copy_type_label",
    }
    for key in list(st.session_state.keys()):
        if (key in private_fields
                or key.startswith(("script_", "caption_", "ad_", "product_", "campaign_",
                                   "carousel_", "video_"))):
            st.session_state.pop(key, None)


def submit_signup(config: SupabaseConfig) -> None:
    try:
        user_session = auth.sign_up(
            config,
            st.session_state.get("signup_email", ""),
            st.session_state.get("signup_password", ""),
        )
    except SupabaseError as error:
        st.session_state["signup_error"] = str(error)
        st.session_state.pop("auth_notice", None)
    else:
        st.session_state.pop("signup_error", None)
        if user_session:
            st.session_state["auth_user"] = user_session
            st.session_state["workspace_mode"] = "account"
            st.switch_page(WORKSPACE_PAGE)
        else:
            st.session_state["auth_notice"] = (
                "Check your email to confirm your account, then log in."
            )
    finally:
        st.session_state["signup_password"] = ""


def submit_login(config: SupabaseConfig) -> None:
    try:
        user_session = auth.sign_in(
            config,
            st.session_state.get("login_email", ""),
            st.session_state.get("login_password", ""),
        )
    except SupabaseError as error:
        st.session_state["login_error"] = str(error)
    else:
        st.session_state["auth_user"] = user_session
        st.session_state["workspace_mode"] = "account"
        st.session_state.pop("login_error", None)
        st.switch_page(WORKSPACE_PAGE)
    finally:
        st.session_state["login_password"] = ""


def open_history() -> None:
    st.session_state["history_requested"] = True
    st.switch_page(HISTORY_PAGE)


def open_workspace() -> None:
    st.switch_page(WORKSPACE_PAGE)


def request_guest_sign_in() -> None:
    st.session_state["guest_signin_prompt_open"] = True


def cancel_guest_sign_in() -> None:
    st.session_state.pop("guest_signin_prompt_open", None)


def confirm_guest_sign_in() -> None:
    st.session_state.pop("guest_signin_prompt_open", None)
    st.session_state.pop("workspace_mode", None)
    st.switch_page(WELCOME_PAGE)


def render_welcome() -> None:
    config, config_error = supabase_config()
    if st.session_state.get("auth_user") or st.session_state.get("workspace_mode") == "guest":
        st.switch_page(WORKSPACE_PAGE)

    if st.session_state.get("auth_notice"):
        st.info(st.session_state.pop("auth_notice"))

    with st.container(key="auth-page", horizontal_alignment="center"):
        with st.container(key="auth-brand-mark"):
            st.image(str(LOGO_PATH), width=64, alt="Content Writer AI logo")
        st.title("Content Writer AI")
        st.caption("Save your briefs, restore up to 50 history items, and sync reviews.")
        with st.container(border=True, key="auth-card"):
            if config:
                login_tab, signup_tab = st.tabs(["Log In", "Sign Up"], key="auth_tabs")
                with login_tab:
                    with st.form("login_form"):
                        st.text_input("Email address", key="login_email")
                        st.text_input(
                            "Password", type="password", key="login_password",
                            help="Your password is securely checked by Supabase Auth.",
                        )
                        st.form_submit_button(
                            "Log In to Workspace", key="login_submit", type="primary",
                            on_click=submit_login, args=(config,),
                            width="stretch",
                        )
                    if st.session_state.get("login_error"):
                        st.error(st.session_state["login_error"])
                with signup_tab:
                    with st.form("signup_form"):
                        st.text_input("Email address", key="signup_email")
                        st.text_input(
                            "Create password", type="password", key="signup_password",
                            help="Supabase Auth securely hashes and verifies your password.",
                        )
                        st.form_submit_button(
                            "Create Free Account", key="signup_submit", type="primary",
                            on_click=submit_signup, args=(config,),
                            width="stretch",
                        )
                    if st.session_state.get("signup_error"):
                        st.error(st.session_state["signup_error"])
            elif config_error:
                st.error(f"Account sign-in is unavailable: {config_error}")
            else:
                st.caption(
                    "Account sign-in is not configured. Guests can still use the app. "
                    "To enable accounts, configure Supabase secrets and run supabase/schema.sql."
                )

            st.divider()
            st.caption("Or open the studio without an account.")
            if st.button("Continue as guest", key="guest_mode", width="stretch"):
                st.session_state["workspace_mode"] = "guest"
                st.switch_page(WORKSPACE_PAGE)
        st.caption(
            "Account work is saved to your private account. Guest work lasts only for this "
            "app session and is not saved to an account."
        )


def render_workspace_access(active_page: str = "workspace") -> SupabaseConfig | None:
    config, config_error = supabase_config()
    user = st.session_state.get("auth_user")
    mode = "account" if user else st.session_state.get("workspace_mode")
    if mode not in ("account", "guest"):
        st.switch_page(WELCOME_PAGE)

    logout_clicked = False
    with st.container(key="workspace-header"):
        brand, account, history, action = st.columns([4, 2.5, 1.6, 1.1],
                                                     vertical_alignment="center")
        with brand:
            brand_mark, brand_text = st.columns([0.6, 5], vertical_alignment="center")
            with brand_mark:
                st.image(str(LOGO_PATH), width=40, alt="Content Writer AI logo")
            with brand_text:
                st.markdown("### Content Writer AI")
            st.caption("Brief-to-copy and vertical video studio")
        with account:
            if user:
                st.markdown(f"**{user.get('email') or user['user_id']}**")
                st.caption("History and reviews sync to your account")
            else:
                st.markdown("**Guest mode**")
                st.caption("Guest work lasts only for this app session; it isn't saved.")
        with history:
            if active_page == "history":
                st.button("Workspace", key="open_workspace", icon=":material/edit_note:",
                          on_click=open_workspace, width="stretch")
            else:
                st.button("History", key="open_history", icon=":material/history:",
                          help="Revisit generated work and saved reviews.",
                          on_click=open_history, width="stretch")
        with action:
            if user:
                logout_clicked = st.button("Log Out", key="logout", width="stretch")
            else:
                st.button(
                    "Sign In",
                    key="open_auth",
                    width="stretch",
                    on_click=request_guest_sign_in,
                )

    if user and logout_clicked:
        logout_error = ""
        if config:
            try:
                auth.sign_out(config, user)
            except SupabaseError as error:
                logout_error = str(error)
        clear_account_session()
        if logout_error:
            st.session_state["auth_notice"] = logout_error
        st.switch_page(WELCOME_PAGE)

    if not user and st.session_state.get("guest_signin_prompt_open"):
        with st.container(border=True, key="guest-signin-confirmation"):
            st.warning(
                "Guest work is temporary, is not automatically saved to an account, "
                "and may be lost when this app session ends."
            )
            stay, proceed = st.columns(2)
            stay.button(
                "Stay in guest mode",
                key="stay_in_guest_mode",
                on_click=cancel_guest_sign_in,
                width="stretch",
            )
            proceed.button(
                "Continue to sign in",
                key="confirm_guest_sign_in",
                on_click=confirm_guest_sign_in,
                type="primary",
                width="stretch",
            )

    if config_error:
        st.error(f"Account sign-in is unavailable: {config_error}")
    return config
