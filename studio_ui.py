"""Shared state, generation, and rendering helpers for the six studio pages."""
from __future__ import annotations

import json
import shutil
import tempfile
import uuid
from dataclasses import replace
from datetime import datetime
from pathlib import Path

import streamlit as st

import llm
import page_context as page_context_module
import persistence
import video_assets
import video_pipeline
from account_ui import render_workspace_access
from app_config import BASE_DIR, get_setting
from app_routes import OUTPUT_PAGE, STEP2_PAGE, VIDEO_PAGE, WORKSPACE_PAGE
from auth import SupabaseConfig, SupabaseError
from brief_state import apply_brief
from checks import run_checks, shot_list_problems, unsupported_personal_experiences
from feedback import generation_messages, note_messages, post_discord_async
from history_ui import load_account_data, make_review
from llm import DEFAULT_MODEL, LLMError, OUTPUT_SCHEMA
from page_context import PageContext, PageFetchError
from prompt import (
    COPY_TYPES,
    LOCALIZATION_CHOICES,
    TONES,
    VO_ONLY,
    Brief,
    build_prompt,
    campaign_pack_text,
    get_copy_type,
    is_shot_list,
    length_hint,
    numbered_thread_text,
    parse_campaign_pack,
    parse_carousel_slides,
    spoken_text,
)
from exports import parse_shot_list
from video_assets import AssetError
from video_pipeline import MAX_IMAGES, VideoRequest
from video_plan import MAX_SEGMENTS, MAX_TOTAL_SECONDS, SOURCE_CHOICES
from video_render import RenderError
from video_editor import EditableScene, initial_scenes, scene_edits_changed, serialize_scenes

MAX_TONES = 4
VIDEO_LIMIT = 5
CREATIVITY = 0.8
TYPE_BY_LABEL = {copy_type.label: key for key, copy_type in COPY_TYPES.items()}
LABELS = list(TYPE_BY_LABEL)

PH = {
    "product": "e.g. Cotton summer kurta for men",
    "audience": "e.g. Young men, 18-30, in Pakistan",
    "qualities": "Soft breathable cotton\nStays the same size after washing\nSizes S to XXL",
    "offer": "e.g. Free delivery this week",
    "pain_points": "Shirts stick to your back in the heat\nCheap kurtas shrink after one wash",
    "cta": "e.g. Tap the link in bio and order yours today",
    "shots": "e.g. walking through a market, close-up of the fabric, folding the kurta",
    "keywords": "e.g. cotton kurta for men, summer kurta",
    "avoid": "e.g. cheap, best in Pakistan",
    "extra": "e.g. Available in white, navy and sand. Machine washable.",
}

EXAMPLES = {
    "Video script": {
        "product": "Steel insulated water bottle",
        "audience": "Students and office workers who carry a bag all day",
        "qualities": "Keeps drinks cold for 24 hours\nLeak-proof lid, bag stays dry\nFits a standard cup holder",
        "pain_points": "Warm water by lunch\nBottles that leak into the bag",
        "offer": "Free delivery this week",
        "cta": "Tap the link and order yours today",
        "tones": ["Friendly"],
        "language": "English",
        "script_length": "30 seconds",
        "script_platform": "Instagram Reels",
        "script_format": "Voiceover only",
    },
    "Social media caption": {
        "product": "Home bakery chocolate cake",
        "audience": "Families ordering for birthdays",
        "qualities": "Baked fresh the same day\nReal Belgian chocolate\nDelivered to your door",
        "pain_points": "Last-minute birthday with no cake",
        "offer": "10% off your first order",
        "cta": "Message us to order",
        "tones": ["Friendly"],
        "language": "English",
        "caption_length": "Medium",
        "caption_platform": "Instagram",
    },
    "Ad copy": {
        "product": "Online bookkeeping service for small shops",
        "audience": "Small shop owners who hate spreadsheets",
        "qualities": "Your books done every month\nA real person reviews them\nSimple monthly price",
        "pain_points": "Tax time panic\nHours lost on spreadsheets",
        "offer": "First month free",
        "cta": "Start Now",
        "tones": ["Professional"],
        "language": "English",
        "ad_length": "Short",
        "ad_platform": "Facebook / Instagram ad",
    },
    "Product description": {
        "product": "Trail running shoes",
        "audience": "Trail runners and hikers",
        "qualities": "Grips wet rock and mud\nWeighs only 240 grams\nDries in under an hour",
        "pain_points": "Slipping on wet trails\nHeavy shoes that tire your legs",
        "offer": "20% off launch week",
        "cta": "",
        "tones": ["Friendly"],
        "language": "English",
        "product_length": "Standard",
        "product_platform": "Own website",
    },
    "Full Campaign Pack": {
        "product": "Steel insulated water bottle",
        "audience": "Students and office workers who carry a bag all day",
        "qualities": "Keeps drinks cold for 24 hours\nLeak-proof lid\nFits a standard cup holder",
        "pain_points": "Warm water by lunch\nBottles that leak into the bag",
        "offer": "Free delivery this week",
        "cta": "Tap the link and order yours today",
        "tones": ["Friendly"],
        "language": "English",
        "campaign_length": "30 seconds",
        "campaign_platform": "Instagram Reels",
        "campaign_format": "Voiceover only",
    },
    "Carousel / Thread": {
        "product": "Steel insulated water bottle",
        "audience": "Students and office workers who carry a bag all day",
        "qualities": "Keeps drinks cold for 24 hours\nLeak-proof lid keeps bags dry\nFits a standard cup holder",
        "pain_points": "Warm water by lunch\nBottles that leak into the bag",
        "offer": "Free delivery this week",
        "cta": "Tap the link and order yours today",
        "tones": ["Friendly"],
        "language": "English",
        "carousel_length": "5 slides",
        "carousel_platform": "Instagram Carousel",
    },
}

CAPTIONS = {
    "Video script": "Voiceover or full shot-by-shot plan",
    "Social media caption": "Instagram, Facebook, TikTok or LinkedIn",
    "Ad copy": "Facebook, Instagram or Google Search",
    "Product description": "Website, Daraz, Amazon or shop",
    "Full Campaign Pack": "Video script, social caption and ad copy in one request",
    "Carousel / Thread": "Five-slide Instagram carousel or connected X thread",
}

FORMAT_ICONS = {
    "Video script": "movie",
    "Social media caption": "chat",
    "Ad copy": "campaign",
    "Product description": "inventory_2",
    "Full Campaign Pack": "auto_awesome",
    "Carousel / Thread": "view_carousel",
}

_FORM_WIDGET_KEYS = {
    "copy_type_label", "product", "audience", "qualities", "product_url",
    "natural_mode", "target_market", "offer", "pain_points", "cta", "tones",
    "language", "avoid", "extra", "buyer_awareness", "video_version",
    "video_voice", "video_voice_label", "video_voice_speed", "video_illustrations",
    "history_discord_consent", "share_consent",
}
_FORM_WIDGET_PREFIXES = (
    "script_", "caption_", "ad_", "product_", "campaign_", "carousel_",
    "video_captions_", "video_src_", "video_scene_data_", "video_scene_signature_", "review_",
)


def restore_form_state(active_page: str | None = None) -> None:
    saved = st.session_state.get("_studio_form_state", {})
    page_changed = (
        active_page is not None
        and st.session_state.get("_studio_active_page") != active_page
    )
    for key, value in saved.items():
        if key.startswith("review_submit_"):
            continue
        if page_changed or key not in st.session_state:
            st.session_state[key] = value
    if active_page is not None:
        st.session_state["_studio_active_page"] = active_page


def remember_form_state() -> None:
    saved = {
        key: value
        for key, value in st.session_state.get("_studio_form_state", {}).items()
        if not key.startswith("review_submit_")
    }
    for key in _FORM_WIDGET_KEYS:
        value = st.session_state.get(key)
        if key in st.session_state and value is not None:
            saved[key] = value
    for key in st.session_state:
        if (key.startswith(_FORM_WIDGET_PREFIXES)
                and not key.startswith("review_submit_")):
            value = st.session_state[key]
            if value is not None:
                saved[key] = value
    st.session_state["_studio_form_state"] = saved


def initialize_workspace(active_page: str) -> SupabaseConfig | None:
    restore_form_state(active_page=active_page)
    config = render_workspace_access(active_page=active_page)
    load_account_data(config)
    if st.session_state.get("account_data_error"):
        st.error(f"Could not restore your account data: {st.session_state['account_data_error']}")
        if st.button("Retry loading saved account data", key="retry_account_data"):
            st.session_state.pop("history_loaded_for", None)
            st.rerun()
    st.session_state.setdefault("sid", uuid.uuid4().hex[:6])
    return config


def _versions_setting() -> int:
    try:
        return max(1, min(3, int(get_setting("VERSIONS_PER_REQUEST", "1"))))
    except ValueError:
        return 1


def _webhook_configured() -> str:
    return get_setting("DISCORD_WEBHOOK_URL")


def _webhook() -> str:
    return (_webhook_configured()
            if st.session_state.get("share_consent") else "")


def _ai(system: str, user: str, temperature: float) -> str:
    st.session_state["ai_requests"] = st.session_state.get("ai_requests", 0) + 1
    return llm.generate(
        system,
        user,
        get_setting("GEMINI_API_KEY"),
        model=get_setting("GEMINI_MODEL", DEFAULT_MODEL),
        temperature=temperature,
        response_schema=OUTPUT_SCHEMA,
    )


class GeneratedResponseError(ValueError):
    """The model did not return the structured response requested by the app."""


def _decode_generated_response(text: str, expected_versions: int) -> list[str]:
    try:
        response = json.loads(text)
    except json.JSONDecodeError as error:
        raise GeneratedResponseError(
            "The response was not valid JSON in the required format."
        ) from error
    if not isinstance(response, dict) or set(response) != {"versions"}:
        raise GeneratedResponseError(
            'The response must be a JSON object containing only a "versions" array.'
        )
    versions = response["versions"]
    if not isinstance(versions, list) or len(versions) != expected_versions:
        raise GeneratedResponseError(
            f"The response must contain exactly {expected_versions} version(s)."
        )
    drafts = []
    for version in versions:
        if (not isinstance(version, dict) or set(version) != {"content"}
                or not isinstance(version["content"], str) or not version["content"].strip()):
            raise GeneratedResponseError(
                'Each version must contain only a non-empty string "content" field.'
            )
        drafts.append(version["content"].strip())
    return drafts


def _validate_generated_drafts(
    drafts: list[str],
    brief: Brief,
    version_tones: list[str],
    page_context: str,
) -> tuple[list[str], list[str]]:
    issues, blocking = [], []
    for index, draft in enumerate(drafts):
        tone = version_tones[min(index, len(version_tones) - 1)]
        version_brief = replace(brief, tone=tone, versions=1)
        if page_context:
            version_brief = replace(
                version_brief,
                extra="\n".join(part for part in (version_brief.extra, page_context) if part),
            )

        if brief.copy_type == "campaign" and not parse_campaign_pack(draft):
            problem = f"Version {index + 1}: the campaign must contain all three labeled sections."
            issues.append(problem)
            blocking.append(problem)
        if brief.copy_type == "carousel" and not parse_carousel_slides(draft):
            problem = f"Version {index + 1}: the carousel must contain five labeled slides."
            issues.append(problem)
            blocking.append(problem)
        shot_text = draft
        shot_brief = version_brief
        if brief.copy_type == "campaign":
            campaign_assets = parse_campaign_pack(draft)
            if campaign_assets:
                shot_text = campaign_assets["Video Script"]
                shot_brief = replace(version_brief, copy_type="script")
        if is_shot_list(shot_brief):
            shot_issues = shot_list_problems(shot_text, shot_brief)
            for issue in shot_issues:
                problem = f"Version {index + 1}: {issue}"
                issues.append(problem)
                blocking.append(problem)

        for issue in run_checks(draft, version_brief):
            problem = f"Version {index + 1}: {issue}"
            if problem not in issues:
                issues.append(problem)
    return issues, blocking


def _repair_prompt(user_prompt: str, issues: list[str]) -> str:
    return (
        f"{user_prompt}\n\n"
        "Your previous response failed these local validation checks:\n"
        + "\n".join(f"- {issue}" for issue in issues)
        + "\nReturn the complete corrected response in the exact required JSON format. "
        "Correct these issues without changing supported facts or ignoring the original brief."
    )


def _log_generation(sid: str, brief: Brief, entries: list) -> None:
    webhook = _webhook()
    if not webhook:
        return
    settings = (
        f"Settings: {len(entries)} version(s), creativity {CREATIVITY}, "
        f"model {get_setting('GEMINI_MODEL', DEFAULT_MODEL)}"
    )
    post_discord_async(webhook, generation_messages(
        sid, brief, entries, settings, st.session_state.get("ai_requests", 0)))


def _log_note(sid: str, text: str) -> None:
    webhook = _webhook()
    if webhook:
        post_discord_async(webhook, note_messages(sid, text))


def _remember(item: dict, config: SupabaseConfig | None) -> None:
    history = st.session_state.setdefault("history", [])
    entry = {
        "time": datetime.now().isoformat(timespec="seconds"),
        "brief": item["brief"],
        "text": item["text"],
        "note": item.get("note", ""),
    }
    history.append(entry)
    del history[:-50]
    user = st.session_state.get("auth_user")
    if user and config:
        try:
            persistence.save_history_item(config, user, entry)
        except SupabaseError as error:
            st.session_state["history_persistence_error"] = str(error)
        else:
            st.session_state.pop("history_persistence_error", None)


def _page_suggestions(page: PageContext) -> tuple[str, str, str]:
    qualities = [heading for heading in page.headings if heading.casefold() != page.title.casefold()]
    if not qualities and page.description:
        qualities = [page.description]
    elif page.description and len(qualities) < 2:
        qualities.append(page.description)
    return page.title, "\n".join(qualities[:5]), "\n".join(page.offers[:3])


def load_example(label: str) -> None:
    for key, value in EXAMPLES.get(label, {}).items():
        st.session_state[key] = value
    st.session_state["copy_type_label"] = label
    st.session_state.pop("_step1_validation_attempted", None)


def _copy_type() -> tuple[str, object]:
    label = st.session_state.get("copy_type_label") or LABELS[0]
    key = TYPE_BY_LABEL.get(label, "script")
    return label, get_copy_type(key)


def _page_fetch_status() -> None:
    status = st.session_state.get("page_fetch_status")
    current_url = (st.session_state.get("product_url") or "").strip()
    if not status or status[0] != current_url:
        return
    if status[1] == "success":
        st.success(status[2])
    else:
        st.error(status[2])


def _autofill_url() -> None:
    entered_url = (st.session_state.get("product_url") or "").strip()
    with st.spinner("Reading the public product page..."):
        try:
            page = page_context_module.fetch_page_context(entered_url)
        except PageFetchError as error:
            st.session_state["page_fetch_status"] = (entered_url, "error", str(error))
        else:
            st.session_state["page_context"] = page.text
            st.session_state["page_context_url"] = entered_url
            suggested_product, suggested_qualities, suggested_offer = _page_suggestions(page)
            suggested_fields = []
            if not st.session_state.get("product"):
                st.session_state["product"] = suggested_product
                if suggested_product:
                    suggested_fields.append("product")
            if not st.session_state.get("qualities") and suggested_qualities:
                st.session_state["qualities"] = suggested_qualities
                suggested_fields.append("main benefits")
            if not st.session_state.get("offer") and suggested_offer:
                st.session_state["offer"] = suggested_offer
                suggested_fields.append("offer")
            source = page.title or entered_url
            message = f"Read {source}."
            if suggested_fields:
                message += " Suggested fields: " + ", ".join(suggested_fields) + "."
            else:
                message += " Existing brief values were left unchanged."
            message += " Review and edit the details before creating your copy."
            st.session_state["page_fetch_status"] = (
                entered_url,
                "success",
                message,
            )


def go_to_step2() -> None:
    missing = _brief_from_session_state(_copy_type()[1]).missing()
    if missing and not (st.session_state.get("product_url") or "").strip():
        st.session_state["_step1_validation_attempted"] = True
        return
    st.session_state.pop("_step1_validation_attempted", None)
    remember_form_state()
    st.switch_page(STEP2_PAGE)


def go_to_step1() -> None:
    remember_form_state()
    st.switch_page(WORKSPACE_PAGE)


def render_step1() -> None:
    st.session_state.setdefault("copy_type_label", LABELS[0])
    label, copy_type = _copy_type()
    st.caption("Create workflow · Step 1 of 2")
    st.title("Choose a Format & Core Brief")
    st.caption("Start with a content format, then enter the product and audience details.")
    with st.container(border=True, key="format-card"):
        st.subheader("What would you like to create?", icon=":material/tune:")
        st.caption("Choose an output or load an example brief.")
        st.radio(
            "Choose a format",
            LABELS,
            key="copy_type_label",
            captions=[CAPTIONS.get(option, "") for option in LABELS],
            format_func=lambda option: f":material/{FORMAT_ICONS[option]}: {option}",
            label_visibility="collapsed",
        )
        label, copy_type = _copy_type()
        st.button(
            "Load example",
            key="load_example",
            on_click=load_example,
            args=(label,),
            icon=":material/bolt:",
        )

    with st.container(border=True, key="url-card"):
        st.text_input(
            "Product / Landing Page URL (Optional)",
            key="product_url",
            placeholder="https://example.com/product",
            help="Paste a public product page to use its visible details in your brief.",
        )
        st.button(
            "Auto-Fill from URL",
            key="autofill_url",
            icon=":material/auto_awesome:",
            on_click=_autofill_url,
            help="Read the public page and suggest details in blank brief fields.",
        )
        _page_fetch_status()
        st.caption(
            "Auto-Fill suggests details from the public page. If required fields are still blank, "
            "submitting Step 2 with a URL fetches its text automatically."
        )

    missing_fields = set()
    if (st.session_state.get("_step1_validation_attempted")
            and not (st.session_state.get("product_url") or "").strip()):
        missing_fields = set(_brief_from_session_state(copy_type).missing())
    if missing_fields:
        st.warning(
            "Complete the required fields below before continuing, or add a public product page URL."
        )

    with st.container(border=True, key="core-brief-card"):
        st.subheader("Core Brief", icon=":material/edit_note:")
        st.text_input("What are you promoting?", key="product", placeholder=PH["product"])
        if "product" in missing_fields:
            st.error("Required to continue.")
        st.text_input("Who is it for?", key="audience", placeholder=PH["audience"])
        if "audience" in missing_fields:
            st.error("Required to continue.")
        st.text_area(
            "Main benefits (one per line, 2-4 works best; all are used)",
            key="qualities",
            placeholder=PH["qualities"],
        )
        if "qualities" in missing_fields:
            st.error("Required to continue.")
        st.checkbox(
            "Zero-Cliché / Natural Mode",
            key="natural_mode",
            help="Avoid common AI buzzwords and keep the writing natural and conversational.",
        )
        st.selectbox(
            "Target Market / Localization",
            LOCALIZATION_CHOICES,
            key="target_market",
            help="Adjust local phrasing without changing product facts or converting prices.",
        )
    st.button(
        "Next: Step 2",
        key="next_step_2",
        type="primary",
        icon=":material/arrow_forward:",
        on_click=go_to_step2,
        width="stretch",
    )
    remember_form_state()


def _brief_from_session_state(copy_type) -> Brief:
    tones = st.session_state.get("tones") or [TONES[0]]
    return Brief(
        product=st.session_state.get("product") or "",
        audience=st.session_state.get("audience") or "",
        qualities=(st.session_state.get("qualities") or "").splitlines(),
        offer=st.session_state.get("offer") or "",
        language=st.session_state.get("language", "English"),
        length=st.session_state.get(f"{copy_type.key}_length", copy_type.default_length),
        tone=tones[0],
        platform=st.session_state.get(f"{copy_type.key}_platform", copy_type.platforms[0]),
        avoid=st.session_state.get("avoid") or "",
        extra=st.session_state.get("extra") or "",
        versions=_versions_setting(),
        copy_type=copy_type.key,
        toggles={
            key: st.session_state.get(f"{copy_type.key}_{key}", toggle.default)
            for key, toggle in copy_type.toggles.items()
        },
        keywords=st.session_state.get(f"{copy_type.key}_keywords", ""),
        format=st.session_state.get(f"{copy_type.key}_format", "")
        if copy_type.formats else "",
        pain_points=(st.session_state.get("pain_points") or "").splitlines(),
        shots=st.session_state.get(f"{copy_type.key}_shots", "")
        if copy_type.formats else "",
        cta=st.session_state.get("cta", "") if copy_type.supports_cta else "",
        natural_mode=bool(st.session_state.get("natural_mode")),
        target_market=st.session_state.get("target_market", LOCALIZATION_CHOICES[0]),
    )


def generate_copy(config: SupabaseConfig | None, copy_type) -> bool:
    st.session_state.pop("result", None)
    brief = _brief_from_session_state(copy_type)
    page_url = st.session_state.get("product_url", "").strip()
    cached_url = st.session_state.get("page_context_url", "")
    page_context = (
        st.session_state.get("page_context", "")
        if page_url and page_url == cached_url else ""
    )
    page_fetch_error = ""
    if page_url and not page_context and (
        not brief.product.strip() or not brief.audience.strip() or not brief.qualities_clean
    ):
        with st.spinner("Reading the public product page..."):
            try:
                page = page_context_module.fetch_page_context(page_url)
            except PageFetchError as error:
                page_fetch_error = str(error)
            else:
                page_context = page.text
                suggested_product, suggested_qualities, suggested_offer = _page_suggestions(page)
                brief.product = brief.product.strip() or suggested_product
                if not brief.qualities_clean and suggested_qualities:
                    brief.qualities = suggested_qualities.splitlines()
                    brief.__post_init__()
                if not brief.offer and suggested_offer:
                    brief.offer = suggested_offer
                saved_form = dict(st.session_state.get("_studio_form_state", {}))
                saved_form.update({
                    "product": brief.product,
                    "qualities": "\n".join(brief.qualities_clean),
                    "offer": brief.offer,
                })
                st.session_state["_studio_form_state"] = saved_form
                st.session_state["page_context"] = page_context
                st.session_state["page_context_url"] = page_url
    if page_fetch_error:
        st.error(page_fetch_error)
        return False
    missing = brief.missing()
    if missing and not page_context:
        names = {
            "product": "what you are promoting",
            "audience": "who it is for",
            "qualities": "the main benefits",
        }
        st.warning(
            "Complete these required fields in Step 1: "
            + ", ".join(names.get(missing_field, missing_field) for missing_field in missing)
            + ". You can also paste a public product page URL."
        )
        st.button(
            "Complete brief in Step 1",
            key="complete_missing_brief",
            icon=":material/edit_note:",
            on_click=go_to_step1,
        )
        return False

    tones = st.session_state.get("tones") or [TONES[0]]
    tone_sequence = [tone for tone in tones for _ in range(brief.versions)]
    prompt_brief = replace(brief, versions=len(tone_sequence))
    angle = st.session_state.get("gen_count", 0)
    system, user_prompt = build_prompt(
        prompt_brief,
        angle_offset=angle,
        version_tones=tone_sequence,
        page_context=page_context,
    )
    items, failure = [], ""
    drafts, validation_issues, blocking_issues = [], [], []
    sid = st.session_state.setdefault("sid", uuid.uuid4().hex[:6])
    with st.status(f"Creating your {copy_type.noun}...", expanded=True) as status:
        st.write("Sending your brief and formatting requirements to Gemini.")
        for attempt in range(2):
            current_prompt = (
                user_prompt if attempt == 0
                else _repair_prompt(user_prompt, validation_issues)
            )
            if attempt:
                st.write("Checking the draft and requesting one correction.")
            try:
                text = _ai(system, current_prompt, CREATIVITY)
            except LLMError as error:
                if attempt == 0:
                    failure = str(error)
                elif drafts and not blocking_issues:
                    validation_issues.append(
                        f"Automatic correction could not be completed: {error}"
                    )
                else:
                    failure = f"Automatic correction failed: {error}"
                break

            try:
                candidate = _decode_generated_response(text, len(tone_sequence))
            except GeneratedResponseError as error:
                if attempt == 0:
                    validation_issues = [str(error)]
                    blocking_issues = [str(error)]
                elif drafts and not blocking_issues:
                    validation_issues.append(
                        "The correction response was not valid JSON; the previous draft is shown."
                    )
                else:
                    failure = str(error)
                break

            drafts = candidate
            validation_issues, blocking_issues = _validate_generated_drafts(
                drafts, prompt_brief, tone_sequence, page_context
            )
            if not validation_issues:
                break
            if attempt and blocking_issues:
                if brief.copy_type == "carousel":
                    failure = (
                        "The AI returned an incomplete Carousel / Thread after one correction "
                        "attempt. Please try again."
                    )
                elif brief.copy_type == "campaign":
                    failure = (
                        "The AI returned an incomplete campaign pack after one correction "
                        "attempt. Please try again."
                    )
                else:
                    failure = (
                        "The AI returned an invalid shot list after one correction attempt. "
                        "Please try again."
                    )
                break

        if not failure and drafts:
            st.session_state["gen_count"] = angle + 1
            tone_counts = {}
            for index, draft in enumerate(drafts):
                assets = parse_campaign_pack(draft) if brief.copy_type == "campaign" else None
                carousel_slides = (
                    parse_carousel_slides(draft) if brief.copy_type == "carousel" else None
                )
                tone = tone_sequence[min(index, len(tone_sequence) - 1)]
                tone_counts[tone] = tone_counts.get(tone, 0) + 1
                note = ""
                if _versions_setting() > 1:
                    note = f"{tone} · option {tone_counts[tone]}"
                elif len(tones) > 1:
                    note = tone
                tone_brief = replace(brief, tone=tone, versions=1)
                item_text = campaign_pack_text(assets) if assets else draft
                item = {"text": item_text, "note": note, "brief": tone_brief}
                if assets:
                    item["assets"] = assets
                items.append(item)
            for item in items:
                _remember(item, config)
            _log_generation(
                sid,
                replace(brief, tone=", ".join(tones)),
                [{"text": item["text"], "note": "Shown to the user"} for item in items],
            )
        elif not failure:
            failure = "The AI returned no usable content. Please try again."
        status.update(
            label=("Done" if items and not validation_issues
                   else "Done — review the validation notes" if items
                   else "Could not finish"),
            state="complete" if items else "error",
        )
    if not items:
        st.error(failure)
        return False
    st.session_state.pop("video_result", None)
    st.session_state["result"] = {
        "brief": brief,
        "versions": items,
        "validation_warnings": validation_issues,
    }
    return True


def create_copy(config: SupabaseConfig | None) -> None:
    _label, copy_type = _copy_type()
    if generate_copy(config, copy_type):
        st.switch_page(OUTPUT_PAGE)


def render_step2(config: SupabaseConfig | None) -> None:
    label, copy_type = _copy_type()
    st.caption("Create workflow · Step 2 of 2")
    st.title("Refine Optional Details & Create")
    st.caption(
        "Add optional channel-specific details, then create your draft. "
        "The app checks the result and may request one correction."
    )
    with st.container(border=True, key="step2-core-summary"):
        st.markdown(
            f"**{copy_type.label}** · {st.session_state.get('product') or 'Product not entered'}"
        )
        st.caption(st.session_state.get("audience") or "Add your target audience in Step 1.")
        st.button(
            "Back to Step 1",
            key="back_to_step1",
            icon=":material/arrow_back:",
            on_click=go_to_step1,
        )
    st.session_state.setdefault("tones", [TONES[0]])
    st.session_state.setdefault(f"{copy_type.key}_length", copy_type.default_length)
    for toggle_key, toggle in copy_type.toggles.items():
        st.session_state.setdefault(f"{copy_type.key}_{toggle_key}", toggle.default)
    with st.container(border=True, key="optional-details-card"):
        st.subheader("Optional Details", icon=":material/tune:")
        with st.form("optional_details"):
            st.text_input("Offer or discount", key="offer", placeholder=PH["offer"])
            st.text_area(
                "Problems it solves (one per line)",
                key="pain_points",
                placeholder=PH["pain_points"],
            )
            if copy_type.supports_cta:
                st.text_input("Exact call to action", key="cta", placeholder=PH["cta"])
            length_col, platform_col = st.columns(2)
            length_col.selectbox(
                copy_type.length_label,
                list(copy_type.lengths),
                key=f"{copy_type.key}_length",
                format_func=lambda value: length_hint(copy_type, value),
            )
            platform_col.selectbox(
                "Platform",
                copy_type.platforms,
                key=f"{copy_type.key}_platform",
            )
            st.multiselect(
                "Tone (one or more)",
                TONES,
                max_selections=MAX_TONES,
                key="tones",
                help=f"Pick up to {MAX_TONES}. Each tone is its own version.",
            )
            if copy_type.formats:
                st.selectbox(
                    "Format",
                    list(copy_type.formats),
                    key=f"{copy_type.key}_format",
                    help="Shot-by-shot output includes timestamps and visual directions.",
                )
                st.text_area(
                    "Shots you can film (used for shot-by-shot)",
                    key=f"{copy_type.key}_shots",
                    placeholder=PH["shots"],
                )
            for toggle_key, toggle in copy_type.toggles.items():
                st.checkbox(toggle.label, key=f"{copy_type.key}_{toggle_key}")
            if copy_type.keywords_label:
                st.text_input(
                    copy_type.keywords_label,
                    key=f"{copy_type.key}_keywords",
                    placeholder=PH["keywords"],
                )
            st.text_input("Words or claims to avoid", key="avoid", placeholder=PH["avoid"])
            st.text_area(
                "Extra details or specs (used only if there is space)",
                key="extra",
                placeholder=PH["extra"],
            )
            submitted = st.form_submit_button(
                f"Create {copy_type.noun}",
                type="primary",
                key="submit",
                icon=":material/auto_fix_high:",
                width="stretch",
            )
    remember_form_state()
    if submitted:
        create_copy(config)


def reuse_brief(position: int) -> None:
    history = st.session_state.get("history", [])
    if 0 <= position < len(history):
        apply_brief(st.session_state, history[position]["brief"])
        remember_form_state()
        st.switch_page(WORKSPACE_PAGE)


def switch_type(new_label: str) -> None:
    result = st.session_state.get("result")
    if not result:
        return
    new_type = TYPE_BY_LABEL[new_label]
    apply_brief(
        st.session_state,
        replace(result["brief"], copy_type=new_type, format="", platform=""),
    )
    st.session_state.pop("result", None)
    remember_form_state()
    st.switch_page(WORKSPACE_PAGE)


def send_to_video_builder(position: int) -> None:
    st.session_state["video_version"] = position
    st.session_state["video_handoff_requested"] = True
    remember_form_state()
    st.switch_page(VIDEO_PAGE)


def toggle_preview(expanded_key: str) -> None:
    st.session_state[expanded_key] = not st.session_state.get(expanded_key, False)


def render_script_output(config: SupabaseConfig | None) -> None:
    result = st.session_state.get("result")
    brief = result["brief"] if result else None
    copy_type = get_copy_type(brief.copy_type) if brief else None
    items = result["versions"] if result else []
    st.title("Script Output")
    if result:
        st.caption(
            "Use the copy icon on blocks in Raw Text, or send supported formats to Video Maker."
        )
        current_page_context = (
            st.session_state.get("page_context", "")
            if st.session_state.get("product_url", "").strip()
            == st.session_state.get("page_context_url", "")
            else ""
        )
        if any(
            unsupported_personal_experiences(
                item["text"], item.get("brief", brief), current_page_context
            )
            for item in items
        ):
            st.warning(
                "One or more drafts include a first-person product experience not stated in your "
                "brief. Verify or edit it before using."
            )
        validation_warnings = result.get("validation_warnings", [])
        if validation_warnings:
            st.warning(
                "Some requirements were still not met after one automatic correction attempt. "
                "Review these notes before using the copy:\n\n"
                + "\n".join(f"- {warning}" for warning in validation_warnings)
            )
    with st.container(border=True, key="output-card"):
        preview_tab, raw_tab = st.tabs(["Platform Preview", "Raw Text"], key="output_tabs")
        with preview_tab:
            if not result:
                st.info("Your platform preview will appear here after you generate copy.")
                st.caption("Complete Step 1 and Step 2 to see your generated output.")
            else:
                for index, item in enumerate(items):
                    with st.container(border=True, key=f"platform-preview-{index}"):
                        note = f" · {item['note']}" if item.get("note") else ""
                        platform = item.get("brief", brief).platform or "Preview"
                        st.caption(f"{platform} · Version {index + 1}{note}")
                        if item.get("assets"):
                            for asset_label in ("Video Script", "Social Caption", "Ad Copy"):
                                st.markdown(f"**{asset_label}**")
                                text = item["assets"][asset_label]
                                expanded_key = f"preview_expanded_campaign_{index}_{asset_label}"
                                expanded = st.session_state.get(expanded_key, False)
                                preview = text if expanded else text[:320].rstrip()
                                st.write(preview + ("…" if len(text) > 320 and not expanded else ""))
                                if len(text) > 320:
                                    st.button(
                                        "Show less" if expanded else "Show more",
                                        key=f"preview_toggle_campaign_{index}_{asset_label}",
                                        on_click=toggle_preview,
                                        args=(expanded_key,),
                                    )
                        elif brief.copy_type == "carousel":
                            slides = parse_carousel_slides(item["text"])
                            if slides:
                                for slide in slides:
                                    st.markdown(f"**Slide {slide['number']} · {slide['title']}**")
                                    st.write(slide["text"])
                            else:
                                st.warning("This response did not contain all five labeled slides.")
                                st.write(item["text"])
                        else:
                            text = item["text"]
                            st.markdown("**Content Writer AI**")
                            expanded_key = f"preview_expanded_{index}"
                            expanded = st.session_state.get(expanded_key, False)
                            preview = text if expanded else text[:420].rstrip()
                            st.write(preview + ("…" if len(text) > 420 and not expanded else ""))
                            if len(text) > 420:
                                st.button(
                                    "Show less" if expanded else "Show more",
                                    key=f"preview_toggle_{index}",
                                    on_click=toggle_preview,
                                    args=(expanded_key,),
                                )
                    if brief.copy_type in {"script", "campaign", "carousel"}:
                        action = (
                            "Send Slides to Video Builder"
                            if brief.copy_type == "carousel" else "Send to Video Builder"
                        )
                        st.button(
                            action,
                            key=f"send_video_{index}",
                            icon=":material/movie_edit:",
                            on_click=send_to_video_builder,
                            args=(index,),
                        )
        with raw_tab:
            if not result:
                st.caption("Generated copy will appear here with copy-ready text blocks.")
            else:
                for index, item in enumerate(items):
                    if item.get("assets"):
                        st.markdown(f"**Campaign pack {index + 1}**")
                        for asset_label in ("Video Script", "Social Caption", "Ad Copy"):
                            st.markdown(f"**{asset_label}**")
                            st.code(item["assets"][asset_label], language=None, wrap_lines=True)
                            if asset_label == "Video Script" and parse_shot_list(item["assets"][asset_label]):
                                st.markdown("**Spoken script**")
                                st.code(
                                    spoken_text(item["assets"][asset_label], item.get("brief", brief)),
                                    language=None,
                                    wrap_lines=True,
                                )
                    elif brief.copy_type == "carousel":
                        slides = parse_carousel_slides(item["text"])
                        if slides:
                            st.markdown(f"**Carousel / Thread · Version {index + 1}**")
                            st.code(item["text"], language=None, wrap_lines=True)
                            st.markdown("**Individual slides**")
                            for slide in slides:
                                st.code(
                                    f"SLIDE {slide['number']} | {slide['title']}\n{slide['text']}",
                                    language=None,
                                    wrap_lines=True,
                                )
                            st.markdown("**Numbered full thread**")
                            st.code(numbered_thread_text(slides), language=None, wrap_lines=True)
                        else:
                            st.code(item["text"], language=None, wrap_lines=True)
                    elif brief.copy_type == "script" and parse_shot_list(item["text"]):
                        st.markdown(f"**Full script · Version {index + 1}**")
                        st.code(item["text"], language=None, wrap_lines=True)
                        st.markdown("**Spoken script**")
                        st.code(
                            spoken_text(item["text"], item.get("brief", brief)),
                            language=None,
                            wrap_lines=True,
                        )
                    else:
                        st.code(item["text"], language=None, wrap_lines=True)

        if not result:
            st.page_link(
                WORKSPACE_PAGE,
                label="Start a brief",
                icon=":material/edit_note:",
            )

    if result and st.session_state.get("auth_user") and config:
        st.caption("Rate each version and optionally save feedback with your account.")
        with st.expander("Rate and review this result"):
            for index, item in enumerate(items):
                review_brief = item.get("brief", brief)
                with st.form(f"review_form_{index}"):
                    st.caption(f"Review version {index + 1}" +
                               (f" · {item['note']}" if item.get("note") else ""))
                    rating_key = f"review_rating_{index}"
                    st.session_state.setdefault(rating_key, 5)
                    rating = st.select_slider(
                        "Rating", options=[1, 2, 3, 4, 5], key=rating_key,
                    )
                    weak = st.text_area("What could be better?", key=f"review_weak_{index}")
                    rewrite = st.text_area(
                        "Your suggested rewrite (optional)", key=f"review_rewrite_{index}",
                    )
                    review_submitted = st.form_submit_button(
                        "Save review to my account", key=f"review_submit_{index}",
                    )
                if review_submitted:
                    review = make_review(review_brief, item, rating, weak, rewrite)
                    try:
                        saved_review = persistence.save_review(
                            config, st.session_state["auth_user"], review,
                        )
                    except SupabaseError as error:
                        st.error(f"Review was not saved: {error}")
                    else:
                        st.session_state.setdefault("saved_reviews", []).insert(0, saved_review)
                        st.success("Review saved to your account.")
    elif result:
        st.caption("Sign in to save a review to your account; guest reviews are not saved.")

    if result:
        st.divider()
        st.caption("Make a different format from this brief")
        other_labels = [label for label in LABELS if label != copy_type.label]
        for start in range(0, len(other_labels), 3):
            batch = other_labels[start:start + 3]
            for column, option in zip(st.columns(len(batch)), batch):
                button_label = (
                    "Make ad copy"
                    if option == "Ad copy"
                    else f"Make a {get_copy_type(TYPE_BY_LABEL[option]).noun}"
                )
                column.button(
                    button_label,
                    key=f"switch_{option}",
                    on_click=switch_type,
                    args=(option,),
                    width="stretch",
                )
    remember_form_state()


def render_video_maker() -> None:
    result = st.session_state.get("result")
    brief = result["brief"] if result else None
    items = result["versions"] if result else []
    st.title("Video Maker")
    with st.container(border=True, key="video-card"):
        st.caption(
            "Turn a script into a vertical video with optional product pictures or free locally "
            "drawn scene illustrations, voiceover, and captions."
        )
        if result:
            current_index = st.session_state.get("video_version", 0)
            if not 0 <= current_index < len(items):
                current_index = 0
                st.session_state["video_version"] = current_index
            labels = [
                f"Version {index + 1}" + (f" ({item['note']})" if item.get("note") else "")
                for index, item in enumerate(items)
            ]
            picked = st.selectbox(
                "Output to build from",
                list(range(len(items))),
                format_func=lambda index: labels[index],
                key="video_version",
            )
            selected = items[picked]
            video_brief = selected.get("brief", brief)
            video_text = selected.get("assets", {}).get("Video Script", selected["text"])
            if video_brief.copy_type == "carousel":
                slides = parse_carousel_slides(video_text)
                video_text = " ".join(slide["text"] for slide in slides)
                video_brief = replace(
                    video_brief, copy_type="script", format=VO_ONLY, length="30 seconds",
                )
                if not slides:
                    st.warning("The slides could not be parsed into video scenes. Copy them from Raw Text instead.")
                    video_text = ""
            elif video_brief.copy_type == "campaign":
                video_brief = replace(video_brief, copy_type="script")
        else:
            picked = 0
            video_brief = Brief(product="", audience="", qualities=[])
            video_text = ""
            st.info(
                "Generate a video script, campaign pack, or carousel first. "
                "The Make the video button unlocks when video-ready content is available."
            )
            st.page_link(
                WORKSPACE_PAGE,
                label="Start with a brief",
                icon=":material/edit_note:",
            )

        uploads = st.file_uploader(
            f"Product pictures (optional, up to {MAX_IMAGES}; JPG, PNG, WebP)",
            type=["jpg", "jpeg", "png", "webp"],
            accept_multiple_files=True,
            key="video_images",
        )
        if uploads:
            st.session_state["video_upload_cache"] = [
                {"name": upload.name, "data": upload.getvalue()}
                for upload in uploads[:MAX_IMAGES]
            ]
        cached_uploads = st.session_state.get("video_upload_cache", [])
        pictures = [upload["data"] for upload in cached_uploads]
        if uploads and len(uploads) > MAX_IMAGES:
            st.caption(f"Only the first {MAX_IMAGES} pictures are used.")
        elif cached_uploads and not uploads:
            st.caption("Previously selected pictures are kept for this browser session.")
        want_illustrations = st.checkbox(
            "Create AI-directed illustrations (free)",
            value=True,
            key="video_illustrations",
            help=(
                "Uses the script's visual directions to draw stylized scenes locally. "
                "No image-generation API is called; these are not photorealistic or exact product screenshots."
            ),
        )
        if want_illustrations:
            st.caption(
                "Drawn locally from the script's scene directions; stylized graphics, not exact product screenshots."
            )
        else:
            st.caption("Turn this on for free locally rendered illustrations when you have no product pictures.")
        want_voice = st.checkbox(
            "Add a voiceover (free Microsoft voice)", value=True, key="video_voice",
        )
        voice_choices = video_assets.voice_options("English")
        voice_col, speed_col = st.columns([2, 1])
        voice_label = voice_col.selectbox(
            "Voice",
            list(voice_choices),
            key="video_voice_label",
            disabled=not want_voice,
            help="Natural voices sound more human. Clear and British voices are steadier but flatter.",
        )
        speed_label = speed_col.selectbox(
            "Speed",
            ["Slower", "Normal", "Faster"],
            index=1,
            key="video_voice_speed",
            disabled=not want_voice,
        )
        voice_name = voice_choices[voice_label]
        voice_rate = {"Slower": "-8%", "Normal": "+0%", "Faster": "+8%"}[speed_label]
        voice_label_lower = voice_label.lower()
        voice_gender = "Male" if (
            "male" in voice_label_lower and "female" not in voice_label_lower
        ) else "Female"
        sample_text = (
            spoken_text(video_text, video_brief)
            or "Here's how your voiceover will sound. Clear, natural, and easy to follow."
        ).strip()
        if len(sample_text) > 180:
            sample_text = sample_text[:180].rsplit(" ", 1)[0] + "..."
        if want_voice and st.button("Preview this voice", key="preview_voice"):
            preview_dir = Path(tempfile.mkdtemp(prefix="voice_preview_"))
            try:
                with st.spinner("Making a short sample..."):
                    preview_path = preview_dir / "preview.mp3"
                    video_assets.synthesize(
                        sample_text, voice_name, preview_path, rate=voice_rate,
                    )
                    preview_bytes = preview_path.read_bytes()
                st.audio(preview_bytes, format="audio/mp3")
                st.caption(f"Voice preview text: {sample_text}")
            except AssetError as error:
                st.warning(str(error))
            finally:
                shutil.rmtree(preview_dir, ignore_errors=True)

        has_on_screen_text = bool(parse_shot_list(video_text))
        captions_key = f"video_captions_{picked}" if result else "video_captions_placeholder"
        want_captions = st.checkbox(
            "Show captions of the voiceover",
            value=not has_on_screen_text,
            key=captions_key,
        )
        video_request = VideoRequest(
            text=video_text,
            brief=video_brief,
            images=pictures,
            voice=want_voice,
            voice_gender=voice_gender,
            voice_name=voice_name,
            voice_rate=voice_rate,
            captions=want_captions,
            illustrations=want_illustrations,
        )
        plan = video_pipeline.build_plan(video_request) if result and video_text else []
        editor_valid = True
        if plan:
            data_key = f"video_scene_data_{picked}"
            signature_key = f"video_scene_signature_{picked}"
            signature = f"{video_brief.product}\0{video_text}"
            original_scenes = initial_scenes(video_text, video_brief)
            source_choices = tuple(
                choice for choice in SOURCE_CHOICES
                if (choice != "AI illustration" or want_illustrations)
                and (choice != "My product image" or bool(pictures))
            )
            if st.session_state.get(signature_key) != signature:
                scenes = original_scenes
                for index, scene in enumerate(scenes):
                    legacy_source = st.session_state.get(f"video_src_{picked}_{index}", "Auto")
                    if legacy_source in source_choices:
                        scene.source = legacy_source
                st.session_state[signature_key] = signature
                st.session_state[data_key] = scenes
            scenes = st.session_state.get(data_key, original_scenes)
            if not isinstance(scenes, list) or not all(
                isinstance(scene, EditableScene) for scene in scenes
            ):
                scenes = original_scenes
                st.session_state[data_key] = scenes

            with st.expander(f"Edit storyboard ({len(scenes)} scenes)"):
                st.caption(
                    "Adjust scenes, then rebuild. After any edit, selected durations are minimums "
                    "and voiceover may extend them; narration is never cut off. Unedited "
                    "voiceover-only scripts continue to fit their timing to the narration."
                )
                with st.container(horizontal=True):
                    add_scene = st.button(
                        "Add scene",
                        key=f"video_scene_action_{picked}_add",
                        disabled=len(scenes) >= MAX_SEGMENTS,
                        icon=":material/add:",
                    )
                    reset_scenes = st.button(
                        "Reset storyboard",
                        key=f"video_scene_action_{picked}_reset",
                        icon=":material/restart_alt:",
                    )
                if reset_scenes:
                    scenes = original_scenes
                    st.session_state[data_key] = scenes
                    st.rerun()
                if add_scene:
                    scenes = [
                        *scenes,
                        EditableScene(
                            scene_id=uuid.uuid4().hex[:12],
                            seconds=3,
                            visual="",
                            voiceover="",
                            on_screen="",
                            caption="",
                        ),
                    ]
                    st.session_state[data_key] = scenes
                    st.rerun()

                cursor = 0
                for index, scene in enumerate(scenes):
                    start = cursor
                    cursor += scene.seconds
                    with st.container(border=True):
                        st.markdown(f"**Scene {index + 1}** · {start}-{cursor}s")
                        scene.seconds = int(st.number_input(
                            "Length (seconds)",
                            min_value=1,
                            max_value=MAX_TOTAL_SECONDS,
                            value=scene.seconds,
                            step=1,
                            key=f"video_scene_field_{picked}_{scene.scene_id}_seconds",
                        ))
                        scene.visual = st.text_area(
                            "Visual direction",
                            value=scene.visual,
                            key=f"video_scene_field_{picked}_{scene.scene_id}_visual",
                            help="Describe what should appear in this scene.",
                        )
                        scene.voiceover = st.text_area(
                            "Voiceover",
                            value=scene.voiceover,
                            key=f"video_scene_field_{picked}_{scene.scene_id}_voiceover",
                        )
                        scene.on_screen = st.text_input(
                            "On-screen text",
                            value=scene.on_screen,
                            key=f"video_scene_field_{picked}_{scene.scene_id}_on_screen",
                        )
                        scene.caption = st.text_input(
                            "Caption",
                            value=scene.caption,
                            key=f"video_scene_field_{picked}_{scene.scene_id}_caption",
                            disabled=not want_captions,
                            help="Leave blank to hide this scene's caption.",
                        )
                        source_key = (
                            f"video_scene_field_{picked}_{scene.scene_id}_source"
                        )
                        if scene.source not in source_choices:
                            scene.source = "Auto"
                            if source_key in st.session_state:
                                st.session_state[source_key] = "Auto"
                        scene.source = st.selectbox(
                            "Visual source",
                            source_choices,
                            index=source_choices.index(scene.source),
                            key=source_key,
                            help="Auto picks an available product picture, illustration, or text card.",
                        )
                        with st.container(horizontal=True):
                            move_earlier = st.button(
                                "Move earlier",
                                key=f"video_scene_action_{picked}_{scene.scene_id}_up",
                                disabled=index == 0,
                                icon=":material/arrow_upward:",
                            )
                            move_later = st.button(
                                "Move later",
                                key=f"video_scene_action_{picked}_{scene.scene_id}_down",
                                disabled=index == len(scenes) - 1,
                                icon=":material/arrow_downward:",
                            )
                            duplicate_scene = st.button(
                                "Duplicate",
                                key=f"video_scene_action_{picked}_{scene.scene_id}_duplicate",
                                disabled=len(scenes) >= MAX_SEGMENTS,
                                icon=":material/content_copy:",
                            )
                            delete_scene = st.button(
                                "Delete",
                                key=f"video_scene_action_{picked}_{scene.scene_id}_delete",
                                disabled=len(scenes) <= 1,
                                icon=":material/delete:",
                            )
                    if move_earlier:
                        scenes[index - 1], scenes[index] = scenes[index], scenes[index - 1]
                        st.session_state[data_key] = scenes
                        st.rerun()
                    if move_later:
                        scenes[index], scenes[index + 1] = scenes[index + 1], scenes[index]
                        st.session_state[data_key] = scenes
                        st.rerun()
                    if duplicate_scene:
                        scenes.insert(
                            index + 1,
                            replace(scene, scene_id=uuid.uuid4().hex[:12]),
                        )
                        st.session_state[data_key] = scenes
                        st.rerun()
                    if delete_scene:
                        del scenes[index]
                        st.session_state[data_key] = scenes
                        st.rerun()
                st.session_state[data_key] = scenes

                total_seconds = sum(scene.seconds for scene in scenes)
                if total_seconds > MAX_TOTAL_SECONDS:
                    st.error(
                        f"Scene durations cannot total more than {MAX_TOTAL_SECONDS} seconds."
                    )
                    editor_valid = False
                else:
                    st.caption(
                        f"Selected scene lengths: {total_seconds} seconds; narration can change "
                        "the rendered duration."
                    )

            changed = scene_edits_changed(scenes, original_scenes)
            video_request.overrides = {
                index: scene.source
                for index, scene in enumerate(scenes)
                if scene.source != "Auto"
            }
            video_request.caption_overrides = {
                index: scene.caption for index, scene in enumerate(scenes)
            }
            if changed:
                try:
                    video_request.text = serialize_scenes(scenes)
                    video_request.preserve_scene_timing = True
                except ValueError as error:
                    st.error(str(error))
                    editor_valid = False
            plan = video_pipeline.build_plan(video_request) if editor_valid else plan
        elif result:
            st.info("This output has no text to turn into a video.")
        if st.session_state.pop("video_handoff_requested", False):
            st.success("Output sent to the Video Maker.")

        make_video_clicked = st.button(
            "Make the video",
            key="make_video",
            type="primary",
            disabled=not bool(plan) or not editor_valid,
            icon=":material/movie_creation:",
        )
        if make_video_clicked:
            made_so_far = st.session_state.get("videos_made", 0)
            if made_so_far >= VIDEO_LIMIT:
                st.warning(
                    f"That is the most videos for one visit ({VIDEO_LIMIT}). Reload to start again."
                )
            else:
                progress = st.progress(0.0, text="Starting")
                try:
                    made = video_pipeline.make_video(
                        video_request,
                        progress=lambda fraction, message: progress.progress(
                            min(fraction, 1.0), text=message,
                        ),
                    )
                    video_bytes = made.path.read_bytes()
                    shutil.rmtree(made.path.parent, ignore_errors=True)
                    st.session_state["video_result"] = {
                        "bytes": video_bytes,
                        "seconds": made.seconds,
                        "notes": made.notes,
                    }
                    st.session_state["videos_made"] = made_so_far + 1
                    sid = st.session_state.setdefault("sid", uuid.uuid4().hex[:6])
                    _log_note(sid, f"Made a video: {len(made.plan)} parts, {made.seconds:.0f}s")
                    st.rerun()
                except RenderError as error:
                    st.error(str(error))
                except Exception:
                    st.error("Something went wrong making the video. Try again, or with fewer pictures.")
                finally:
                    progress.empty()

        ready = st.session_state.get("video_result")
        if ready:
            st.video(
                ready["bytes"],
                format="video/mp4",
                alt="Vertical product video made from the selected script",
                width="stretch",
            )
            st.download_button(
                "Download the video (.mp4)",
                ready["bytes"],
                "content-writer-ai-video.mp4",
                "video/mp4",
                key="dl_video",
                icon=":material/download:",
            )
            st.caption(f"{ready['seconds']:.1f} seconds · rendered at 720 × 1280.")
            for note in ready["notes"]:
                st.warning(note)
            st.caption(
                "Check the voice, captions and pictures before you post. You are responsible for "
                "having the right to use any pictures you upload."
            )
        else:
            with st.container(key="video-preview-empty"):
                st.markdown("### :material/video_library:")
                st.markdown("Your rendered video will appear here")
                st.caption("The preview frame does not change the resolution of your MP4 download.")
    remember_form_state()


def render_workspace_footer() -> None:
    with st.expander("How Content Writer AI works"):
        st.markdown(
            "1. **Share a brief.** Enter your product, audience and benefits, or paste a public "
            "product-page URL. If key fields are blank, the app fetches visible page text.\n"
            "2. **Build one prompt.** The app combines your details with the format rules and "
            "relevant examples.\n"
            "3. **Generate and check.** Gemini returns structured copy. The app checks its "
            "format and requirements, then requests one correction if needed."
        )
    privacy_file = BASE_DIR / "PRIVACY.md"
    if privacy_file.exists():
        with st.expander("Privacy"):
            if _webhook_configured():
                st.checkbox(
                    "Help improve the tool by sharing my brief and result with the developer",
                    value=False,
                    key="share_consent",
                )
            st.markdown(privacy_file.read_text(encoding="utf-8"))
