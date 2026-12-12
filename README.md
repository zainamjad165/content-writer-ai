# Content Writer AI

Turn your product details into ready-to-use scripts, ads, captions, product descriptions and
short vertical videos. One Gemini request receives your brief, the app's writing rules and
relevant examples, along with explicit length, claim, benefit and formatting constraints.

## What it writes

- Video scripts for Reels, TikTok, Shorts and Facebook ads (15 / 30 / 60s, voiceover-only
  or full timestamped shot list)
- Social captions for Instagram, Facebook, TikTok, LinkedIn
- Facebook / Instagram and Google Search ad copy with character-limit checks
- Product descriptions for websites, Daraz, Amazon and social shops
- Short vertical MP4 videos from any approved script, with a free English voiceover
  (pick the voice and speed, and preview it before you build), optional uploaded
  product pictures, or clean text cards

## How generation works

1. You provide the product, audience and key benefits, then choose a format and options.
2. The app builds one comprehensive prompt from your brief, the writing rules in
   `rules.md` and `rules/*.md`, relevant examples from `examples/`, and strict output
   constraints such as required benefits, supported facts, length and formatting.
3. Gemini returns the requested copy in one API request. The app displays the returned
   versions ready to copy or send to the video builder; it does not run a separate
   validation, correction or refinement request.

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
        # DISCORD_WEBHOOK_URL = "optional, dev log (only fires if the user opts in)"

The `keep-awake` GitHub Action pings the app every 6 hours so visitors never see the
Streamlit sleep screen.

## Tests

    python -m pytest

No API key needed; the model is mocked.