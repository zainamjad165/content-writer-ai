import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import video_pipeline
from exports import parse_shot_list
from media import info, make_picture, make_tone
from prompt import Brief
from video_assets import AssetError
from video_editor import (
    EditableScene,
    initial_scenes,
    new_scene,
    scene_edits_changed,
    serialize_scenes,
)
from video_pipeline import MAX_IMAGES, VideoRequest, build_plan, make_video
from video_render import RenderError, RenderResult

# a short reel (6 seconds) so the real renders stay quick
SHORT = """0-2s
VISUAL: Runner jogs across an open field at sunrise.
VOICEOVER: This field ends most runs.
ON-SCREEN TEXT: FIELD TEST

2-4s
VISUAL: Runner jogs along a busy town street.
VOICEOVER: Not these shoes.
ON-SCREEN TEXT: STAYS GRIPPED

4-6s
VISUAL: A product shot of the trail running shoes with the launch badge.
VOICEOVER: Tap the link in bio.
ON-SCREEN TEXT: 20% OFF"""

PLAIN = "Would your desk survive a workday? Mine never did. Tap the link."


def brief(**kw):
    base = dict(product="Trail running shoes", audience="Runners", qualities=["Grips"], length="15 seconds",
                copy_type="script", format="Shot-by-shot (timestamps)", language="English")
    base.update(kw)
    return Brief(**base)


@pytest.fixture(autouse=True)
def prevent_implicit_network_stock_searches(monkeypatch):
    monkeypatch.setattr(
        video_pipeline.stock_media,
        "configured_api_keys",
        lambda: {},
    )


def test_initial_scenes_keep_script_content_and_initialize_captions():
    scenes = initial_scenes(
        "0-3s\nVISUAL: Bottle on a desk.\nVOICEOVER: Cold water all day.\nON-SCREEN TEXT: 24 HOURS",
        brief(),
    )

    assert len(scenes) == 1
    assert scenes[0].seconds == 1
    assert scenes[0].visual == "Bottle on a desk."
    assert scenes[0].voiceover == scenes[0].caption == "Cold water all day."
    assert scenes[0].on_screen == "24 HOURS"
    assert scenes[0].source == "Auto"
    assert (scenes[0].script_start, scenes[0].script_end) == (0, 3)


def test_generated_scenes_default_to_one_second_and_remain_editable():
    original = initial_scenes(SHORT, brief())
    scenes = initial_scenes(SHORT, brief())

    assert [scene.seconds for scene in scenes] == [1, 1, 1]

    scenes[0].seconds = 4
    assert scene_edits_changed(scenes, original)
    serialized = serialize_scenes(scenes)
    assert "0-4s\nVISUAL: Runner jogs across an open field" in serialized
    assert "4-6s\nVISUAL: Runner jogs along a busy town street" in serialized


def test_storyboard_content_edits_preserve_original_script_timestamps():
    scenes = initial_scenes(SHORT, brief())
    scenes[0].visual = "Runner jogs uphill at sunrise."

    serialized = serialize_scenes(scenes)

    assert serialized.startswith(
        "0-2s\nVISUAL: Runner jogs uphill at sunrise.\n"
        "VOICEOVER: This field ends most runs."
    )
    assert "\n2-4s\nVISUAL: Runner jogs along a busy town street." in serialized
    assert "\n4-6s\nVISUAL: A product shot of the trail running shoes" in serialized


def test_added_scene_defaults_to_one_second():
    assert new_scene().seconds == 1


def test_scene_edits_serialize_in_order_with_contiguous_timing():
    scenes = [
        EditableScene("one", 3, "Bottle on a desk.", "Cold water.", "24 HOURS", "Cold water."),
        EditableScene("two", 2, "A hand picks it up.", "Take it anywhere.", "", "Take it anywhere."),
    ]

    text = serialize_scenes(scenes)

    assert "0-3s\nVISUAL: Bottle on a desk.\nVOICEOVER: Cold water.\nON-SCREEN TEXT: 24 HOURS" in text
    assert "3-5s\nVISUAL: A hand picks it up.\nVOICEOVER: Take it anywhere." in text
    assert not scene_edits_changed(scenes, [
        EditableScene("different-id", 3, "Bottle on a desk.", "Cold water.", "24 HOURS", "Cold water."),
        EditableScene("another-id", 2, "A hand picks it up.", "Take it anywhere.", "", "Take it anywhere."),
    ])


@pytest.mark.parametrize(
    ("scenes", "message"),
    [
        ([], "at least one scene"),
        ([EditableScene("one", 0, "A visual", "", "", "")], "at least one whole second"),
        ([EditableScene("one", 91, "A visual", "", "", "")], "cannot total more than 90"),
        ([EditableScene("one", 2, "", "", "", "")], "Each scene needs"),
    ],
)
def test_invalid_storyboards_are_rejected(scenes, message):
    with pytest.raises(ValueError, match=message):
        serialize_scenes(scenes)


@pytest.fixture
def media(tmp_path_factory):
    folder = tmp_path_factory.mktemp("media")
    return {"picture": make_picture(folder / "p.jpg").read_bytes()}


def fake_voice(calls=None):
    def speak(text, voice, path):
        if calls is not None:
            calls.append((text, voice))
        make_tone(path, 1.0)
    return speak


def stub_render(monkeypatch):
    """Skip the slow video building and just record what would have been drawn."""
    captured = {}

    def fake(items, output, workdir, ffmpeg_exe=None, progress=None):
        captured["items"] = items
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(b"fake video")
        if progress:
            progress(1.0, "Done")
        return RenderResult(output, sum(i["duration"] for i in items))

    monkeypatch.setattr(video_pipeline, "render_video", fake)
    return captured


def test_the_plan_shows_time_words_and_where_each_picture_comes_from():
    request = VideoRequest(SHORT, brief(), images=[b"x"])
    plan = build_plan(request)
    assert [p["time"] for p in plan] == ["0-2s", "2-4s", "4-6s"]
    assert plan[0]["source"] == "Your product image 1"
    assert plan[2]["source"] == "Branded closing card"
    assert plan[2]["kind"] == "cta" and plan[0]["on_screen"] == "FIELD TEST"
    assert build_plan(VideoRequest("", brief())) == []


def test_plan_explains_automatic_stock_and_local_fallback(monkeypatch):
    monkeypatch.setattr(
        video_pipeline.stock_media,
        "configured_api_keys",
        lambda: {"Pexels": "test-key", "Pixabay": ""},
    )

    plan = build_plan(VideoRequest(SHORT, brief(), illustrations=True))

    assert [scene["source"] for scene in plan] == [
        "Automatic stock footage or local fallback",
        "Automatic stock footage or local fallback",
        "Branded closing card",
    ]


def test_timestamped_script_fields_reach_each_video_scene_unchanged(monkeypatch, tmp_path):
    captured = stub_render(monkeypatch)
    make_video(
        VideoRequest(
            SHORT.replace("0-2s", "0–2s"),
            brief(),
            voice=False,
            captions=True,
            illustrations=True,
        ),
        tmp_path,
    )

    first, second, final = captured["items"]
    assert first["time_label"] == "0–2s"
    assert first["duration"] == 2
    assert first["visual"] == "Runner jogs across an open field at sunrise."
    assert first["text"] == "FIELD TEST"
    assert first["caption"] == "This field ends most runs."
    assert second["time_label"] == "2-4s"
    assert second["visual"] == "Runner jogs along a busy town street."
    assert final["time_label"] == "4-6s"
    assert final["text"] == "20% OFF"
    assert final["caption"] == "Tap the link in bio."


def test_stock_clips_are_matched_to_script_scenes_and_keep_timestamp_durations(
    monkeypatch, tmp_path,
):
    captured = stub_render(monkeypatch)
    clip_path = tmp_path / "stock.mp4"
    clip_path.write_bytes(b"stock")
    monkeypatch.setattr(
        video_pipeline.stock_media,
        "configured_api_keys",
        lambda: {"Pexels": "test-key", "Pixabay": ""},
    )
    searches = []
    exclusions = []

    def fake_fetch(visual, *, duration, api_keys, exclude_video_ids):
        searches.append((visual, duration, api_keys))
        exclusions.append(set(exclude_video_ids))
        return (
            SimpleNamespace(
                path=clip_path,
                provider="Pexels",
                creator="Test creator",
                page_url="https://www.pexels.com/video/example/",
                video_id=str(len(searches)),
                query=" ".join(visual.split()[:3]),
            ),
            None,
        )

    monkeypatch.setattr(video_pipeline.stock_media, "fetch_stock_clip", fake_fetch)
    result = make_video(
        VideoRequest(SHORT, brief(), voice=False, illustrations=True),
        tmp_path / "render",
    )

    assert [query[0] for query in searches] == [
        "Runner jogs across an open field at sunrise.",
        "Runner jogs along a busy town street.",
    ]
    assert [query[1] for query in searches] == [2, 2]
    assert all(query[2]["Pexels"] == "test-key" for query in searches)
    assert exclusions == [set(), {"Pexels:1"}]
    assert [item["bg"] for item in captured["items"]] == ["video", "video", "endcard"]
    assert [item["duration"] for item in captured["items"]] == [2, 2, 2]
    assert [item["time_label"] for item in captured["items"]] == ["0-2s", "2-4s", "4-6s"]
    assert [item["visual"] for item in captured["items"]] == [
        segment["visual"] for segment in parse_shot_list(SHORT)
    ]
    assert [scene["source"] for scene in result.plan] == [
        "Pexels stock footage",
        "Pexels stock footage",
        "Branded closing card",
    ]
    assert result.credits == [{
        "provider": "Pexels",
        "creator": "Test creator",
        "page_url": "https://www.pexels.com/video/example/",
    }]


def test_stock_lookup_failure_uses_local_visuals_without_breaking_video(
    monkeypatch, tmp_path,
):
    captured = stub_render(monkeypatch)
    monkeypatch.setattr(
        video_pipeline.stock_media,
        "configured_api_keys",
        lambda: {"Pexels": "test-key", "Pixabay": ""},
    )
    monkeypatch.setattr(
        video_pipeline.stock_media,
        "fetch_stock_clip",
        lambda *args, **kwargs: (_ for _ in ()).throw(requests.ConnectionError("offline")),
    )

    result = make_video(
        VideoRequest(SHORT, brief(), voice=False, illustrations=True),
        tmp_path,
    )

    assert [item["bg"] for item in captured["items"]] == [
        "illustration",
        "illustration",
        "endcard",
    ]
    assert result.credits == []
    assert result.notes and "Local visuals were used instead" in result.notes[0]


def test_weak_stock_matches_use_the_script_guided_local_visuals(
    monkeypatch, tmp_path,
):
    captured = stub_render(monkeypatch)
    monkeypatch.setattr(
        video_pipeline.stock_media,
        "configured_api_keys",
        lambda: {"Pexels": "test-key", "Pixabay": ""},
    )
    monkeypatch.setattr(
        video_pipeline.stock_media,
        "fetch_stock_clip",
        lambda *args, **kwargs: (None, "no portrait clip matched"),
    )

    result = make_video(
        VideoRequest(SHORT, brief(), voice=False, illustrations=True),
        tmp_path,
    )

    assert [item["bg"] for item in captured["items"]] == [
        "illustration",
        "illustration",
        "endcard",
    ]
    assert result.credits == []
    assert result.notes and "Local visuals were used instead" in result.notes[0]


def test_duplicate_stock_clip_falls_back_instead_of_reusing_the_same_footage(
    monkeypatch, tmp_path,
):
    captured = stub_render(monkeypatch)
    clip_path = tmp_path / "duplicate.mp4"
    clip_path.write_bytes(b"stock")
    monkeypatch.setattr(
        video_pipeline.stock_media,
        "configured_api_keys",
        lambda: {"Pexels": "test-key", "Pixabay": ""},
    )
    calls = []

    def repeated_clip(visual, **kwargs):
        calls.append((visual, set(kwargs["exclude_video_ids"])))
        return (
            SimpleNamespace(
                path=clip_path,
                provider="Pexels",
                creator="Test creator",
                page_url="https://www.pexels.com/video/example/",
                video_id="same-video",
                query=" ".join(visual.split()[:3]),
            ),
            None,
        )

    monkeypatch.setattr(video_pipeline.stock_media, "fetch_stock_clip", repeated_clip)

    result = make_video(
        VideoRequest(SHORT, brief(), voice=False, illustrations=True),
        tmp_path / "render",
    )

    assert calls[0][1] == set()
    assert calls[1][1] == {"Pexels:same-video"}
    assert [item["bg"] for item in captured["items"]] == [
        "video",
        "illustration",
        "endcard",
    ]
    assert result.notes and "Local visuals were used instead" in result.notes[0]


def test_missing_stock_keys_use_local_fallback_with_a_clear_note(monkeypatch, tmp_path):
    captured = stub_render(monkeypatch)

    result = make_video(
        VideoRequest(SHORT, brief(), voice=False, illustrations=True),
        tmp_path,
    )

    assert [item["bg"] for item in captured["items"]] == [
        "illustration",
        "illustration",
        "endcard",
    ]
    assert result.notes
    assert "PEXELS_API_KEY or PIXABAY_API_KEY" in result.notes[0]


def test_auto_images_are_reserved_for_product_and_cta_scenes():
    request = VideoRequest(
        SHORT,
        brief(),
        images=[b"product image"],
        voice=False,
        illustrations=True,
    )

    plan = build_plan(request)

    assert [scene["source"] for scene in plan] == [
        "Free scene-aware illustration",
        "Free scene-aware illustration",
        "Branded closing card",
    ]


def test_at_most_six_pictures_are_used_and_overrides_are_respected(monkeypatch, tmp_path):
    captured = stub_render(monkeypatch)
    request = VideoRequest(SHORT, brief(), images=[b"x"] * 9, voice=False, overrides={0: "My product image", 1: "Text card"})
    make_video(request, tmp_path)
    assert [i["bg"] for i in captured["items"]] == ["image", "card", "endcard"]
    assert len(list(tmp_path.glob("upload_*.bin"))) == MAX_IMAGES


def test_a_complete_video_is_made_with_uploaded_pictures_and_a_voice(tmp_path, media):
    spoken = []
    request = VideoRequest(SHORT, brief(), images=[media["picture"]], voice=True, captions=True)
    seen = []
    result = make_video(request, tmp_path, tts=fake_voice(spoken),
                        progress=lambda fraction, message: seen.append(fraction))
    assert result.notes == []
    assert result.seconds == pytest.approx(6.0, abs=0.6)
    assert "Audio: aac" in info(result.path) and "1080x1920" in info(result.path)
    assert [text for text, voice in spoken] == ["This field ends most runs.", "Not these shoes.", "Tap the link in bio."]
    assert {voice for _, voice in spoken} == {"en-US-AriaNeural"}
    assert [p["source"] for p in result.plan] == [
        "Your product image 1",
        "Your product image 1",
        "Branded closing card",
    ]
    assert seen == sorted(seen) and seen[-1] == 1.0


def test_if_the_voice_service_fails_the_video_is_still_made_with_captions(tmp_path, media):
    def broken(text, voice, path):
        raise AssetError("The free voice service could not be reached or has changed.")
    result = make_video(VideoRequest(SHORT, brief(), images=[media["picture"]], voice=True), tmp_path, tts=broken)
    assert result.path.exists() and len(result.notes) == 1
    assert result.notes[0].startswith("No voiceover: The free voice service") and "captions only" in result.notes[0]


def test_one_failed_voice_line_removes_the_voice_everywhere_so_it_is_never_half_there(tmp_path, monkeypatch):
    captured = stub_render(monkeypatch)
    count = {"n": 0}

    def flaky(text, voice, path):
        count["n"] += 1
        if count["n"] == 2:
            raise AssetError("It stopped.")
        make_tone(path, 1.0)
    result = make_video(VideoRequest(SHORT, brief(), voice=True), tmp_path, tts=flaky)
    assert [i["voice"] for i in captured["items"]] == [None, None, None] and "No voiceover" in result.notes[0]


def test_with_nothing_to_show_every_part_is_a_text_card(tmp_path, monkeypatch):
    captured = stub_render(monkeypatch)
    make_video(VideoRequest(SHORT, brief(), voice=False), tmp_path)
    assert [i["bg"] for i in captured["items"]] == ["card", "card", "endcard"]
    assert captured["items"][0]["card_title"] == "Trail running shoes"


def test_free_illustrations_use_ai_visual_directions_without_images(tmp_path, monkeypatch):
    captured = stub_render(monkeypatch)
    request = VideoRequest(SHORT, brief(), voice=False, illustrations=True)
    assert {row["source"] for row in build_plan(request)} == {
        "Free scene-aware illustration",
        "Branded closing card",
    }

    make_video(request, tmp_path)
    assert [item["bg"] for item in captured["items"]] == [
        "illustration",
        "illustration",
        "endcard",
    ]
    assert captured["items"][0]["visual"] == "Runner jogs across an open field at sunrise."


def test_on_screen_text_and_captions_follow_simple_rules(tmp_path, monkeypatch):
    captured = stub_render(monkeypatch)
    make_video(VideoRequest(SHORT, brief(), voice=False, captions=False), tmp_path)
    first = captured["items"][0]
    assert first["text"] == "FIELD TEST" and first["caption"] == ""
    make_video(VideoRequest(SHORT, brief(), voice=False, captions=True), tmp_path / "b")
    assert captured["items"][0]["caption"] == "This field ends most runs."
    make_video(VideoRequest(PLAIN, brief(format="Voiceover only"), voice=False, captions=True), tmp_path / "c")
    assert [(i["text"], i["caption"]) for i in captured["items"]][0] == ("", "Would your desk survive a workday?")
    make_video(VideoRequest(PLAIN, brief(format="Voiceover only"), voice=False, captions=False), tmp_path / "d")
    assert all(i["text"] == "" and i["caption"] == "" for i in captured["items"])


def test_identical_on_screen_text_is_not_lost_when_captions_are_disabled(tmp_path, monkeypatch):
    captured = stub_render(monkeypatch)
    text = (
        "0-2s\nVISUAL: A product on a desk.\n"
        "VOICEOVER: One clear product benefit.\n"
        "ON-SCREEN TEXT: One clear product benefit."
    )

    make_video(VideoRequest(text, brief(), voice=False, captions=False), tmp_path)

    assert captured["items"][0]["text"] == "One clear product benefit."
    assert captured["items"][0]["caption"] == ""


def test_caption_overrides_can_change_or_hide_individual_captions(tmp_path, monkeypatch):
    captured = stub_render(monkeypatch)
    request = VideoRequest(
        SHORT,
        brief(),
        voice=False,
        captions=True,
        caption_overrides={0: "", 1: "A shorter caption."},
    )

    make_video(request, tmp_path)

    assert [item["caption"] for item in captured["items"]] == [
        "",
        "A shorter caption.",
        "Tap the link in bio.",
    ]


def test_the_voice_makes_a_part_longer_but_never_shorter(tmp_path, monkeypatch):
    captured = stub_render(monkeypatch)
    text = "0-1s\nVISUAL: Street.\nVOICEOVER: A line that the tone will outlast.\nON-SCREEN TEXT: X\n\n1-4s\nVISUAL: Park.\nVOICEOVER: Short.\nON-SCREEN TEXT: Y"
    make_video(VideoRequest(text, brief(), voice=True), tmp_path, tts=lambda t, v, p: make_tone(p, 2.0))
    first, second = [i["duration"] for i in captured["items"]]
    assert first == pytest.approx(2.25, abs=0.1) and first > 2.0              # stretched to fit the voice plus a pause
    assert second == 3.0                                                       # a short line never shrinks its part


def test_edited_voiceover_scenes_keep_selected_timing_and_report_extensions(tmp_path, monkeypatch):
    captured = stub_render(monkeypatch)
    text = "0-1s\nVOICEOVER: A line that needs more room."

    result = make_video(
        VideoRequest(text, brief(format="Voiceover only"), preserve_scene_timing=True),
        tmp_path,
        tts=lambda text, voice, path: make_tone(path, 2.0),
    )

    assert captured["items"][0]["duration"] == pytest.approx(2.25, abs=0.1)
    assert result.notes and "extended scene(s) 1" in result.notes[0]
    assert "planned 1.0s" in result.notes[0] and "rendered 2." in result.notes[0]


def test_an_empty_script_is_refused_politely(tmp_path):
    with pytest.raises(RenderError, match="nothing to turn into a video"):
        make_video(VideoRequest("   ", brief()), tmp_path)


def test_the_work_folder_is_created_when_none_is_given(monkeypatch):
    stub_render(monkeypatch)
    result = make_video(VideoRequest(SHORT, brief(), voice=False))
    assert result.path.exists()
