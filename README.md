# Content Writer AI

Turn your product details into checked scripts, ads, captions, product descriptions and
short vertical videos. Every output runs through automatic quality checks and auto-fixes
before you see it, so you never paste broken character limits, unsupported claims or a
missing call to action.

## What it writes

- Video scripts for Reels, TikTok, Shorts and Facebook ads (15 / 30 / 60s, voiceover-only
  or full timestamped shot list)
- Social captions for Instagram, Facebook, TikTok, LinkedIn
- Facebook / Instagram and Google Search ad copy with character-limit checks
- Product descriptions for websites, Daraz, Amazon and social shops
- Short vertical MP4 videos from any approved script, with a free English, Roman Urdu or
  Urdu voiceover (pick the voice and speed, and preview it before you build) and uploaded
  or free stock footage

Languages: English, Roman Urdu, Urdu.

## The quality loop

1. Your brief is merged with editable rulebooks (`rules.md`, `rules/*.md`) and matching
   examples from `examples/`.
2. Gemini writes a draft.
3. `checks.py` verifies length, missing benefits, unsupported claims, cliche openings,
   formatting and platform limits.
4. `autofix.py` repairs failures and re-verifies.
5. You get a result card with a Copy button, a status badge and refine actions.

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
3. Advanced settings -> Secrets:

        GEMINI_API_KEY = "your-key"
        # APP_PASSWORD = "optional"
        # PEXELS_API_KEY = "optional, free stock footage"
        # DISCORD_WEBHOOK_URL = "optional, dev log (only fires if the user opts in)"

The `keep-awake` GitHub Action pings the app every 6 hours so visitors never see the
Streamlit sleep screen.

## Tests

    python -m pytest

No API key needed; the model is mocked.