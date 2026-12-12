"""Outside service used for voiceover: Microsoft's Edge voices.

Everything here can fail (no internet, a limit reached, a service that changed), so every function
raises AssetError with a plain message and the video builder falls back to something simpler."""
from __future__ import annotations

import asyncio
import concurrent.futures
import re
import subprocess
from pathlib import Path


VOICES = {
    "English": {"Female": "en-US-AriaNeural", "Male": "en-US-GuyNeural"},
}


# Natural voices offered in the app.
VOICE_OPTIONS = {
    "English": {
        "Natural female (Ava)": "en-US-AvaMultilingualNeural",
        "Natural male (Andrew)": "en-US-AndrewMultilingualNeural",
        "Warm female (Emma)": "en-US-EmmaMultilingualNeural",
        "Confident male (Brian)": "en-US-BrianMultilingualNeural",
        "Clear female (Aria)": "en-US-AriaNeural",
        "Clear male (Guy)": "en-US-GuyNeural",
        "British female (Sonia)": "en-GB-SoniaNeural",
        "British male (Ryan)": "en-GB-RyanNeural",
    },
}


def voice_options(language: str) -> dict:
    """Return friendly voice labels and Edge voice IDs for the selected language."""
    # Language is always English
    return VOICE_OPTIONS["English"]


class AssetError(Exception):
    """A friendly message about why an outside service could not be used."""


# ---------------------------------------------------------------- voiceover
def voice_for(language: str, gender: str = "Female") -> str:
    voices = VOICES.get(language) or VOICES["English"]
    return voices.get(gender) or voices["Female"]


async def _edge_save(text: str, voice: str, path: str, rate: str) -> None:
    import edge_tts
    await edge_tts.Communicate(text, voice, rate=rate).save(path)


def synthesize(text: str, voice: str, path: Path, rate: str = "+0%", tts_func=None, timeout: int = 60) -> Path:
    """Speak `text` into an audio file with a free Microsoft voice. tts_func replaces it in tests."""
    if not text.strip():
        raise AssetError("There is nothing to say in this part.")
    try:
        if tts_func:
            tts_func(text, voice, path)
        else:
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                pool.submit(asyncio.run, _edge_save(text, voice, str(path), rate)).result(timeout=timeout)
    except ImportError:
        raise AssetError("The voice library (edge-tts) is not installed.")
    except concurrent.futures.TimeoutError:
        raise AssetError("The voice service took too long to answer.")
    except AssetError:
        raise
    except Exception:                                   # the service is unofficial, so expect surprises
        raise AssetError("The free voice service could not be reached or has changed.")
    if not path.exists() or path.stat().st_size < 200:
        raise AssetError("The voice service returned no sound.")
    return path


def media_duration(path: Path, ffmpeg_exe: str) -> float:
    """Length in seconds of an audio or video file (read from ffmpeg's own report)."""
    result = subprocess.run([ffmpeg_exe, "-hide_banner", "-i", str(path)], capture_output=True, text=True, timeout=30)
    match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", result.stderr)
    if not match:
        raise AssetError("Could not read the length of a sound file.")
    hours, minutes, seconds = match.groups()
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)
