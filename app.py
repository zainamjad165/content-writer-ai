"""Content Writer AI - turn product details into checked scripts, ads, captions,
product copy and short videos, built on a generate -> check -> auto-fix loop."""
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

from feedback import (feedback_csv_bytes, followup_messages, generation_messages,
                      note_messages, notify_developer, post_discord_async, save_feedback)
from autofix import auto_fix_many
from checks import is_shot_list, rank_versions, run_checks, spoken_text
from exports import history_csv, parse_shot_list, to_docx, to_markdown, to_text
from video_pipeline import MAX_IMAGES, VideoRequest, build_plan, make_video, urdu_converter
from video_plan import SOURCE_CHOICES
from video_assets import AssetError, synthesize, voice_options
from video_render import RenderError
from llm import DEFAULT_FALLBACK_MODELS, DEFAULT_MODEL, LLMError, generate
from profiles import (MAX_TONES, apply_brief, apply_profile, clean_name, dump_profiles,
                      parse_profiles, profile_from_state)
from prompt import (COPY_TYPES, LANGUAGES, REFINE_ACTIONS, REFINE_RELAX, TONES, Brief,
                    build_prompt, build_refine_prompt, get_copy_type, length_hint,
                    parse_versions, refine_instruction, word_count)

try:
    from local_store import load_saved, persist_saved
except Exception:                       # persistence is optional; never block the app
    def load_saved() -> dict:
        return {}

    def persist_saved(data: dict) -> None:
        return None

BASE_DIR = Path(__file__).parent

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
    "refine": "e.g. mention free delivery in the last line",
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
st.set_page_config(page_title="Content Writer AI", page_icon="\U0001F4DD", layout="centered")

st.markdown(
    """
    <style>
      .stButton>button[kind="primary"], .stFormSubmitButton>button {
        background-color: #14B8A6; border-color: #14B8A6;
      }
      .cw-badge-ok   { background:#ECFDF5; color:#047857; padding:4px 10px;
                       border-radius:999px; font-size:0.8rem; font-weight:600; }
      .cw-badge-warn { background:#FFFBEB; color:#B45309; padding:4px 10px;
                       border-radius:999px; font-size:0.8rem; font-weight:600; }
    </style>
    """,
    unsafe_allow_html=True,
)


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


# One-time hydrate of saved brands and recent projects from the browser.
if "profiles" not in st.session_state:
    saved = load_saved() or {}
    st.session_state["profiles"] = saved.get("profiles", {}) if isinstance(saved, dict) else {}
    st.session_state.setdefault("recent", saved.get("recent", []) if isinstance(saved, dict) else [])


def save_everything() -> None:
    persist_saved({"profiles": st.session_state.get("profiles", {}),
                   "recent": st.session_state.get("recent", [])[-20:]})


st.title("Content Writer AI")
st.caption("Describe your product. Get checked scripts, ads, captions, product copy or short "
           "videos, with platform limits and unsupported claims caught before you paste.")

CREATIVITY = 0.8


def _versions_setting() -> int:
    try:
        return max(1, min(3, int(get_setting("VERSIONS_PER_REQUEST", "1"))))
    except ValueError:
        return 1


VERSIONS = _versions_setting()
PEXELS_KEY = get_setting("PEXELS_API_KEY")
VIDEO_LIMIT = 5
MODEL = get_setting("GEMINI_MODEL", DEFAULT_MODEL)
FALLBACKS = [m.strip() for m in get_setting(
    "GEMINI_FALLBACK_MODELS", ",".join(DEFAULT_FALLBACK_MODELS)).split(",") if m.strip()]

with st.sidebar:
    usage_box = st.empty()
    st.caption("Free AI limits are small. If you hit a limit, wait a moment and retry. "
               "Don't enter confidential client details.")
    if WEBHOOK_CONFIGURED:
        st.checkbox("Help improve the tool by sharing my brief and result with the developer",
                    value=False, key="share_consent")
    st.divider()
    st.subheader("Saved brands")
    profiles = st.session_state.setdefault("profiles", {})
    st.caption("A brand remembers audience, language, tones, offer, call to action and words to "
               "avoid. Saved in this browser; download to keep a copy.")
    st.selectbox("Choose a brand", [""] + sorted(profiles), key="profile_pick",
                 format_func=lambda name: name or "Choose a brand")
    pc1, pc2 = st.columns(2)
    pc1.button("Apply", key="apply_profile", on_click=lambda: use_profile())
    pc2.button("Delete", key="delete_profile", on_click=lambda: delete_profile())
    if profiles:
        st.download_button("⬇️ Backup brands (JSON)", dump_profiles(profiles), "brands.json",
                           "application/json", key="dl_profiles")
    upload = st.file_uploader("Restore brands from a file", type="json", key="profile_upload")
    if upload is not None and st.session_state.get("profile_upload_seen") != (upload.name, upload.size):
        loaded, problems = parse_profiles(upload.getvalue())
        st.session_state["profile_upload_seen"] = (upload.name, upload.size)
        profiles.update(loaded)
        save_everything()
        msg = f"Loaded {len(loaded)} brand(s)." + ("" if not problems else " " + " ".join(problems))
        st.session_state["profile_msg"] = ("success" if loaded else "warning", msg)
        st.rerun()


def ai(system: str, user: str, temperature: float) -> str:
    st.session_state["ai_requests"] = st.session_state.get("ai_requests", 0) + 1
    return generate(system, user, get_setting("GEMINI_API_KEY"), model=MODEL,
                    temperature=temperature, fallback_models=FALLBACKS)


def fix_fn(system: str, user: str) -> str:
    return ai(system, user, min(CREATIVITY, 0.6))


def log_generation(brief: Brief, entries: list) -> None:
    if not WEBHOOK():
        return
    settings = (f"Settings: {VERSIONS} version(s) per request, creativity {CREATIVITY}, "
                f"tone {brief.tone}, model {MODEL}")
    post_discord_async(WEBHOOK(), generation_messages(
        sid, brief, entries, settings, st.session_state.get("ai_requests", 0)))


def log_followup(brief: Brief, item: dict) -> None:
    if not WEBHOOK():
        return
    entry = dict(item, problems=run_checks(item["text"], brief, item.get("relax", "")))
    post_discord_async(WEBHOOK(), followup_messages(
        sid, brief, entry, st.session_state.get("ai_requests", 0)))


def log_note(text: str) -> None:
    if WEBHOOK():
        post_discord_async(WEBHOOK(), note_messages(sid, text))


def remember(item: dict) -> None:
    history = st.session_state.setdefault("history", [])
    history.append({"time": datetime.now().isoformat(timespec="seconds"), "brief": item["brief"],
                    "text": item["text"], "note": item.get("note", "")})
    del history[:-50]
    recent = st.session_state.setdefault("recent", [])
    recent.append({"time": history[-1]["time"], "product": item["brief"].product[:60],
                   "copy_type": item["brief"].copy_type, "text": item["text"][:4000]})
    del recent[:-20]
    save_everything()


def save_profile() -> None:
    name = clean_name(st.session_state.get("profile_name", ""))
    profiles = st.session_state.setdefault("profiles", {})
    if not name:
        st.session_state["profile_msg"] = ("warning", "Type a name for the brand first.")
    elif name not in profiles and len(profiles) >= 50:
        st.session_state["profile_msg"] = ("warning", "That is the most brands you can keep (50).")
    else:
        profiles[name] = profile_from_state(st.session_state)
        save_everything()
        st.session_state["profile_msg"] = ("success", f"Saved the brand '{name}'.")


def use_profile() -> None:
    name = st.session_state.get("profile_pick", "")
    profile = st.session_state.get("profiles", {}).get(name)
    if profile:
        apply_profile(st.session_state, profile)
        st.session_state["profile_msg"] = ("success", f"Applied '{name}'.")
    else:
        st.session_state["profile_msg"] = ("warning", "Choose a brand first.")


def delete_profile() -> None:
    name = st.session_state.get("profile_pick", "")
    if st.session_state.get("profiles", {}).pop(name, None) is not None:
        save_everything()
        st.session_state["profile_msg"] = ("success", f"Deleted '{name}'.")
    st.session_state["profile_pick"] = ""


def reuse_brief(position: int) -> None:
    history = st.session_state.get("history", [])
    if 0 <= position < len(history):
        apply_brief(st.session_state, history[position]["brief"])


def load_example(label: str) -> None:
    values = EXAMPLES.get(label, {})
    st.session_state["copy_type_label"] = label
    for key, value in values.items():
        st.session_state[key] = value


def switch_type(new_label: str) -> None:
    result = st.session_state.get("result")
    if not result:
        return
    nb = replace(result["brief"], copy_type=type_by_label[new_label], format="", platform="")
    apply_brief(st.session_state, nb)
    st.session_state.pop("result", None)


_profile_message = st.session_state.pop("profile_msg", None)
if _profile_message:
    st.toast(_profile_message[1])

# ---------- Step 1: what do you want to create ----------
type_by_label = {ct.label: key for key, ct in COPY_TYPES.items()}
labels = list(type_by_label)
captions = {
    "Video script": "Voiceover or full shot-by-shot plan",
    "Social media caption": "Instagram, Facebook, TikTok or LinkedIn",
    "Ad copy": "Facebook, Instagram or Google Search",
    "Product description": "Website, Daraz, Amazon or shop",
}
chosen = st.radio("What do you want to create?", labels, key="copy_type_label",
                  captions=[captions.get(label, "") for label in labels])
ct = get_copy_type(type_by_label[chosen])

st.session_state.setdefault("tones", [TONES[0]])
st.session_state.setdefault(f"{ct.key}_length", ct.default_length)
for _key, _toggle in ct.toggles.items():
    st.session_state.setdefault(f"{ct.key}_{_key}", _toggle.default)

# ---------- Start faster ----------
with st.expander("Start faster: load an example or a saved brand"):
    sc1, sc2 = st.columns(2)
    sc1.button(f"Load a {ct.noun} example", key="load_example",
               on_click=load_example, args=(chosen,), use_container_width=True)
    picked_brand = sc2.selectbox("Use a saved brand", [""] + sorted(st.session_state.get("profiles", {})),
                                 key="quick_brand", format_func=lambda n: n or "Choose a brand")
    if picked_brand:
        sc2.button("Apply this brand", key="apply_quick_brand",
                   on_click=lambda: apply_profile(
                       st.session_state, st.session_state["profiles"][picked_brand]),
                   use_container_width=True)

# ---------- The form ----------
with st.form("brief"):
    st.markdown("**The essentials**")
    product = st.text_input("What are you promoting?*", key="product", placeholder=PH["product"])
    audience = st.text_input("Who is it for?*", key="audience", placeholder=PH["audience"])
    qualities = st.text_area("Main benefits* (one per line, 2-4 works best; all are used)",
                             key="qualities", placeholder=PH["qualities"])

    with st.expander("Add more details (optional, improves the result)"):
        offer = st.text_input("Offer or discount", key="offer", placeholder=PH["offer"])
        pain_points = st.text_area("Problems it solves (one per line)", key="pain_points",
                                   placeholder=PH["pain_points"])
        cta = (st.text_input("Exact call to action", key="cta", placeholder=PH["cta"])
               if ct.supports_cta else "")
        c1, c2 = st.columns(2)
        language = c1.selectbox("Language", list(LANGUAGES), key="language")
        lengths = list(ct.lengths)
        length = c2.selectbox(ct.length_label, lengths, key=f"{ct.key}_length",
                              format_func=lambda k: length_hint(ct, k))
        c3, c4 = st.columns(2)
        tones = c3.multiselect("Tone (one or more)", TONES, max_selections=MAX_TONES, key="tones",
                               help=f"Pick up to {MAX_TONES}. Each tone is its own version.")
        platform = c4.selectbox("Platform", ct.platforms, key=f"{ct.key}_platform")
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

    submitted = st.form_submit_button(f"Create my {ct.noun}", type="primary",
                                      use_container_width=True, key="submit")
    with st.expander("Save these details as a brand"):
        st.text_input("Brand name", key="profile_name", placeholder="e.g. Kurta shop")
        st.form_submit_button("Save brand", on_click=save_profile, key="save_profile")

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
    brief = Brief(
        product=product, audience=audience, qualities=qualities.splitlines(), offer=offer,
        language=language, length=length, tone=tones[0], platform=platform, avoid=avoid,
        extra=extra, versions=VERSIONS, copy_type=ct.key, toggles=toggle_values,
        keywords=keywords, format=fmt_choice, pain_points=pain_points.splitlines(),
        shots=shots, cta=cta)
    missing = brief.missing()
    if missing:
        names = {"product": "what you are promoting", "audience": "who it is for",
                 "qualities": "the main benefits"}
        st.warning("Please fill in: " + ", ".join(names.get(m, m) for m in missing))
    else:
        items, failure = [], ""
        with st.status(f"Creating your {ct.noun}...", expanded=True) as status:
            for tone in tones:
                tag = f" ({tone})" if len(tones) > 1 else ""
                st.write("✍️ Writing your draft" + tag)
                tone_brief = replace(brief, tone=tone)
                angle = st.session_state.get("gen_count", 0)
                system, user = build_prompt(tone_brief, angle_offset=angle)
                try:
                    text = ai(system, user, CREATIVITY)
                except LLMError as e:
                    failure = f"{tone}: {e}" if len(tones) > 1 else str(e)
                    break
                st.session_state["gen_count"] = angle + 1
                st.write("🔎 Checking claims, length and platform limits")
                drafts = [f.text for f in auto_fix_many(
                    tone_brief, parse_versions(text)[:VERSIONS], fix_fn, 0)]
                if not drafts:
                    failure = "The AI returned nothing. Try again."
                    break
                st.write("✅ Picking the version that passes the most checks")
                order = rank_versions(drafts, tone_brief)
                best, hidden = order[0], order[1:]
                parts = ([tone] if len(tones) > 1 else []) + (
                    [f"Best of {len(drafts)}"] if len(drafts) > 1 else [])
                items.append({"text": drafts[best], "note": " · ".join(parts), "relax": "",
                              "brief": tone_brief, "alternates": [drafts[i] for i in hidden]})
                remember(items[-1])
                entries = []
                for rank, i in enumerate(order):
                    shown = ("Shown to the user" if rank == 0 else f"Hidden option {rank}")
                    entries.append({"text": drafts[i], "note": shown,
                                    "problems": run_checks(drafts[i], tone_brief)})
                log_generation(tone_brief, entries)
            status.update(label="Done" if items else "Could not finish",
                          state="complete" if items else "error")
        if items:
            st.session_state.pop("video_result", None)
            st.session_state["result"] = {"brief": brief, "versions": items}
            if failure:
                st.warning(f"Couldn't write every tone. {failure}")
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
        copy = item["text"]
        note = f"  ·  {item['note']}" if item["note"] else ""
        spoken = spoken_text(copy, vbrief)
        unit = "spoken words" if is_shot_list(vbrief) else "words"
        relax = item.get("relax", "")
        problems = run_checks(copy, vbrief, relax)
        badge = ('<span class="cw-badge-ok">Ready to use</span>' if not problems
                 else '<span class="cw-badge-warn">Needs review</span>')
        st.markdown(f"**Version {n}**{note} &nbsp; {badge} &nbsp; "
                    f"<span style='color:#64748B'>{word_count(spoken)} {unit} · "
                    f"{len(copy)} characters</span>", unsafe_allow_html=True)
        st.code(copy, language=None, wrap_lines=True)

        if problems:
            for problem in problems:
                st.warning(problem)
            if st.button("🔧 Fix these automatically", key=f"fix_{idx}"):
                with st.spinner("Fixing..."):
                    fix = auto_fix_many(vbrief, [copy], fix_fn, 2, relax=relax)[0]
                if fix.error:
                    st.error(fix.error)
                elif fix.text == copy:
                    st.info("Couldn't improve this one. Try Refine -> Custom change.")
                else:
                    tail = "" if fix.fixed else " (some issues remain)"
                    result["versions"].append({"text": fix.text, "note": f"Fixed from version {n}{tail}",
                                               "relax": relax, "brief": vbrief, "alternates": []})
                    log_followup(vbrief, result["versions"][-1])
                    remember(result["versions"][-1])
                    st.rerun()
        else:
            st.caption("Passed all automatic checks.")

        others = item.get("alternates", [])
        if others and st.button(f"Show another option ({len(others)} left)", key=f"alt_{idx}"):
            result["versions"].append({"text": others.pop(0), "note": f"Another option from version {n}",
                                       "relax": "", "brief": vbrief, "alternates": []})
            log_note(f"Another option (from version {n}, {vbrief.tone})")
            remember(result["versions"][-1])
            st.rerun()

        with st.expander(f"Refine version {n}"):
            action = st.selectbox("What should change?", list(REFINE_ACTIONS), key=f"ra_{idx}")
            new_tone = custom = ""
            if action == "Change the tone":
                new_tone = st.selectbox("New tone", TONES, key=f"rt_{idx}")
            if action == "Custom change":
                custom = st.text_input("Describe the change", key=f"rc_{idx}", placeholder=PH["refine"])
            if st.button("Refine", key=f"refine_{idx}"):
                instruction = refine_instruction(action, new_tone, custom)
                if not instruction:
                    st.warning("Describe the change first.")
                else:
                    system, user = build_refine_prompt(vbrief, copy, instruction)
                    try:
                        with st.spinner("Refining..."):
                            text = ai(system, user, CREATIVITY)
                        revised = parse_versions(text)
                        if revised:
                            label = new_tone and f"{action}: {new_tone}" or action
                            new_text = auto_fix_many(vbrief, [revised[0]], fix_fn, 0)[0].text
                            result["versions"].append(
                                {"text": new_text, "note": f"Refined from version {n} ({label})",
                                 "relax": REFINE_RELAX.get(action, ""), "brief": vbrief, "alternates": []})
                            log_followup(vbrief, result["versions"][-1])
                            remember(result["versions"][-1])
                            st.rerun()
                        else:
                            st.error("The AI returned nothing. Try again.")
                    except LLMError as e:
                        st.error(str(e))

        with st.expander(f"Review version {n}"):
            with st.form(f"fb_{idx}"):
                rating = st.slider("How good is it?", 1, 5, 3)
                weak = st.text_area("What's weak or wrong?")
                rewrite = st.text_area("How would you write it? (optional, very valuable)")
                if st.form_submit_button("Save review"):
                    row = {"time": datetime.now().isoformat(timespec="seconds"),
                           "copy_type": result_type.label, "format": vbrief.format,
                           "platform": vbrief.platform, "product": vbrief.product,
                           "audience": vbrief.audience,
                           "qualities": " | ".join(vbrief.qualities_clean), "offer": vbrief.offer,
                           "pain_points": " | ".join(vbrief.pain_points_clean), "cta": vbrief.cta,
                           "shots": vbrief.shots, "extra": vbrief.extra, "avoid": vbrief.avoid,
                           "keywords": vbrief.keywords, "language": vbrief.language,
                           "length": vbrief.length, "tone": vbrief.tone,
                           "version_note": item["note"], "script": copy, "rating": rating,
                           "whats_weak": weak, "expert_rewrite": rewrite}
                    save_feedback(row, FEEDBACK_FILE)
                    sent = notify_developer(row, WEBHOOK())
                    st.success("Saved and sent. Thank you!" if sent else "Saved. Thank you!")

    # Reuse the same brief for another format.
    st.divider()
    st.caption("Reuse these details for another format")
    other_types = [lab for lab in labels if lab != result_type.label]
    for col, lab in zip(st.columns(len(other_types)), other_types):
        col.button(f"Make a {get_copy_type(type_by_label[lab]).noun}", key=f"switch_{lab}",
                   on_click=switch_type, args=(lab,), use_container_width=True)

    # Save brand after a result.
    with st.expander("Save this as a brand for next time"):
        st.text_input("Brand name", key="profile_name_after", placeholder="e.g. Kurta shop")
        st.button("Save brand", key="save_after", on_click=lambda: (
            st.session_state.__setitem__("profile_name", st.session_state.get("profile_name_after", "")),
            save_profile()))

    st.divider()
    st.caption("Download these results")
    d1, d2, d3 = st.columns(3)
    docx_file = to_docx(items, brief)
    if docx_file:
        d1.download_button("⬇️ Word", docx_file, "content-writer-ai.docx",
                           "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                           key="dl_docx")
    d2.download_button("⬇️ Text", to_text(items, brief), "content-writer-ai.txt", "text/plain", key="dl_txt")
    d3.download_button("⬇️ Markdown", to_markdown(items, brief), "content-writer-ai.md",
                       "text/markdown", key="dl_md")

    # ---------- Video ----------
    st.divider()
    st.subheader("🎬 Make a video from this script")
    st.caption("Free tools only: your product pictures (optional), free stock footage, a free voice "
               "and on-screen text, put together as a vertical video for Reels, Shorts and TikTok.")
    vlabels = [f"Version {i + 1}" + (f" ({it['note']})" if it.get("note") else "")
               for i, it in enumerate(items)]
    picked = st.selectbox("Which version?", list(range(len(items))), format_func=lambda i: vlabels[i],
                          key="video_version")
    vchosen = items[picked]
    video_brief = vchosen.get("brief", brief)
    uploads = st.file_uploader(f"Your product pictures (optional, up to {MAX_IMAGES}; JPG, PNG, WebP)",
                               type=["jpg", "jpeg", "png", "webp"], accept_multiple_files=True,
                               key="video_images")
    pictures = [u.getvalue() for u in (uploads or [])[:MAX_IMAGES]]
    if uploads and len(uploads) > MAX_IMAGES:
        st.caption(f"Only the first {MAX_IMAGES} pictures are used.")
    want_voice = st.checkbox("Add a voiceover (free Microsoft voice)", value=True, key="video_voice")
    voice_choices = voice_options(video_brief.language)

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

    sample_text = (spoken_text(vchosen["text"], video_brief) or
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
        except AssetError as err:
            st.warning(str(err))
        finally:
            shutil.rmtree(preview_dir, ignore_errors=True)
    has_on_screen_text = bool(parse_shot_list(vchosen["text"]))
    want_captions = st.checkbox("Show captions of the voiceover", value=not has_on_screen_text,
                                key=f"video_captions_{picked}")
    similar = st.checkbox("If I upload no picture, use a stock photo of a similar product",
                          value=False, key="video_similar", disabled=not PEXELS_KEY)
    if similar and PEXELS_KEY:
        st.warning("A stock photo shows a different product, not yours. Only use it where nobody "
                   "could mistake it for your product.")
    if not PEXELS_KEY:
        st.caption("Stock footage is off. The video uses your pictures or colour cards. "
                   "To turn it on, add a free Pexels key as the secret PEXELS_API_KEY.")
    video_request = VideoRequest(text=vchosen["text"], brief=video_brief, images=pictures,
                                 voice=want_voice, voice_gender=voice_gender,
                                 voice_name=voice_name, voice_rate=voice_rate,
                                 captions=want_captions,
                                 stock_key=PEXELS_KEY, allow_similar_photo=bool(similar and PEXELS_KEY))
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
                converter = (urdu_converter(lambda s, u: ai(s, u, 0.2))
                             if video_brief.language == "Roman Urdu" and want_voice else None)
                try:
                    made = make_video(video_request, transliterate=converter,
                                      progress=lambda f, m: bar.progress(min(f, 1.0), text=m))
                    video_bytes = made.path.read_bytes()
                    shutil.rmtree(made.path.parent, ignore_errors=True)
                    st.session_state["video_result"] = {"bytes": video_bytes, "seconds": made.seconds,
                                                         "credits": made.credits, "notes": made.notes}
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
        st.video(ready["bytes"], format="video/mp4")
        st.download_button("⬇️ Download the video (.mp4)", ready["bytes"],
                           "content-writer-ai-video.mp4", "video/mp4", key="dl_video")
        st.caption(f"{ready['seconds']:.0f} seconds, vertical 720 x 1280.")
        for note in ready["notes"]:
            st.warning(note)
        if ready["credits"]:
            st.caption("Credits (add them to your post when you can): " + "; ".join(ready["credits"]))
        st.caption("Check the voice and footage before you post. You are responsible for having the "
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
        st.download_button("⬇️ Download history (CSV)", history_csv(history), "history.csv",
                           "text/csv", key="dl_history")

data = feedback_csv_bytes(FEEDBACK_FILE)
if data:
    st.divider()
    st.download_button("⬇️ Download all reviews (CSV)", data, "feedback.csv", "text/csv")
    st.caption("On the free hosted version, saved reviews can disappear when the app restarts, "
               "so download them regularly.")

PRIVACY_FILE = BASE_DIR / "PRIVACY.md"
if PRIVACY_FILE.exists():
    with st.expander("Privacy"):
        st.markdown(PRIVACY_FILE.read_text(encoding="utf-8"))

usage_box.caption(f"AI requests this session: {st.session_state.get('ai_requests', 0)}")