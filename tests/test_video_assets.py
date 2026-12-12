import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import video_assets as va
from media import make_tone
from video_assets import AssetError, media_duration, synthesize, voice_for


def test_english_voices_are_selected_and_unknown_options_fall_back_to_english():
    assert voice_for("English", "Female") == "en-US-AriaNeural" and voice_for("English", "Male") == "en-US-GuyNeural"
    assert voice_for("Unsupported", "Female") == "en-US-AriaNeural"
    assert voice_for("English", "Unknown") == "en-US-AriaNeural"


def test_a_voiceover_is_written_to_a_file(tmp_path):
    def speak(text, voice, path):
        path.write_bytes(b"audio" * 100)
        speak.heard = (text, voice)
    out = synthesize("Hello there", "en-US-AriaNeural", tmp_path / "v.mp3", tts_func=speak)
    assert out.exists() and speak.heard == ("Hello there", "en-US-AriaNeural")


def test_voice_problems_become_plain_messages(tmp_path):
    def run(func, text="Hi"):
        return synthesize(text, "v", tmp_path / "x.mp3", tts_func=func)

    with pytest.raises(AssetError, match="nothing to say"):
        run(lambda *a: None, text="   ")
    with pytest.raises(AssetError, match="not installed"):
        run(lambda *a: (_ for _ in ()).throw(ImportError()))
    with pytest.raises(AssetError, match="could not be reached or has changed"):
        run(lambda *a: (_ for _ in ()).throw(RuntimeError("403")))
    with pytest.raises(AssetError, match="returned no sound"):
        run(lambda text, voice, path: path.write_bytes(b"x"))
    with pytest.raises(AssetError, match="custom message"):
        run(lambda *a: (_ for _ in ()).throw(AssetError("custom message")))


def test_the_real_voice_code_runs_in_its_own_thread_and_writes_the_file(tmp_path, monkeypatch):
    seen = {}

    async def fake_service(text, voice, path, rate):          # stands in for Microsoft's service only
        seen["call"] = (text, voice, rate)
        Path(path).write_bytes(b"audio" * 100)

    monkeypatch.setattr(va, "_edge_save", fake_service)
    out = synthesize("Hello", "en-US-AriaNeural", tmp_path / "real.mp3", rate="+10%")
    assert out.exists() and seen["call"] == ("Hello", "en-US-AriaNeural", "+10%")


def test_a_voice_service_that_cannot_be_reached_gives_a_plain_message(tmp_path, monkeypatch):
    async def offline(text, voice, path, rate):
        raise OSError("no internet")

    monkeypatch.setattr(va, "_edge_save", offline)
    with pytest.raises(AssetError, match="could not be reached or has changed"):
        synthesize("Hello", "en-US-AriaNeural", tmp_path / "real.mp3")


def test_the_real_voice_service_is_never_contacted_by_the_tests(tmp_path):
    # Even if the voice library itself is used, the test guards stop it before anything leaves the computer.
    with pytest.raises(AssetError, match="could not be reached or has changed"):
        synthesize("Hello", "en-US-AriaNeural", tmp_path / "blocked.mp3")


def test_the_length_of_a_sound_is_read_from_the_file(tmp_path):
    from media import ffmpeg
    tone = make_tone(tmp_path / "t.mp3", 2.4)
    assert media_duration(tone, ffmpeg()) == pytest.approx(2.4, abs=0.15)
    junk = tmp_path / "junk.mp3"
    junk.write_text("not audio")
    with pytest.raises(AssetError, match="Could not read the length"):
        media_duration(junk, ffmpeg())
