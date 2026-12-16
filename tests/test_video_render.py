import re
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image, ImageStat

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import video_render as vr
from media import bundled_ffmpeg, ffmpeg, frame, info, make_clip, make_picture, make_tone
from video_render import (RenderError, card_png, illustration_png, prepare_image, render_video, text_overlay_png,
                          wrap_lines)


def test_long_text_wraps_within_the_width():
    lines = wrap_lines("This is a fairly long line of on screen text for a reel", 60, 400)
    assert len(lines) >= 2 and " ".join(lines) == "This is a fairly long line of on screen text for a reel"
    repeated_lines = wrap_lines("This line should wrap when repeated. " * 3, 60, 400)
    assert len(repeated_lines) >= 2 and all(len(line) <= 60 for line in repeated_lines)
    assert wrap_lines("", 60, 400) == []


def alpha_rows(png: Path):
    """Which vertical bands (top, middle, lower) contain drawn pixels."""
    alpha = Image.open(png).getchannel("A")
    h = alpha.height
    return [alpha.crop((0, int(h * a), alpha.width, int(h * b))).getbbox() is not None
            for a, b in ((0, 0.35), (0.35, 0.62), (0.62, 1))]


def test_the_text_picture_is_transparent_with_text_in_the_right_places(tmp_path):
    assert text_overlay_png("", "  ", tmp_path / "none.png") is None
    both = text_overlay_png("WET ROCK TEST", "This rock ends most trail runs.", tmp_path / "both.png")
    assert Image.open(both).size == (720, 1280) and Image.open(both).mode == "RGBA"
    assert alpha_rows(both) == [False, True, True]                  # big text in the middle, caption lower
    only_caption = text_overlay_png("", "A caption only", tmp_path / "cap.png")
    assert alpha_rows(only_caption) == [False, False, True]
    only_title = text_overlay_png("WET ROCK TEST", "", tmp_path / "title.png")
    assert alpha_rows(only_title) == [False, True, False]


def test_very_long_text_still_fits_inside_the_frame(tmp_path):
    png = text_overlay_png("word " * 80, "caption " * 80, tmp_path / "long.png")
    bbox = Image.open(png).getchannel("A").getbbox()
    assert bbox[0] >= 0 and bbox[2] <= 720 and bbox[3] <= 1280


def test_text_cards_are_vertical_coloured_and_vary(tmp_path):
    a, b = card_png("Trail running shoes", 0, tmp_path / "a.jpg"), card_png("", 1, tmp_path / "b.jpg")
    assert Image.open(a).size == (1080, 1920)
    assert ImageStat.Stat(Image.open(a)).mean != ImageStat.Stat(Image.open(b)).mean


def test_local_illustrations_use_scene_directions_to_create_varied_art(tmp_path):
    phone = illustration_png("Mintframe", "A product dashboard appears on a phone screen.", 0, tmp_path / "phone.jpg")
    chart = illustration_png("Mintframe", "A chart shows steady growth in sales.", 1, tmp_path / "chart.jpg")
    mixed = illustration_png(
        "Mintframe", "The screen shifts to a finance framework template for a budget chart.",
        1, tmp_path / "mixed.jpg",
    )
    timer = illustration_png("FocusFlow", "A built-in timer counts down.", 2, tmp_path / "timer.jpg")
    abstract = illustration_png("FocusFlow", "A calm study scene.", 2, tmp_path / "abstract.jpg")
    hands = illustration_png("TrailSip", "Hands unscrew and rinse a bottle.", 3, tmp_path / "hands.jpg")
    bottle = illustration_png("TrailSip", "A close-up of the bottle.", 3, tmp_path / "bottle.jpg")
    assert Image.open(phone).size == (1080, 1920)
    assert ImageStat.Stat(Image.open(phone)).stddev[0] > 30
    assert ImageStat.Stat(Image.open(phone)).mean != ImageStat.Stat(Image.open(chart)).mean
    assert mixed.read_bytes() == chart.read_bytes()
    assert timer.read_bytes() != abstract.read_bytes()
    assert hands.read_bytes() != bottle.read_bytes()


def test_scene_classifier_handles_timer_product_interaction_and_people():
    assert vr._illustration_style("The screen shows a budget chart.") == "chart"
    assert vr._illustration_style("A built-in timer counts down while a student reads.") == "timer"
    assert vr._illustration_style(
        "Hands unscrew the lid, then rinse the bottle under the tap."
    ) == "interaction"
    assert vr._illustration_style(
        "Someone slides the bottle into a backpack next to a notebook."
    ) == "person"
    assert vr._illustration_style("A close-up of the bottle.") == "product"


def test_a_customers_picture_is_cropped_to_fill_a_vertical_frame(tmp_path):
    source = make_picture(tmp_path / "wide.jpg")
    out = prepare_image(source, tmp_path / "ready.jpg")
    assert Image.open(out).size == (1080, 1920)
    assert prepare_image(source.read_bytes(), tmp_path / "from_bytes.jpg").exists()


def test_pictures_that_are_unsafe_or_unreadable_are_refused(tmp_path, monkeypatch):
    with pytest.raises(RenderError, match="not a picture"):
        prepare_image(b"definitely not an image", tmp_path / "x.jpg")
    with pytest.raises(RenderError, match="bigger than 10 MB"):
        prepare_image(b"0" * (10 * 1024 * 1024 + 1), tmp_path / "x.jpg")
    monkeypatch.setattr(vr, "MAX_IMAGE_PIXELS", 100)
    with pytest.raises(RenderError, match="too large in pixels"):
        prepare_image(make_picture(tmp_path / "big.png", (50, 50)), tmp_path / "x.jpg")


def exes():
    found = [("system", ffmpeg())]
    if bundled_ffmpeg():
        found.append(("bundled", bundled_ffmpeg()))
    return found


@pytest.mark.parametrize("label,exe", exes())
def test_a_real_vertical_video_with_sound_is_made(tmp_path, label, exe):
    picture, clip, voice = make_picture(tmp_path / "p.jpg"), make_clip(tmp_path / "c.mp4"), make_tone(tmp_path / "v.mp3", 2.4)
    items = [
        {"duration": 3.0, "bg": "image", "bg_path": picture, "text": "WET ROCK TEST", "caption": "This rock ends most runs.", "voice": voice},
        {"duration": 3.0, "bg": "video", "bg_path": clip, "text": "The sole grips wet rock.", "caption": "", "voice": None},
        {"duration": 2.0, "bg": "card", "bg_path": None, "text": "20% OFF", "caption": "Tap the link", "card_title": "Trail shoes", "voice": None},
        {"duration": 1.0, "bg": "illustration", "bg_path": None, "visual": "A chart shows product growth.",
         "text": "GROW", "caption": "", "card_title": "Trail shoes", "voice": None},
    ]
    seen = []
    result = render_video(items, tmp_path / "out.mp4", tmp_path / "work", ffmpeg_exe=exe,
                          progress=lambda fraction, message: seen.append(fraction))
    report = info(result.path)
    assert result.seconds == pytest.approx(9.0, abs=0.4)
    assert re.search(r"Video: h264.*, 720x1280", report) and "Audio: aac" in report
    assert result.path.stat().st_size > 20_000
    assert seen == sorted(seen) and seen[-1] == 1.0
    # pictures really appear: the picture part is not flat, the card part is not black
    assert ImageStat.Stat(Image.open(frame(result.path, 1.5, tmp_path / "f1.png")).convert("L")).stddev[0] > 8
    assert ImageStat.Stat(Image.open(frame(result.path, 7.0, tmp_path / "f3.png")).convert("L")).mean[0] > 25
    assert ImageStat.Stat(Image.open(frame(result.path, 8.5, tmp_path / "f4.png")).convert("L")).stddev[0] > 8


def test_a_voiceover_longer_than_its_part_is_cut_not_overflowing(tmp_path):
    clip, voice = make_clip(tmp_path / "c.mp4"), make_tone(tmp_path / "v.mp3", 5.0)
    result = render_video([{"duration": 2.0, "bg": "video", "bg_path": clip, "text": "", "caption": "", "voice": voice}],
                          tmp_path / "o.mp4", tmp_path / "w")
    assert result.seconds == pytest.approx(2.0, abs=0.4)


def test_bad_input_gives_a_plain_error_not_a_crash(tmp_path):
    with pytest.raises(RenderError, match="nothing to put"):
        render_video([], tmp_path / "o.mp4", tmp_path / "w")
    (tmp_path / "broken.jpg").write_bytes(b"junk")
    with pytest.raises(RenderError, match="not a picture"):
        render_video([{"duration": 2, "bg": "image", "bg_path": tmp_path / "broken.jpg"}], tmp_path / "o.mp4", tmp_path / "w")
    with pytest.raises(RenderError, match="could not be started"):
        render_video([{"duration": 2, "bg": "card", "bg_path": None}], tmp_path / "o.mp4", tmp_path / "w2",
                     ffmpeg_exe=str(tmp_path / "no-such-ffmpeg"))


def test_a_slow_or_failing_video_tool_is_reported(tmp_path, monkeypatch):
    def too_slow(*args, **kwargs):
        raise subprocess.TimeoutExpired(args[0], 1)
    monkeypatch.setattr(vr.subprocess, "run", too_slow)
    with pytest.raises(RenderError, match="took too long"):
        render_video([{"duration": 2, "bg": "card", "bg_path": None}], tmp_path / "o.mp4", tmp_path / "w")

    class Failed:
        returncode, stderr = 1, "Invalid argument " * 50

    monkeypatch.setattr(vr.subprocess, "run", lambda *a, **k: Failed())
    with pytest.raises(RenderError, match="The video tool failed"):
        render_video([{"duration": 2, "bg": "card", "bg_path": None}], tmp_path / "o2.mp4", tmp_path / "w2")
