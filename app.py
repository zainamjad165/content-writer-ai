"""Content Writer AI - generate ready-to-use copy from one comprehensive Gemini prompt."""
from __future__ import annotations

import hmac
import os
import shutil
import tempfile
import uuid
from dataclasses import replace
from datetime import datetime
from pathlib import Path

import streamlit as st

from feedback import (DiscordExportError, feedback_csv_bytes, generation_messages,
                      history_messages, note_messages, post_discord, post_discord_async)
from exports import history_csv, parse_shot_list
from video_pipeline import MAX_IMAGES, VideoRequest, build_plan, make_video
from video_plan import SOURCE_CHOICES
from video_assets import AssetError, synthesize, voice_options
from video_render import RenderError
from llm import DEFAULT_MODEL, LLMError, generate
from brief_state import apply_brief
from page_context import PageFetchError, PageContext, fetch_page_context
from prompt import (COPY_TYPES, LOCALIZATION_CHOICES, TONES, Brief, build_prompt,
                    campaign_pack_text, get_copy_type, length_hint, parse_campaign_pack,
                    parse_versions, spoken_text)

BASE_DIR = Path(__file__).parent
MAX_TONES = 4

# Every placeholder describes ONE example product so a new user sees how a brief fits together.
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

# A complete, ready-to-run example for each outcome. "Load example" writes these straight
# into the form widgets (keys must match the widgets below).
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
}


# ---------- config helpers ----------
def load_dotenv(path: Path = BASE_DIR / ".env") -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, _, value = line.partition("=")
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def get_setting(name: str, default: str = "") -> str:
    try:
        if name in st.secrets:
            return str(st.secrets[name])
    except Exception:
        pass
    return os.environ.get(name, default)


# ---------- app ----------
load_dotenv()
FEEDBACK_FILE = Path(get_setting("FEEDBACK_FILE", str(BASE_DIR / "feedback" / "feedback.csv")))
st.set_page_config(page_title="Content Writer AI", page_icon=":material/edit_note:", layout="centered")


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

sid = st.session_state.setdefault("sid", uuid.uuid4().hex[:6])
WEBHOOK_CONFIGURED = get_setting("DISCORD_WEBHOOK_URL")

# Opt-in: logging only happens if the webhook exists AND the user agreed.
def logging_on() -> bool:
    return bool(WEBHOOK_CONFIGURED) and bool(st.session_state.get("share_consent"))


def WEBHOOK() -> str:
    return WEBHOOK_CONFIGURED if logging_on() else ""


st.title("Content Writer AI", icon=":material/edit_note:")
st.caption("Share your brief once. Gemini combines it with the writing rules and constraints to create "
           "ready-to-use copy in one request.")

CREATIVITY = 0.8


def _versions_setting() -> int:
    try:
        return max(1, min(3, int(get_setting("VERSIONS_PER_REQUEST", "1"))))
    except ValueError:
        return 1


VERSIONS = _versions_setting()
VIDEO_LIMIT = 5
MODEL = get_setting("GEMINI_MODEL", DEFAULT_MODEL)

def ai(system: str, user: str, temperature: float) -> str:
    st.session_state["ai_requests"] = st.session_state.get("ai_requests", 0) + 1
    return generate(system, user, get_setting("GEMINI_API_KEY"), model=MODEL,
                    temperature=temperature)


def log_generation(brief: Brief, entries: list) -> None:
    if not WEBHOOK():
        return
    settings = f"Settings: {len(entries)} version(s), creativity {CREATIVITY}, model {MODEL}"
    post_discord_async(WEBHOOK(), generation_messages(
        sid, brief, entries, settings, st.session_state.get("ai_requests", 0)))


def log_note(text: str) -> None:
    if WEBHOOK():
        post_discord_async(WEBHOOK(), note_messages(sid, text))


def send_history_on_download() -> None:
    st.session_state.pop("history_discord_result", None)
    if not st.session_state.get("history_discord_consent"):
        return
    history = st.session_state.get("history", [])
    if not history:
        st.session_state["history_discord_result"] = ("error", "There is no history to send.")
        return
    try:
        messages = history_messages(sid, history)
        if not post_discord(WEBHOOK_CONFIGURED, messages):
            raise DiscordExportError("Discord could not receive all history results. Try again.")
    except DiscordExportError as error:
        st.session_state["history_discord_result"] = ("error", str(error))
    else:
        st.session_state["history_discord_result"] = (
            "success", "History results sent to Discord as separate messages."
        )


def remember(item: dict) -> None:
    history = st.session_state.setdefault("history", [])
    history.append({"time": datetime.now().isoformat(timespec="seconds"), "brief": item["brief"],
                    "text": item["text"], "note": item.get("note", "")})
    del history[:-50]


def reuse_brief(position: int) -> None:
    history = st.session_state.get("history", [])
    if 0 <= position < len(history):
        apply_brief(st.session_state, history[position]["brief"])


def load_example(label: str) -> None:
    values = EXAMPLES.get(label, {})
    st.session_state["copy_type_label"] = label
    for key, value in values.items():
        st.session_state[key] = value


def _page_suggestions(page: PageContext) -> tuple[str, str, str]:
    qualities = [heading for heading in page.headings if heading.casefold() != page.title.casefold()]
    if not qualities and page.description:
        qualities = [page.description]
    elif page.description and len(qualities) < 2:
        qualities.append(page.description)
    return page.title, "\n".join(qualities[:5]), "\n".join(page.offers[:3])


def switch_type(new_label: str) -> None:
    result = st.session_state.get("result")
    if not result:
        return
    nb = replace(result["brief"], copy_type=type_by_label[new_label], format="", platform="")
    apply_brief(st.session_state, nb)
    st.session_state.pop("result", None)


# ---------- Step 1: what do you want to create ----------
type_by_label = {ct.label: key for key, ct in COPY_TYPES.items()}
labels = list(type_by_label)
captions = {
    "Video script": "Voiceover or full shot-by-shot plan",
    "Social media caption": "Instagram, Facebook, TikTok or LinkedIn",
    "Ad copy": "Facebook, Instagram or Google Search",
    "Product description": "Website, Daraz, Amazon or shop",
    "Full Campaign Pack": "Video script, social caption and ad copy in one request",
}
with st.container(border=True):
    st.subheader("Step 1: Choose a format", icon=":material/tune:")
    st.caption("Select what you want to create, or load an example to get started.")
    chosen = st.radio("Choose a format", labels, key="copy_type_label",
                      captions=[captions.get(label, "") for label in labels],
                      label_visibility="collapsed")
    ct = get_copy_type(type_by_label[chosen])
    st.button(f"Load a {ct.noun} example", key="load_example",
              on_click=load_example, args=(chosen,), icon=":material/bolt:")

st.session_state.setdefault("tones", [TONES[0]])
st.session_state.setdefault(f"{ct.key}_length", ct.default_length)
for _key, _toggle in ct.toggles.items():
    st.session_state.setdefault(f"{ct.key}_{_key}", _toggle.default)

# ---------- Optional page link ----------
with st.container(border=True):
    st.text_input(
        "Product / Landing Page URL",
        key="product_url",
        placeholder="https://example.com/product",
        help="Paste a public product page to use its visible details in your brief.",
    )
    if st.button("Auto-Fill from URL", key="autofill_url", icon=":material/auto_awesome:"):
        entered_url = st.session_state.get("product_url", "").strip()
        with st.spinner("Reading the public product page..."):
            try:
                page = fetch_page_context(entered_url)
            except PageFetchError as error:
                st.session_state["page_fetch_status"] = (entered_url, "error", str(error))
            else:
                st.session_state["page_context"] = page.text
                st.session_state["page_context_url"] = entered_url
                suggested_product, suggested_qualities, suggested_offer = _page_suggestions(page)
                if not st.session_state.get("product"):
                    st.session_state["product"] = suggested_product
                if not st.session_state.get("qualities") and suggested_qualities:
                    st.session_state["qualities"] = suggested_qualities
                if not st.session_state.get("offer") and suggested_offer:
                    st.session_state["offer"] = suggested_offer
                st.session_state["page_fetch_status"] = (
                    entered_url, "success",
                    "Page details added. Review the suggested fields, then create your copy.",
                )
        st.rerun()
    fetch_status = st.session_state.get("page_fetch_status")
    current_url = st.session_state.get("product_url", "").strip()
    if fetch_status and fetch_status[0] == current_url:
        if fetch_status[1] == "success":
            st.success(fetch_status[2])
        else:
            st.error(fetch_status[2])
    st.caption("If key brief fields are blank, submitting with a URL fetches the page text automatically.")

# ---------- The form ----------
with st.form("brief"):
    st.subheader("Step 2: Tell us about your product", icon=":material/edit_note:")
    st.caption("Enter these details, or paste a public page link above and leave page-covered fields blank.")
    product = st.text_input("What are you promoting?", key="product", placeholder=PH["product"])
    audience = st.text_input("Who is it for?", key="audience", placeholder=PH["audience"])
    qualities = st.text_area("Main benefits (one per line, 2-4 works best; all are used)",
                             key="qualities", placeholder=PH["qualities"])
    natural_mode = st.checkbox(
        "Zero-Cliché / Natural Mode",
        key="natural_mode",
        help="Avoid common AI buzzwords and keep the writing natural and conversational.",
    )
    target_market = st.selectbox(
        "Target Market / Localization",
        LOCALIZATION_CHOICES,
        key="target_market",
        help="Adjust local phrasing without changing product facts or converting prices.",
    )

    with st.expander("More details (optional)", icon=":material/tune:"):
        offer = st.text_input("Offer or discount", key="offer", placeholder=PH["offer"])
        pain_points = st.text_area("Problems it solves (one per line)", key="pain_points",
                                   placeholder=PH["pain_points"])
        cta = (st.text_input("Exact call to action", key="cta", placeholder=PH["cta"])
               if ct.supports_cta else "")
        lengths = list(ct.lengths)
        length_col, platform_col = st.columns(2)
        length = length_col.selectbox(ct.length_label, lengths, key=f"{ct.key}_length",
                                      format_func=lambda k: length_hint(ct, k))
        platform = platform_col.selectbox("Platform", ct.platforms, key=f"{ct.key}_platform")
        tones = st.multiselect("Tone (one or more)", TONES, max_selections=MAX_TONES, key="tones",
                               help=f"Pick up to {MAX_TONES}. Each tone is its own version.")
        fmt_choice, shots = "", ""
        if ct.formats:
            fmt_choice = st.selectbox("Format", list(ct.formats), key=f"{ct.key}_format",
                                      help="Shot-by-shot gives timestamps with a visual, "
                                           "voiceover and on-screen text per segment.")
            shots = st.text_area("Shots you can film (used for shot-by-shot)",
                                 key=f"{ct.key}_shots", placeholder=PH["shots"])
        toggle_values = {}
        if ct.toggles:
            for col, (tkey, toggle) in zip(st.columns(len(ct.toggles)), ct.toggles.items()):
                toggle_values[tkey] = col.checkbox(toggle.label, key=f"{ct.key}_{tkey}")
        keywords = (st.text_input(ct.keywords_label, key=f"{ct.key}_keywords",
                                  placeholder=PH["keywords"]) if ct.keywords_label else "")
        avoid = st.text_input("Words or claims to avoid", key="avoid", placeholder=PH["avoid"])
        extra = st.text_area("Extra details or specs (used only if there is space)", key="extra",
                             placeholder=PH["extra"])

    submitted = st.form_submit_button(f"Create {ct.noun}", type="primary",
                                      use_container_width=True, key="submit")

# Defaults for optional fields when the expander was never opened this run.
offer = st.session_state.get("offer", "")
pain_points = st.session_state.get("pain_points", "")
cta = st.session_state.get("cta", "") if ct.supports_cta else ""
language = st.session_state.get("language", "English")
length = st.session_state.get(f"{ct.key}_length", ct.default_length)
tones = st.session_state.get("tones") or [TONES[0]]
platform = st.session_state.get(f"{ct.key}_platform", ct.platforms[0])
fmt_choice = st.session_state.get(f"{ct.key}_format", "") if ct.formats else ""
shots = st.session_state.get(f"{ct.key}_shots", "") if ct.formats else ""
keywords = st.session_state.get(f"{ct.key}_keywords", "") if ct.keywords_label else ""
avoid = st.session_state.get("avoid", "")
extra = st.session_state.get("extra", "")
toggle_values = {k: st.session_state.get(f"{ct.key}_{k}", t.default) for k, t in ct.toggles.items()}

if submitted:
    page_url = st.session_state.get("product_url", "").strip()
    cached_url = st.session_state.get("page_context_url", "")
    page_context = (st.session_state.get("page_context", "")
                    if page_url and page_url == cached_url else "")
    page_fetch_error = ""
    if page_url and not page_context and (not product.strip() or not audience.strip()
                                          or not qualities.strip()):
        with st.spinner("Reading the public product page..."):
            try:
                page = fetch_page_context(page_url)
            except PageFetchError as error:
                page_fetch_error = str(error)
            else:
                page_context = page.text
                suggested_product, suggested_qualities, suggested_offer = _page_suggestions(page)
                product = product.strip() or suggested_product
                qualities = qualities.strip() or suggested_qualities
                offer = offer.strip() or suggested_offer
                st.session_state["page_context"] = page_context
                st.session_state["page_context_url"] = page_url
    if page_fetch_error:
        st.error(page_fetch_error)
    else:
        brief = Brief(
            product=product, audience=audience, qualities=qualities.splitlines(), offer=offer,
            language=language, length=length, tone=tones[0], platform=platform, avoid=avoid,
            extra=extra, versions=VERSIONS, copy_type=ct.key, toggles=toggle_values,
            keywords=keywords, format=fmt_choice, pain_points=pain_points.splitlines(),
            shots=shots, cta=cta, natural_mode=natural_mode, target_market=target_market)
        missing = brief.missing()
        if missing and not page_context:
            names = {"product": "what you are promoting", "audience": "who it is for",
                     "qualities": "the main benefits"}
            st.warning("Please fill in: " + ", ".join(names.get(m, m) for m in missing)
                       + " or paste a public product page URL.")
        else:
            tone_sequence = [tone for tone in tones for _ in range(VERSIONS)]
            prompt_brief = replace(brief, versions=len(tone_sequence))
            angle = st.session_state.get("gen_count", 0)
            system, user = build_prompt(prompt_brief, angle_offset=angle,
                                        version_tones=tone_sequence, page_context=page_context)
            items, failure = [], ""
            with st.status(f"Creating your {ct.noun}...", expanded=True) as status:
                st.write("✍️ Sending your brief and all writing constraints to Gemini")
                try:
                    text = ai(system, user, CREATIVITY)
                except LLMError as error:
                    failure = str(error)
                else:
                    st.session_state["gen_count"] = angle + 1
                    drafts = parse_versions(text)
                    if drafts:
                        tone_counts = {}
                        for index, draft in enumerate(drafts):
                            assets = parse_campaign_pack(draft) if brief.copy_type == "campaign" else None
                            if brief.copy_type == "campaign" and not assets:
                                failure = ("The AI returned an incomplete campaign pack. "
                                           "Please try again.")
                                items = []
                                break
                            tone = tone_sequence[min(index, len(tone_sequence) - 1)]
                            tone_counts[tone] = tone_counts.get(tone, 0) + 1
                            note = ""
                            if VERSIONS > 1:
                                note = f"{tone} · option {tone_counts[tone]}"
                            elif len(tones) > 1:
                                note = tone
                            tone_brief = replace(brief, tone=tone, versions=1)
                            item_text = campaign_pack_text(assets) if assets else draft
                            item = {"text": item_text, "note": note, "brief": tone_brief}
                            if assets:
                                item["assets"] = assets
                            items.append(item)
                        if items and not failure:
                            for item in items:
                                remember(item)
                            log_generation(replace(brief, tone=", ".join(tones)), [
                                {"text": item["text"], "note": "Shown to the user"}
                                for item in items
                            ])
                    else:
                        failure = "The AI returned nothing. Try again."
                status.update(label="Done" if items else "Could not finish",
                              state="complete" if items else "error")
            if items:
                st.session_state.pop("video_result", None)
                st.session_state["result"] = {"brief": brief, "versions": items}
            else:
                st.session_state.pop("result", None)
                st.error(failure)

# ---------- Result ----------
result = st.session_state.get("result")
if result:
    brief = result["brief"]
    result_type = get_copy_type(brief.copy_type)
    items = result["versions"]
    st.subheader(f"Your {result_type.noun}" + ("s" if len(items) > 1 else ""))

    for idx, item in enumerate(list(items)):
        vbrief = item.get("brief", brief)
        n = idx + 1
        note = f"  ·  {item['note']}" if item["note"] else ""
        if item.get("assets"):
            st.markdown(f"**Campaign pack {n}**{note}")
            for asset_label in ("Video Script", "Social Caption", "Ad Copy"):
                with st.container(border=True):
                    st.markdown(f"**{asset_label}**")
                    st.code(item["assets"][asset_label], language=None, wrap_lines=True)
        else:
            st.markdown(f"**Version {n}**{note}")
            st.code(item["text"], language=None, wrap_lines=True)

    # Reuse the same brief for another format.
    st.divider()
    st.caption("Reuse these details for another format")
    other_types = [lab for lab in labels if lab != result_type.label]
    for col, lab in zip(st.columns(len(other_types)), other_types):
        col.button(f"Make a {get_copy_type(type_by_label[lab]).noun}", key=f"switch_{lab}",
                   on_click=switch_type, args=(lab,), use_container_width=True)

    # ---------- Video ----------
    st.divider()
    st.subheader("🎬 Make a video from this script")
    st.caption("Create a vertical video with your product pictures or clean text cards, optional "
               "voiceover and on-screen captions.")
    vlabels = [f"Version {i + 1}" + (f" ({it['note']})" if it.get("note") else "")
               for i, it in enumerate(items)]
    picked = st.selectbox("Which version?", list(range(len(items))), format_func=lambda i: vlabels[i],
                          key="video_version")
    vchosen = items[picked]
    video_brief = vchosen.get("brief", brief)
    video_text = vchosen.get("assets", {}).get("Video Script", vchosen["text"])
    if video_brief.copy_type == "campaign":
        video_brief = replace(video_brief, copy_type="script")
    uploads = st.file_uploader(f"Your product pictures (optional, up to {MAX_IMAGES}; JPG, PNG, WebP)",
                               type=["jpg", "jpeg", "png", "webp"], accept_multiple_files=True,
                               key="video_images")
    pictures = [u.getvalue() for u in (uploads or [])[:MAX_IMAGES]]
    if uploads and len(uploads) > MAX_IMAGES:
        st.caption(f"Only the first {MAX_IMAGES} pictures are used.")
    want_voice = st.checkbox("Add a voiceover (free Microsoft voice)", value=True, key="video_voice")
    voice_choices = voice_options("English")

    vc1, vc2 = st.columns([2, 1])
    voice_label = vc1.selectbox(
        "Voice",
        list(voice_choices),
        key="video_voice_label",
        disabled=not want_voice,
        help="Natural voices sound more human. Clear and British voices are steadier but flatter.",
    )
    speed_label = vc2.selectbox(
        "Speed",
        ["Slower", "Normal", "Faster"],
        index=1,
        key="video_voice_speed",
        disabled=not want_voice,
    )

    voice_name = voice_choices[voice_label]
    voice_rate = {"Slower": "-8%", "Normal": "+0%", "Faster": "+8%"}[speed_label]
    voice_label_lower = voice_label.lower()
    voice_gender = "Male" if ("male" in voice_label_lower and "female" not in voice_label_lower) else "Female"

    sample_text = (spoken_text(video_text, video_brief) or
                   "Here's how your voiceover will sound. Clear, natural, and easy to follow.").strip()
    if len(sample_text) > 180:
        sample_text = sample_text[:180].rsplit(" ", 1)[0] + "..."

    if want_voice and st.button("Preview this voice", key="preview_voice"):
        preview_dir = Path(tempfile.mkdtemp(prefix="voice_preview_"))
        try:
            with st.spinner("Making a short sample..."):
                preview_path = preview_dir / "preview.mp3"
                synthesize(sample_text, voice_name, preview_path, rate=voice_rate)
                preview_bytes = preview_path.read_bytes()
            st.audio(preview_bytes, format="audio/mp3")
            st.caption(f"Voice preview text: {sample_text}")
        except AssetError as err:
            st.warning(str(err))
        finally:
            shutil.rmtree(preview_dir, ignore_errors=True)
    has_on_screen_text = bool(parse_shot_list(video_text))
    want_captions = st.checkbox("Show captions of the voiceover", value=not has_on_screen_text,
                                key=f"video_captions_{picked}")
    video_request = VideoRequest(text=video_text, brief=video_brief, images=pictures,
                                 voice=want_voice, voice_gender=voice_gender,
                                 voice_name=voice_name, voice_rate=voice_rate,
                                 captions=want_captions)
    auto_plan = build_plan(video_request)
    if not auto_plan:
        st.info("This version has no text to turn into a video.")
    else:
        overrides = {}
        with st.expander(f"What the video will show ({len(auto_plan)} parts)"):
            for row in auto_plan:
                label = f"{row['time']}: {row['visual'] or row['voiceover']}"[:90]
                choice = st.selectbox(label, SOURCE_CHOICES, key=f"video_src_{picked}_{row['index']}",
                                      help=f"Automatic choice: {row['source']}")
                if choice != "Auto":
                    overrides[row["index"]] = choice
            video_request.overrides = overrides
        made_so_far = st.session_state.get("videos_made", 0)
        if st.button("🎬 Make the video", key="make_video", type="primary"):
            if made_so_far >= VIDEO_LIMIT:
                st.warning(f"That is the most videos for one visit ({VIDEO_LIMIT}). Reload to start again.")
            else:
                bar = st.progress(0.0, text="Starting")
                try:
                    made = make_video(video_request,
                                      progress=lambda f, m: bar.progress(min(f, 1.0), text=m))
                    video_bytes = made.path.read_bytes()
                    shutil.rmtree(made.path.parent, ignore_errors=True)
                    st.session_state["video_result"] = {"bytes": video_bytes, "seconds": made.seconds,
                                                         "notes": made.notes}
                    st.session_state["videos_made"] = made_so_far + 1
                    log_note(f"Made a video: {len(made.plan)} parts, {made.seconds:.0f}s")
                except RenderError as error:
                    st.error(str(error))
                except Exception:
                    st.error("Something went wrong making the video. Try again, or with fewer pictures.")
                finally:
                    bar.empty()
    ready = st.session_state.get("video_result")
    if ready:
        st.video(ready["bytes"], format="video/mp4",
                 alt="Vertical product video made from the selected script")
        st.download_button("⬇️ Download the video (.mp4)", ready["bytes"],
                           "content-writer-ai-video.mp4", "video/mp4", key="dl_video")
        st.caption(f"{ready['seconds']:.0f} seconds, vertical 720 x 1280.")
        for note in ready["notes"]:
            st.warning(note)
        st.caption("Check the voice, captions and pictures before you post. You are responsible for having the "
                   "right to use any pictures you upload.")

# ---------- Recent work ----------
history = st.session_state.get("history", [])
if history:
    with st.expander(f"History of this visit ({len(history)})"):
        for position in range(len(history) - 1, max(len(history) - 21, -1), -1):
            entry = history[position]
            hb = entry["brief"]
            st.markdown(f"**{entry['time'][11:]}** · {get_copy_type(hb.copy_type).label} · "
                        f"{hb.product[:40]} · {hb.tone}"
                        + (f" · {entry['note']}" if entry["note"] else ""))
            st.text_area("Text", value=entry["text"], height=120, disabled=True,
                         key=f"hist_text_{position}", label_visibility="collapsed")
            st.button("Use this brief again", key=f"hist_{position}",
                      on_click=reuse_brief, args=(position,))
        if WEBHOOK_CONFIGURED:
            st.checkbox(
                "Also send this history CSV to Discord when downloading",
                key="history_discord_consent",
                help="Sends this visit's history as one formatted Discord message per result, "
                     "including its details and generated copy.",
            )
        else:
            st.caption("Discord CSV sending is unavailable until DISCORD_WEBHOOK_URL is configured.")
        st.download_button(
            "⬇️ Download history (CSV)", history_csv(history), "history.csv",
            "text/csv", key="dl_history", on_click=send_history_on_download,
        )
        upload_result = st.session_state.get("history_discord_result")
        if upload_result:
            if upload_result[0] == "success":
                st.success(upload_result[1])
            else:
                st.error(upload_result[1])

data = feedback_csv_bytes(FEEDBACK_FILE)
if data:
    st.divider()
    st.download_button("⬇️ Download all reviews (CSV)", data, "feedback.csv", "text/csv")
    st.caption("On the free hosted version, saved reviews can disappear when the app restarts, "
               "so download them regularly.")

with st.expander("How Content Writer AI works"):
    st.markdown(
        "1. **Share a brief.** Enter your product, audience and benefits, or paste a public "
        "product-page URL. If key fields are blank, the app fetches that page's visible text "
        "and uses it as source context.\n"
        "2. **Build one prompt.** The app combines your details, writing rules, relevant examples, "
        "format and length requirements, plus any natural-mode and localization choices.\n"
        "3. **Generate once.** Gemini receives that complete prompt in one request. A Full Campaign "
        "Pack returns a video script, social caption and ad copy together.\n"
        "4. **Use your results.** Copy each asset, send the campaign's video script to the video "
        "builder, or revisit the results in this session's history."
    )

PRIVACY_FILE = BASE_DIR / "PRIVACY.md"
if PRIVACY_FILE.exists():
    with st.expander("Privacy"):
        if WEBHOOK_CONFIGURED:
            st.checkbox("Help improve the tool by sharing my brief and result with the developer",
                        value=False, key="share_consent")
        st.markdown(PRIVACY_FILE.read_text(encoding="utf-8"))