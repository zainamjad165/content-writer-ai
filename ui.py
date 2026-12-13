"""Stitch-inspired styling shared by the Streamlit app."""
from pathlib import Path

import streamlit as st

ASSETS_DIR = Path(__file__).parent / "assets"
LOGO_PATH = ASSETS_DIR / "logo.png"
FAVICON_PATH = ASSETS_DIR / "favicon.png"


def inject_stitch_styles() -> None:
    st.markdown(
        """
        <style>
        .stApp {
            background: #F7FAF8;
            color: #181C1C;
        }

        [data-testid="stMainBlockContainer"] {
            max-width: 1360px;
            padding-left: 24px;
            padding-right: 24px;
        }

        .st-key-app-navigation {
            margin-bottom: 16px;
        }

        .st-key-app-navigation button {
            min-height: 44px;
        }

        .st-key-app-navigation button:focus-visible,
        .stApp a:focus-visible,
        button[aria-label="Main menu"]:focus-visible {
            outline: 3px solid #181C1C !important;
            outline-offset: 2px;
        }

        .stApp a[aria-current="page"] {
            background: #EEF2FF !important;
            border: 1px solid #4F46E5;
            border-radius: 8px;
            color: #4F46E5 !important;
            font-weight: 600;
        }

        nav[aria-label="App pages"] a {
            border-radius: 8px;
            color: #424746;
            font-family: "Instrument Sans", sans-serif;
            font-weight: 500;
            min-height: 44px;
        }

        nav[aria-label="App pages"] a[aria-current="page"] {
            background: #EEF2FF !important;
            border: 1px solid #4F46E5;
            color: #4F46E5 !important;
            font-weight: 600;
        }

        h1, h2, h3, h4 {
            font-family: "Alata", sans-serif;
            font-weight: 400;
            letter-spacing: -0.02em;
        }

        p, label, input, textarea, button {
            font-family: "Instrument Sans", sans-serif;
        }

        .st-key-auth-page {
            max-width: 440px;
            margin: 4vh auto 48px;
            text-align: center;
        }

        .st-key-auth-page h1 {
            font-size: 36px;
            font-weight: 400;
        }

        .st-key-auth-brand-mark {
            width: 64px;
            min-height: 64px;
            margin: 0 auto 12px;
            display: flex;
            align-items: center;
            justify-content: center;
        }

        .st-key-auth-brand-mark img {
            width: 64px;
            height: 64px;
            object-fit: contain;
        }

        .st-key-auth-card {
            width: 100%;
            background: #ffffff;
            border: 1px solid #BDC9C6;
            border-radius: 16px;
            padding: 24px;
            text-align: left;
        }

        .st-key-auth-card [data-testid="stForm"] {
            background: transparent;
            border: 0;
            padding: 0;
        }

        .st-key-workspace-header {
            border-bottom: 1px solid #BDC9C6;
            padding: 8px 0 16px;
            margin-bottom: 24px;
            background: #FFFFFF;
        }

        .st-key-workspace-header h3 {
            margin-bottom: 0;
        }

        .st-key-format-card [data-testid="stRadioGroup"] {
            display: grid;
            grid-template-columns: repeat(3, minmax(0, 1fr));
            gap: 8px;
        }

        .st-key-format-card [data-testid="stRadio"] label[data-testid="stWidgetLabel"] {
            display: none;
        }

        .st-key-format-card [data-testid="stRadioGroup"] > div {
            min-height: 64px;
            margin: 0;
            padding: 12px;
            border: 1px solid #BDC9C6;
            border-radius: 8px;
            background: #ffffff;
            transition: border-color 120ms ease-out, background-color 120ms ease-out;
        }

        .st-key-format-card [data-testid="stRadioOption"] {
            min-height: 0;
            padding: 0;
            border: 0;
            background: transparent;
        }

        .st-key-format-card [data-testid="stRadioCaption"] {
            padding-top: 4px;
            padding-left: 22px;
        }

        .st-key-format-card [data-testid="stRadioGroup"] > div[data-selected="true"] {
            border: 2px solid #4F46E5;
            background: #EEF2FF;
        }

        .st-key-format-card [data-testid="stRadioGroup"] > div:hover {
            border-color: #4F46E5;
        }

        .st-key-format-card [data-testid="stRadioGroup"] > div:focus-within {
            outline: 3px solid #181C1C;
            outline-offset: 2px;
        }

        .st-key-format-card [data-testid="stRadioGroup"] > div[data-selected="true"] [data-testid="stRadioOption"] {
            background: transparent;
        }

        .st-key-url-card,
        .st-key-output-card,
        .st-key-output-empty-card,
        .st-key-video-card {
            background: #ffffff;
            border-radius: 12px;
        }

        .st-key-format-card {
            background: #ffffff;
            border-radius: 12px;
        }

        .st-key-optional-details-card,
        .st-key-step2-core-summary {
            background: #ffffff;
            border: 1px solid #BDC9C6;
            border-radius: 12px;
            padding: 16px;
        }

        .st-key-brief div[data-testid="stForm"] {
            background: #ffffff;
            border: 1px solid #BDC9C6;
            border-radius: 12px;
            padding: 20px;
        }

        [class*="st-key-platform-preview-"] {
            background: #FFFFFF;
            border: 1px solid #BDC9C6;
            border-radius: 12px;
            padding: 16px;
        }

        .st-key-output-card [data-testid="stCodeBlock"] {
            background: #F1F4F3;
            border-radius: 8px;
            font-family: "Source Code Pro", monospace;
        }

        .st-key-video-card [data-testid="stVideo"] {
            max-width: 320px;
            margin: 0 auto;
            overflow: hidden;
            border-radius: 12px;
        }

        .st-key-history-item {
            background: #FFFFFF;
            border: 1px solid #BDC9C6;
            border-radius: 12px;
            padding: 16px;
            margin-bottom: 12px;
        }

        [data-testid="stSidebar"] {
            border-right: 1px solid #BDC9C6;
        }

        .st-key-video-preview-empty {
            min-height: 240px;
            display: flex;
            align-items: center;
            justify-content: center;
            text-align: center;
            background: #F1F4F3;
            border: 1px dashed #BDC9C6;
            border-radius: 12px;
            padding: 24px;
        }

        [data-testid="stTabs"] button {
            transition: color 120ms ease-out, border-color 120ms ease-out;
        }

        button[kind="primary"] {
            font-weight: 600;
            transition: filter 120ms ease-out, transform 120ms ease-out;
        }

        button[kind="primary"]:hover {
            filter: brightness(1.08);
            transform: translateY(-1px);
        }

        @media (max-width: 640px) {
            [data-testid="stMainBlockContainer"] {
                padding-left: 16px;
                padding-right: 16px;
            }

            .st-key-auth-page {
                margin-top: 24px;
            }

            .st-key-format-card [data-testid="stRadioGroup"] {
                grid-template-columns: 1fr;
            }

            .st-key-auth-page h1 {
                font-size: 28px;
            }

            [data-testid="stHorizontalBlock"] {
                gap: 12px;
                flex-wrap: wrap;
            }

            [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {
                min-width: 100% !important;
            }

            .st-key-workspace-header [data-testid="stHorizontalBlock"] [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {
                min-width: 0 !important;
            }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )
