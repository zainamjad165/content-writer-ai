import re
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image, ImageChops, ImageDraw, ImageStat

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import video_render as vr
from media import bundled_ffmpeg, ffmpeg, frame, info, make_clip, make_picture, make_tone
from video_render import (RenderError, card_png, end_card_png, illustration_png, prepare_image, render_video,
                          text_overlay_png, wrap_lines)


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
    assert Image.open(both).size == (1080, 1920) and Image.open(both).mode == "RGBA"
    assert alpha_rows(both) == [True, False, True]                   # callout near top, caption in lower safe area
    only_caption = text_overlay_png("", "A caption only", tmp_path / "cap.png")
    assert alpha_rows(only_caption) == [False, False, True]
    only_title = text_overlay_png("WET ROCK TEST", "", tmp_path / "title.png")
    assert alpha_rows(only_title) == [True, False, False]


def test_cta_text_uses_a_wide_closing_end_card(tmp_path):
    regular = text_overlay_png("SHOP THE COLLECTION", "", tmp_path / "regular.png")
    closing = text_overlay_png(
        "SHOP THE COLLECTION",
        "Tap the link in bio.",
        tmp_path / "closing.png",
        scene_kind="cta",
    )

    with Image.open(regular) as regular_image, Image.open(closing) as closing_image:
        regular_box = regular_image.getchannel("A").getbbox()
        closing_box = closing_image.getchannel("A").getbbox()

    assert closing_box[0] < regular_box[0]
    assert closing_box[2] > regular_box[2]
    assert closing_box[3] > regular_box[3]


def test_very_long_text_still_fits_inside_the_frame(tmp_path):
    png = text_overlay_png("word " * 80, "caption " * 80, tmp_path / "long.png")
    bbox = Image.open(png).getchannel("A").getbbox()
    assert bbox[0] >= 0 and bbox[2] <= 1080 and bbox[3] <= 1920


def test_text_cards_are_vertical_coloured_and_vary(tmp_path):
    a, b = card_png("Trail running shoes", 0, tmp_path / "a.jpg"), card_png("", 1, tmp_path / "b.jpg")
    assert Image.open(a).size == (1080, 1920)
    assert ImageStat.Stat(Image.open(a)).mean != ImageStat.Stat(Image.open(b)).mean


def test_closing_cards_are_clean_and_include_an_optional_product_photo(tmp_path):
    photo = make_picture(tmp_path / "course.jpg", (320, 220))
    with_photo = end_card_png(
        "Travel Spanish Practice",
        "12 audio lessons",
        photo,
        0,
        tmp_path / "with-photo.jpg",
    )
    without_photo = end_card_png(
        "Travel Spanish Practice",
        "40 essential phrases",
        None,
        1,
        tmp_path / "without-photo.jpg",
    )

    with Image.open(with_photo) as photo_card, Image.open(without_photo) as graphic_card:
        assert photo_card.size == graphic_card.size == (1080, 1920)
        assert ImageChops.difference(photo_card, graphic_card).getbbox() is not None
        assert ImageStat.Stat(graphic_card).stddev[0] > 20


def test_closing_card_uses_a_matching_headphone_or_bottle_graphic(monkeypatch, tmp_path):
    drawn = []
    draw_headphones = vr._draw_headphones
    draw_bottle = vr._draw_bottle

    def track_headphones(draw, bounds, **kwargs):
        drawn.append("headphones")
        return draw_headphones(draw, bounds, **kwargs)

    def track_bottle(draw, bounds, **kwargs):
        drawn.append("bottle")
        return draw_bottle(draw, bounds, **kwargs)

    monkeypatch.setattr(vr, "_draw_headphones", track_headphones)
    monkeypatch.setattr(vr, "_draw_bottle", track_bottle)
    end_card_png(
        "QuietNest Wireless Over-Ear Headphones",
        "40-hour battery life",
        None,
        0,
        tmp_path / "headphones-card.jpg",
    )
    end_card_png(
        "TrailSip Stainless Steel Bottle",
        "Keeps drinks cold",
        None,
        1,
        tmp_path / "bottle-card.jpg",
    )

    assert drawn == ["headphones", "bottle"]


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
    ) == "bottle_bag"
    assert vr._illustration_style("A close-up of the bottle.") == "bottle"


def test_headphone_and_bottle_scripts_get_scene_specific_graphics(tmp_path):
    headphones = [
        "A student puts on generic over-ear headphones in a busy café, then focuses on a laptop.",
        "A student studies in a library wearing headphones, completely focused on the screen.",
        "Close up of the ear cups and a charging cable plugged into the headphones.",
        "Foldable headphones are placed beside a backpack on a desk.",
    ]
    bottle_scenes = [
        "A student pulls a warm, sweating bottle out of a backpack and checks the water.",
        "Close up of the bottle sliding smoothly into a car cup holder while driving to work.",
        "The bottle tossed sideways onto a stack of papers inside a busy canvas bag.",
        "Smiling person holding the steel bottle on a desk, then a final product screen.",
    ]

    assert [vr._illustration_style(scene) for scene in headphones] == [
        "headphones",
        "headphones",
        "headphones_detail",
        "foldable_headphones",
    ]
    assert [vr._illustration_style(scene) for scene in bottle_scenes] == [
        "bottle_bag",
        "bottle_car",
        "bottle_bag",
        "bottle_person",
    ]

    cafe = illustration_png("", headphones[0], 0, tmp_path / "cafe.jpg")
    library = illustration_png("", headphones[1], 0, tmp_path / "library.jpg")
    closeup = illustration_png("", headphones[2], 0, tmp_path / "closeup.jpg")
    foldable = illustration_png("", headphones[3], 0, tmp_path / "foldable.jpg")
    bottle_wet = illustration_png("", bottle_scenes[0], 0, tmp_path / "bottle-wet.jpg")
    bottle_car = illustration_png("", bottle_scenes[1], 0, tmp_path / "bottle-car.jpg")
    bottle_bag = illustration_png("", bottle_scenes[2], 0, tmp_path / "bottle-bag.jpg")

    outputs = [cafe, library, closeup, foldable, bottle_wet, bottle_car, bottle_bag]
    assert all(Image.open(path).size == (1080, 1920) for path in outputs)
    assert len({path.read_bytes() for path in outputs}) == len(outputs)


def test_stock_video_windows_trim_long_clips_to_the_scene_duration():
    assert vr._centered_video_start(12, 4) == 4
    assert vr._centered_video_start(3, 5) == 0


def test_a_customers_picture_is_prepared_for_vertical_rendering(tmp_path):
    source = make_picture(tmp_path / "wide.jpg")
    out = prepare_image(source, tmp_path / "ready.jpg")
    assert Image.open(out).size == (1080, 1920)
    assert prepare_image(source.read_bytes(), tmp_path / "from_bytes.jpg").exists()


def test_landscape_product_photo_is_contained_in_the_vertical_card(tmp_path):
    source = Image.new("RGB", (400, 200), (30, 180, 60))
    ImageDraw.Draw(source).rectangle((200, 0, 399, 199), fill=(40, 80, 220))
    source_path = tmp_path / "landscape-product.png"
    source.save(source_path)

    prepared = prepare_image(source_path, tmp_path / "framed-product.jpg")

    with Image.open(prepared) as image:
        assert image.size == (1080, 1920)
        left_detail = image.getpixel((300, 650))
        right_detail = image.getpixel((780, 650))
    assert left_detail[1] > left_detail[0] * 2
    assert right_detail[2] > right_detail[0] * 2


def test_scene_frames_hide_editor_metadata_and_animate_script_text(tmp_path):
    background = card_png("", 0, tmp_path / "scene.jpg")
    item = {
        "bg_path": background,
        "duration": 1,
        "card_title": "Trail running shoes",
        "time_label": "0-2s",
        "scene_kind": "product",
        "scene_index": 0,
        "scene_total": 3,
        "text": "FIELD TEST",
        "caption": "These shoes grip wet rock.",
    }

    pattern = vr._render_scene_frames(item, tmp_path / "first")
    paths = sorted(pattern.parent.glob("*.jpg"))
    assert len(paths) == 30
    with Image.open(paths[0]) as first, Image.open(paths[-1]) as last:
        assert first.size == (1080, 1920)
        assert ImageChops.difference(first, last).getbbox() is not None

    changed = dict(
        item,
        time_label="2-4s",
        card_title="Different product name",
        scene_total=9,
    )
    changed_pattern = vr._render_scene_frames(changed, tmp_path / "changed")
    with Image.open(paths[0]) as first, Image.open(next(changed_pattern.parent.glob("*.jpg"))) as other:
        assert ImageChops.difference(first, other).getbbox() is None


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
    assert re.search(r"Video: h264.*, 1080x1920", report) and "Audio: aac" in report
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
