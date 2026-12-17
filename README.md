# Content Writer AI

Turn your product details into ready-to-use video scripts, ads, campaign packs, carousel/thread
copy and short vertical videos. One Gemini request receives your brief, the app's writing rules and
relevant examples, along with explicit length, claim, benefit and formatting constraints.

## What it writes

- Video scripts for Reels, TikTok, Shorts and Facebook ads (15 / 30 / 60s, voiceover-only
  or full timestamped shot list)
- Facebook / Instagram and Google Search ad copy with character-limit checks
- Coordinated video script and ad copy campaign packs
- Five-slide Instagram carousels and connected X / Twitter threads
- Short vertical MP4 videos from any approved script, with a free English voiceover
  (pick the voice and speed, and preview it before you build), optional uploaded
  product pictures, free locally rendered scene-aware illustrations, or clean text cards

## How generation works

1. You provide the product, audience and key benefits, then choose a format and options.
2. The app builds one comprehensive prompt from your brief, the writing rules in
   `rules.md` and `rules/*.md`, relevant examples from `examples/`, and strict output
   constraints such as required benefits, supported facts, length and formatting.
3. Gemini returns structured JSON containing the requested versions. The app validates
   version counts, format structure and writing constraints locally. If checks fail, it
   makes one correction request with the specific issues; if problems remain, the copy is
   shown with warnings so you can review it.

## Run it locally

Requires Python 3.10+.

    git clone https://github.com/YOUR-USERNAME/content-writer-ai.git
    cd content-writer-ai
    pip install -r requirements.txt
    copy .env.example .env
    notepad .env            # paste your Gemini key
    streamlit run app.py

Free Gemini key: https://aistudio.google.com

## Deploy to Streamlit Community Cloud

1. Push to GitHub.
2. https://share.streamlit.io -> New app -> main file `app.py`.
3. Optional: create a free Supabase project with Auth email/password enabled and run
   [`supabase/schema.sql`](./supabase/schema.sql) in its SQL Editor. The tables use
   row-level security so each account can read and write only its own history and reviews.
   The database automatically retains each user's 50 most recent generated results.
4. Add Streamlit secrets in App settings -> Secrets:

        GEMINI_API_KEY = "your-key"
        # Optional automatic stock footage search:
        # PEXELS_API_KEY = "your-pexels-key"
        # PIXABAY_API_KEY = "your-pixabay-key"
        # APP_PASSWORD = "optional"
        # DISCORD_WEBHOOK_URL = "optional, dev log (only fires if the user opts in)"
        SUPABASE_URL = "https://your-project-id.supabase.co"
        SUPABASE_ANON_KEY = "your-anon-or-publishable-key"

Use only the Supabase anon/publishable key; never put a service-role or secret key in
the app. For local development, copy `.streamlit/secrets.toml.example` to
`.streamlit/secrets.toml` and fill in the values. The actual secrets file is Git-ignored.
Supabase credentials are read from Streamlit secrets, not `.env`.

Visitors first land on the separate **Login / Signup** page. After signing in or choosing
**Continue as guest**, the studio navigation keeps the workflow on six pages: **Step 1**
(format and core brief), **Step 2** (optional details and creation), **Script Output**,
**Video Maker**, and **Saved History**. Login and signup remain available from the app's
landing page and the workspace **Sign In** action, but do not appear in the top navigation.
Core brief values and generated results stay in Streamlit session state as users move between
pages.

When Supabase is configured, signed-in users' history, brief metadata, generated output, and
reviews are stored in their account and restored when they log in again. Guests can still use
the generator, previews, video builder, and exports; guest history is temporary to the current
app session and is not saved to an account. Supabase account storage uses its free tier; its
limits and availability are set by Supabase and may change.

The **Script Output** and **Video Maker** pages keep their preview frames and controls visible
before the first generation, with clear empty states. **Saved History** provides history and
review exports and lets users load a previous brief back into Step 1. MP4 downloads contain
the original rendered video (1080 × 1920); the responsive in-page preview does not resize the
downloaded file.

Video Maker uses each timestamped shot as its own scene: its visual direction and time range
control the visuals and duration, while the script's on-screen text and optional voiceover
captions appear in the video. Captions default on when spoken lines are present and can be
disabled. The closing scene uses a designed end card with the product name, the script's CTA,
the first supplied product benefit, and an optional uploaded product photo. Editor-only scene
numbers, timestamps and progress indicators are not burned into the finished MP4. Pillow
composites callouts and captions; bundled imageio-ffmpeg encodes the result locally. Optionally
configure a free Pexels or Pixabay API key
(`PEXELS_API_KEY` / `PIXABAY_API_KEY`) in `.env` or Streamlit secrets to automatically find
portrait stock footage for each non-CTA visual. The same stock clip is not reused within one
video. Matches must share multiple meaningful scene terms; weak or duplicate matches fall back
to a local illustration or card instead.
Matches are cached for 24 hours and creator/provider credits with source links are shown beside
the rendered video. If keys are absent, a matching clip cannot be found, or a provider is
unavailable, the local illustration/card renderer is used instead. Uploaded product photos
retain their proportions in a framed card; on the closing scene, the photo appears on the designed
end card. Local illustrations are graphic art, not photorealistic images or exact product
screenshots. The fallback includes purpose-drawn headphone and bottle scenes, plus setting
details such as desks, cafés, libraries, cars, and bags. API
quotas and provider licenses apply; review the displayed source credits before publishing.

The Video Maker's **Edit storyboard** panel lets you adjust shot length, visual direction,
voiceover, on-screen text, captions and visual source for each scene. You can also reorder,
duplicate, add, delete or reset scenes before rebuilding. Selected durations are minimums:
if narration needs longer, it is kept intact and the rendered duration is shown with a note.

The `keep-awake` GitHub Action pings the app every 6 hours so visitors never see the
Streamlit sleep screen.

## Tests

    python -m pytest

No API key needed; the model is mocked.