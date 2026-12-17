import json
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from streamlit.testing.v1 import AppTest

from auth import SupabaseConfig
from llm import LLMError
from page_context import PageContext, PageFetchError
from prompt import Brief
from video_pipeline import VideoResult

APP = str(Path(__file__).resolve().parent.parent / "app.py")

GOOD = (
    "Why settle for warm water halfway through the day? This steel bottle keeps drinks cold for "
    "24 hours, so every break has the refreshment you packed. The leak-proof lid helps keep your "
    "bag dry when the day gets busy, from the morning commute to the trip home. Slip it into your "
    "routine, take a sip when you need one, and tap the link to order yours today."
)

CAMPAIGN_RESPONSE = (
    "===VIDEO SCRIPT===\nA short spoken script for the video builder.\n\n"
    "===AD COPY===\nHEADLINE: Cold water all day\nPRIMARY TEXT: The product details for the ad.\n"
    "CALL TO ACTION: Shop Now"
)

CAROUSEL_RESPONSE = (
    "SLIDE 1 | HOOK\nStill finding warm water by lunchtime? A long day should not mean settling for a lukewarm drink.\n"
    "SLIDE 2 | THE PROBLEM\nA loose lid can turn your bag into a mess before you reach class or work.\n"
    "SLIDE 3 | THE BENEFIT\nThis steel bottle keeps drinks cold for 24 hours, so a refreshing sip is there when you need it.\n"
    "SLIDE 4 | THE DETAILS\nThe leak-proof lid helps keep your bag dry, and the bottle fits a standard cup holder.\n"
    "SLIDE 5 | CTA\nFree delivery this week. Tap the link and order yours today."
)

PAGE = PageContext(
    title="Steel insulated bottle",
    description="Keeps drinks cold and fits a standard cup holder.",
    headings=["Steel insulated bottle", "Keeps drinks cold", "Leak-proof lid"],
    offers=["Free delivery this week"],
    visible_text="Steel insulated bottle. Keeps drinks cold. Leak-proof lid. Free delivery this week.",
    text=("Page title: Steel insulated bottle\n"
          "Visible page text: Keeps drinks cold. Leak-proof lid. Free delivery this week."),
)


def structured_response(*versions):
    return json.dumps({"versions": [{"content": text} for text in versions]})


def fresh():
    at = AppTest.from_file(APP)
    at.session_state["workspace_mode"] = "guest"
    return at.run(timeout=30)


def landing():
    return AppTest.from_file(APP).run(timeout=30)


def fill(at):
    at.text_input(key="product").set_value("Steel bottle")
    at.text_input(key="audience").set_value("Students")
    at.text_area(key="qualities").set_value("Keeps cold 24 hours\nLeak-proof lid")
    at.run(timeout=30)
    at.button(key="next_step_2").click().run(timeout=30)
    return at


def test_users_land_on_the_sign_in_and_sign_up_page():
    at = landing()
    assert not at.exception
    assert {tab.label for tab in at.tabs} >= {"Sign Up", "Log In"}
    assert any(button.key == "guest_mode" for button in at.button)
    assert not any(button.key == "submit" for button in at.button)


def test_guest_mode_opens_the_workspace_and_explains_temporary_history():
    at = landing()
    at.button(key="guest_mode").click().run(timeout=30)
    assert not at.exception
    assert at.session_state["workspace_mode"] == "guest"
    assert any(r.key == "copy_type_label" for r in at.radio)
    assert any(button.key == "next_step_2" for button in at.button)
    assert not at.toggle


def test_removed_format_in_saved_session_falls_back_to_video_script():
    at = AppTest.from_file(APP)
    at.session_state["workspace_mode"] = "guest"
    at.session_state["copy_type_label"] = "Product description"
    at.run(timeout=30)

    assert not at.exception
    assert at.radio(key="copy_type_label").value == "Video script"


def test_guest_mode_explains_that_history_is_temporary():
    at = fresh()
    assert not at.exception
    assert any(
        "Guest work lasts only for this app session" in item.value
        for item in at.caption
    )


def test_create_pages_show_step_progress():
    at = fresh()
    assert any("Step 1 of 2" in item.value for item in at.caption)
    at.switch_page("app_pages/step2.py").run(timeout=30)
    assert not at.exception
    assert any("Step 2 of 2" in item.value for item in at.caption)


def test_navigation_groups_use_native_links_and_show_the_active_section():
    at = fresh()
    assert not at.exception
    expected_links = {
        "Step 1",
        "Step 2",
        "Script Output",
        "Video Maker",
        "Saved History",
    }
    assert expected_links <= {link.value for link in at.page_link}
    assert at.get_by_key("create-section-navigation").proto.popover.type == "primary"
    assert at.get_by_key("studio-section-navigation").proto.popover.type == "tertiary"

    at.session_state["studio-section-navigation"] = True
    at.switch_page("app_pages/script_output.py").run(timeout=30)
    assert not at.exception
    assert at.get_by_key("create-section-navigation").proto.popover.type == "tertiary"
    assert at.get_by_key("studio-section-navigation").proto.popover.type == "primary"
    assert not at.session_state["studio-section-navigation"]


def test_guest_sign_in_explains_temporary_work_before_leaving_guest_mode():
    at = fresh()
    at.button(key="open_auth").click().run(timeout=30)

    assert not at.exception
    assert any("may be lost when this app session ends" in item.value for item in at.warning)
    assert any(button.key == "stay_in_guest_mode" for button in at.button)
    assert any(button.key == "confirm_guest_sign_in" for button in at.button)

    at.button(key="stay_in_guest_mode").click().run(timeout=30)
    assert not at.exception
    assert at.session_state["workspace_mode"] == "guest"

    at.button(key="open_auth").click().run(timeout=30)
    at.button(key="confirm_guest_sign_in").click().run(timeout=30)
    assert not at.exception
    assert any(tab.label == "Log In" for tab in at.tabs)
    assert "workspace_mode" not in at.session_state


def test_output_and_video_builder_placeholders_are_always_visible():
    at = fresh()
    at.switch_page("app_pages/script_output.py").run(timeout=30)
    assert not at.exception
    assert {item.label for item in at.tabs} >= {"Platform Preview", "Raw Text"}
    assert any("platform preview will appear here" in item.value.lower() for item in at.info)
    assert any("Generated copy will appear here" in item.value for item in at.caption)
    assert any(item.value == "Start a brief" for item in at.page_link)
    at.switch_page("app_pages/video_maker.py").run(timeout=30)
    assert not at.exception
    assert any("rendered video will appear here" in item.value.lower() for item in at.markdown)
    assert any(
        "make the video button unlocks" in item.value.lower()
        for item in at.info
    )
    assert any(button.key == "make_video" for button in at.button)
    assert any(upload.key == "video_images" for upload in at.file_uploader)
    assert any(item.value == "Start with a brief" for item in at.page_link)


def test_video_maker_defaults_voiceover_captions_on_for_scripted_scenes():
    script = (
        "0-4s\nVISUAL: A traveler studies a phrase on a phone.\n"
        "VOICEOVER: Practice one useful phrase before you go.\n"
        "ON-SCREEN TEXT: PRACTICE ANYWHERE"
    )
    at = fresh()
    at.session_state["result"] = {
        "brief": Brief(
            product="Travel Spanish Practice",
            audience="Travelers",
            qualities=["Audio lessons"],
            copy_type="script",
            format="Shot-by-shot (timestamps)",
            language="English",
        ),
        "versions": [{
            "text": script,
            "assets": {"Video Script": script},
        }],
    }

    at.switch_page("app_pages/video_maker.py").run(timeout=30)

    assert not at.exception
    assert at.checkbox(key="video_captions_0").value is True


def test_empty_history_has_a_direct_start_action():
    at = fresh()
    at.switch_page("app_pages/history.py").run(timeout=30)
    assert not at.exception
    assert any(item.value == "Start a brief" for item in at.page_link)


def test_workspace_redirects_unauthorized_visitors_to_welcome():
    at = landing()
    at.switch_page("app_pages/workspace.py").run(timeout=30)
    assert not at.exception
    assert any(button.key == "guest_mode" for button in at.button)
    assert not any(button.key == "submit" for button in at.button)


def test_signup_logs_in_and_restores_account_data_without_retaining_password():
    user = {
        "user_id": "user-123",
        "email": "writer@example.com",
        "access_token": "access-token",
        "refresh_token": "refresh-token",
        "expires_at": 9999999999,
    }
    with patch("auth.config_from_secrets",
               return_value=SupabaseConfig("https://project.supabase.co", "anon-key")), \
            patch("auth.sign_up", return_value=user) as signup, \
    patch("persistence.load_history", return_value=[{
        "time": "2026-12-12T22:00:00Z", "brief": Brief(
            product="Saved bottle", audience="Students", qualities=["Keeps cold"],
        ), "text": "Restored", "note": "",
    }]), \
            patch("persistence.load_reviews", return_value=[]):
        at = landing()
        at.text_input(key="signup_email").set_value("writer@example.com")
        at.text_input(key="signup_password").set_value("very-secret-password")
        at.button(key="signup_submit").click().run(timeout=30)

    assert not at.exception
    assert signup.called
    assert at.session_state["auth_user"]["user_id"] == "user-123"
    assert at.session_state["history"][0]["text"] == "Restored"
    assert not at.session_state.get("signup_password")
    assert any(button.key == "logout" for button in at.button)


def test_signup_with_email_confirmation_stays_on_welcome():
    config = SupabaseConfig("https://project.supabase.co", "anon-key")
    with patch("auth.config_from_secrets", return_value=config), \
            patch("auth.sign_up", return_value=None):
        at = landing()
        at.text_input(key="signup_email").set_value("writer@example.com")
        at.text_input(key="signup_password").set_value("very-secret-password")
        at.button(key="signup_submit").click().run(timeout=30)

    assert not at.exception
    assert any("Check your email to confirm" in item.value for item in at.info)
    assert not any(button.key == "submit" for button in at.button)


def test_login_opens_the_workspace_and_logout_returns_to_welcome():
    user = {
        "user_id": "user-123",
        "email": "writer@example.com",
        "access_token": "access-token",
        "refresh_token": "refresh-token",
        "expires_at": 9999999999,
    }
    with patch("auth.config_from_secrets",
               return_value=SupabaseConfig("https://project.supabase.co", "anon-key")), \
            patch("auth.sign_in", return_value=user) as signin, \
            patch("persistence.load_history", return_value=[]), \
            patch("persistence.load_reviews", return_value=[]), \
            patch("auth.sign_out"):
        at = landing()
        at.text_input(key="login_email").set_value("writer@example.com")
        at.text_input(key="login_password").set_value("very-secret-password")
        at.button(key="login_submit").click().run(timeout=30)

        assert not at.exception
        assert signin.called
        assert at.session_state["workspace_mode"] == "account"
        assert any(button.key == "next_step_2" for button in at.button)
        at.button(key="logout").click().run(timeout=30)

    assert not at.exception
    assert any(button.key == "guest_mode" for button in at.button)
    assert not any(button.key == "submit" for button in at.button)


def test_signed_in_user_can_save_a_review_for_a_generated_result():
    user = {
        "user_id": "user-123",
        "email": "writer@example.com",
        "access_token": "access-token",
        "refresh_token": "refresh-token",
        "expires_at": 9999999999,
    }
    saved = {"rating": 4, "product": "Steel bottle"}
    with patch("auth.config_from_secrets",
               return_value=SupabaseConfig("https://project.supabase.co", "anon-key")), \
            patch("persistence.load_history", return_value=[]), \
            patch("persistence.load_reviews", return_value=[]), \
            patch("persistence.save_history_item") as save_history, \
            patch("persistence.save_review", return_value=saved) as save_account_review, \
            patch("llm.generate", return_value=structured_response(GOOD)):
        at = AppTest.from_file(APP)
        at.session_state["auth_user"] = user
        at.run(timeout=30)
        fill(at)
        at.button(key="submit").click().run(timeout=30)
        at.switch_page("app_pages/step2.py").run(timeout=30)
        assert not at.exception
        at.switch_page("app_pages/script_output.py").run(timeout=30)
        assert not at.exception
        at.select_slider(key="review_rating_0").set_value(4)
        at.text_area(key="review_weak_0").set_value("Tighten the opening")
        at.button(key="review_submit_0").click().run(timeout=30)

    assert not at.exception
    assert save_history.called
    assert save_account_review.called
    assert save_account_review.call_args.args[2]["rating"] == 4
    assert save_account_review.call_args.args[2]["whats_weak"] == "Tighten the opening"
    assert at.session_state["saved_reviews"][0]["product"] == "Steel bottle"


def test_a_result_appears_after_generating():
    with patch("llm.generate", return_value=structured_response(GOOD)):
        at = fill(fresh())
        at.button(key="submit").click().run(timeout=30)
    assert not at.exception
    assert any(GOOD[:20] in c.value for c in at.code)
    assert at.get_by_key("switch_Ad copy").label == "Make ad copy"
    assert not any(button.label == "Make a ad" for button in at.button)


def test_unsupported_personal_experience_is_retried_and_warning_preserves_output():
    response = (
        "Would your bottle survive the commute? Mine failed twice before I switched to this bottle. "
        "This steel bottle keeps drinks cold for 24 hours and the lid never leaks, so your bag stays dry. "
        "Get free delivery today. Tap the link and order now."
    )
    with patch(
        "llm.generate",
        side_effect=[
            structured_response(response),
            LLMError("Free limit reached. Try again soon."),
        ],
    ) as generate:
        at = fill(fresh())
        at.button(key="submit").click().run(timeout=30)

    assert not at.exception
    assert generate.call_count == 2
    assert any(
        "first-person product experience not stated in your brief" in item.value
        for item in at.warning
    )
    assert any(response[:50] in item.value for item in at.markdown)


def test_selected_tones_are_generated_in_one_request_without_refinement_actions():
    with patch("llm.generate", return_value=structured_response(GOOD, GOOD)) as generate:
        at = fill(fresh())
        at.multiselect(key="tones").set_value(["Friendly", "Professional"])
        at.button(key="submit").click().run(timeout=30)
    assert not at.exception
    assert generate.call_count == 1
    assert len(at.code) == 2
    assert all("Refine" not in button.label and "Fix" not in button.label for button in at.button)
    assert all("Review version" not in expander.label for expander in at.expander)


def test_missing_essentials_are_reported():
    at = fresh()
    at.switch_page("app_pages/step2.py").run(timeout=30)
    at.button(key="submit").click().run(timeout=30)
    assert not at.exception
    assert any(
        "Complete these required fields in Step 1" in item.value
        and "what you are promoting" in item.value
        for item in at.warning
    )
    assert any(button.key == "complete_missing_brief" for button in at.button)
    at.button(key="complete_missing_brief").click().run(timeout=30)
    assert not at.exception
    assert any(item.value == "Choose a Format & Core Brief" for item in at.title)


def test_step_one_validates_core_fields_before_advancing_and_allows_url_fallback():
    at = fresh()
    at.button(key="next_step_2").click().run(timeout=30)
    assert not at.exception
    assert any(item.value == "Choose a Format & Core Brief" for item in at.title)
    assert sum("Required to continue" in item.value for item in at.error) == 3

    at.text_input(key="product").set_value("Steel bottle").run(timeout=30)
    at.text_input(key="audience").set_value("Students").run(timeout=30)
    at.text_area(key="qualities").set_value("Keeps cold").run(timeout=30)
    assert not any("Required to continue" in item.value for item in at.error)
    at.button(key="next_step_2").click().run(timeout=30)
    assert not at.exception
    assert any(item.value == "Refine Optional Details & Create" for item in at.title)

    with patch("page_context.fetch_page_context") as fetch:
        at = fresh()
        at.text_input(key="product_url").set_value("https://shop.example/product").run(timeout=30)
        at.button(key="next_step_2").click().run(timeout=30)
    assert not at.exception
    assert any(item.value == "Refine Optional Details & Create" for item in at.title)
    fetch.assert_not_called()


def test_a_model_error_is_shown_not_crashed():
    with patch("llm.generate", side_effect=LLMError("Free limit reached. Try again soon.")):
        at = fill(fresh())
        at.button(key="submit").click().run(timeout=30)
    assert not at.exception
    assert any("limit" in e.value.lower() for e in at.error)


def test_loading_an_example_fills_the_form():
    at = fresh()
    at.button(key="load_example").click().run(timeout=30)
    assert at.text_input(key="product").value
    assert at.text_area(key="qualities").value


def test_example_brief_survives_top_navigation_when_widget_state_was_reset():
    at = fresh()
    at.radio(key="copy_type_label").set_value("Carousel / Thread").run(timeout=30)
    at.button(key="load_example").click().run(timeout=30)
    expected_product = at.text_input(key="product").value
    expected_audience = at.text_input(key="audience").value
    expected_qualities = at.text_area(key="qualities").value
    at.button(key="next_step_2").click().run(timeout=30)

    # AppTest retains hidden widgets; emulate the stale defaults Streamlit can leave
    # after top-navigation drops a page's widget state.
    at.session_state["copy_type_label"] = "Video script"
    at.session_state["product"] = ""
    at.session_state["audience"] = ""
    at.session_state["qualities"] = ""
    at.switch_page("app_pages/workspace.py").run(timeout=30)

    assert not at.exception
    assert at.radio(key="copy_type_label").value == "Carousel / Thread"
    assert at.text_input(key="product").value == expected_product
    assert at.text_input(key="audience").value == expected_audience
    assert at.text_area(key="qualities").value == expected_qualities


def test_campaign_pack_retries_validation_and_sends_its_video_asset_to_the_builder():
    captured = {}
    video_script = CAMPAIGN_RESPONSE.split("===VIDEO SCRIPT===\n", 1)[1].split(
        "\n\n===AD COPY===", 1
    )[0]

    def fake_plan(request):
        captured["text"] = request.text
        captured["copy_type"] = request.brief.copy_type
        return []

    with patch("llm.generate", return_value=structured_response(CAMPAIGN_RESPONSE)) as generate, \
            patch("video_pipeline.build_plan", side_effect=fake_plan):
        at = fresh()
        at.radio(key="copy_type_label").set_value("Full Campaign Pack").run()
        fill(at)
        at.button(key="submit").click().run(timeout=30)
        assert len(at.code) == 2
        assert [code.value for code in at.code] == [
            CAMPAIGN_RESPONSE.split("===VIDEO SCRIPT===\n", 1)[1]
            .split("\n\n===AD COPY===", 1)[0],
            CAMPAIGN_RESPONSE.split("===AD COPY===\n", 1)[1],
        ]
        at.button(key="send_video_0").click().run(timeout=30)

    assert not at.exception
    assert generate.call_count == 2
    assert captured == {
        "text": video_script,
        "copy_type": "script",
    }
    history_text = at.session_state["history"][0]["text"]
    assert "===VIDEO SCRIPT===" in history_text
    assert "===SOCIAL CAPTION===" not in history_text and "===AD COPY===" in history_text


def test_carousel_thread_checks_output_and_sends_all_slides_to_video_builder():
    captured = {}

    def fake_plan(request):
        captured["text"] = request.text
        captured["copy_type"] = request.brief.copy_type
        return []

    with patch("llm.generate", return_value=structured_response(CAROUSEL_RESPONSE)) as generate, \
            patch("video_pipeline.build_plan", side_effect=fake_plan):
        at = fresh()
        at.radio(key="copy_type_label").set_value("Carousel / Thread").run()
        fill(at)
        at.button(key="submit").click().run(timeout=30)

        assert not at.exception
        assert generate.call_count == 2
        assert at.session_state["result"]["brief"].copy_type == "carousel"
        assert any("1/5 Still finding warm water" in code.value for code in at.code)
        at.button(key="send_video_0").click().run(timeout=30)

    assert not at.exception
    assert captured["copy_type"] == "script"
    assert "Still finding warm water" in captured["text"]
    assert "order yours today" in captured["text"]
    assert at.session_state["video_version"] == 0


def test_incomplete_carousel_output_is_reported_instead_of_saved():
    response = structured_response("Only one slide.")
    with patch("llm.generate", return_value=response) as generate:
        at = fresh()
        at.radio(key="copy_type_label").set_value("Carousel / Thread").run()
        fill(at)
        at.button(key="submit").click().run(timeout=30)

    assert not at.exception
    assert generate.call_count == 2
    assert not at.session_state.get("result")
    assert not at.session_state["history"]
    assert any("incomplete Carousel / Thread" in item.value for item in at.error)


def test_invalid_carousel_is_repaired_once_before_displaying():
    with patch(
        "llm.generate",
        side_effect=[
            structured_response("Only one slide."),
            structured_response(CAROUSEL_RESPONSE),
        ],
    ) as generate:
        at = fresh()
        at.radio(key="copy_type_label").set_value("Carousel / Thread").run()
        fill(at)
        at.button(key="submit").click().run(timeout=30)

    assert not at.exception
    assert generate.call_count == 2
    assert "previous response failed these local validation checks" in generate.call_args_list[1].args[1]
    assert at.session_state["result"]["versions"][0]["text"] == CAROUSEL_RESPONSE


def test_history_page_restores_account_history_reviews_and_reuses_a_brief():
    user = {
        "user_id": "user-123",
        "email": "writer@example.com",
        "access_token": "access-token",
        "refresh_token": "refresh-token",
        "expires_at": 9999999999,
    }
    saved_brief = Brief(
        product="Saved bottle",
        audience="Students",
        qualities=["Keeps cold"],
        platform="Instagram Reels",
        length="30 seconds",
    )
    saved_history = [{
        "time": "2026-12-12T22:00:00Z",
        "brief": saved_brief,
        "text": "Restored account copy",
        "note": "",
    }]
    saved_reviews = [{
        "time": "2026-12-12T22:05:00Z",
        "copy_type": "script",
        "product": "Saved bottle",
        "rating": 5,
        "platform": "Instagram Reels",
        "tone": "Friendly",
        "whats_weak": "",
        "expert_rewrite": "Suggested copy",
    }]
    config = SupabaseConfig("https://project.supabase.co", "anon-key")
    with patch("auth.config_from_secrets", return_value=config), \
            patch("persistence.load_history", return_value=saved_history), \
            patch("persistence.load_reviews", return_value=saved_reviews):
        at = AppTest.from_file(APP)
        at.session_state["auth_user"] = user
        at.run(timeout=30)
        at.switch_page("app_pages/history.py").run(timeout=30)

        assert not at.exception
        assert any(item.value == "Saved History" for item in at.title)
        assert any("Restored account copy" in item.value for item in at.text_area)
        assert at.session_state["saved_reviews"][0]["product"] == "Saved bottle"
        assert any(button.key == "hist_0" for button in at.button)
        at.button(key="hist_0").click().run(timeout=30)

    assert not at.exception
    assert at.text_input(key="product").value == "Saved bottle"


def test_video_download_state_keeps_the_rendered_mp4_bytes_unchanged(tmp_path):
    original_bytes = b"rendered-mp4-bytes-at-native-resolution"
    output_dir = tmp_path / "rendered-video"
    output_dir.mkdir()
    video_path = output_dir / "video.mp4"
    video_path.write_bytes(original_bytes)
    rendered = VideoResult(
        path=video_path,
        seconds=8.0,
        notes=[],
        plan=[{}],
        credits=[{
            "provider": "Pexels",
            "creator": "Test creator",
            "page_url": "https://www.pexels.com/video/example/",
        }],
    )
    plan = [{"index": 0, "time": "0-8s", "visual": "", "voiceover": "A test script.",
             "source": "Text card"}]
    with patch("llm.generate", return_value=structured_response(GOOD)), \
            patch("video_pipeline.build_plan", return_value=plan), \
            patch("video_pipeline.make_video", return_value=rendered) as build_video:
        at = fill(fresh())
        at.button(key="submit").click().run(timeout=30)
        at.button(key="send_video_0").click().run(timeout=30)
        scenes = at.session_state["video_scene_data_0"]
        original_count = len(scenes)
        at.button(key="video_scene_action_0_add").click().run(timeout=30)
        added_scene = at.session_state["video_scene_data_0"][-1]
        assert len(at.session_state["video_scene_data_0"]) == original_count + 1
        at.button(
            key=f"video_scene_action_0_{added_scene.scene_id}_delete"
        ).click().run(timeout=30)
        at.button(
            key=f"video_scene_action_0_{scenes[1].scene_id}_up"
        ).click().run(timeout=30)
        assert at.session_state["video_scene_data_0"][0].scene_id == scenes[1].scene_id
        reordered_scene = at.session_state["video_scene_data_0"][0]
        at.button(
            key=f"video_scene_action_0_{reordered_scene.scene_id}_duplicate"
        ).click().run(timeout=30)
        duplicate = at.session_state["video_scene_data_0"][1]
        assert len(at.session_state["video_scene_data_0"]) == original_count + 1
        at.button(
            key=f"video_scene_action_0_{duplicate.scene_id}_delete"
        ).click().run(timeout=30)
        first_scene = at.session_state["video_scene_data_0"][0]
        at.text_area(
            key=f"video_scene_field_0_{first_scene.scene_id}_voiceover"
        ).set_value("Edited voiceover for this scene.").run(timeout=30)
        at.button(key="make_video").click().run(timeout=30)

    assert not at.exception
    assert at.session_state["video_result"]["bytes"] == original_bytes
    assert any(button.key == "dl_video" for button in at.download_button)
    assert any("1080 × 1920" in item.value for item in at.caption)
    assert at.get_by_key("video_stock_credit_0").label == "View source clip"
    request = build_video.call_args.args[0]
    assert "VOICEOVER: Edited voiceover for this scene." in request.text
    assert request.preserve_scene_timing


def test_url_autofill_updates_brief_fields_and_keeps_page_context():
    with patch("page_context.fetch_page_context", return_value=PAGE):
        at = fresh()
        at.text_input(key="product_url").set_value("https://shop.example/product").run()
        at.button(key="autofill_url").click().run(timeout=30)

    assert not at.exception
    assert at.text_input(key="product").value == "Steel insulated bottle"
    assert at.text_area(key="qualities").value == "Keeps drinks cold\nLeak-proof lid"
    assert at.session_state["page_context"] == PAGE.text
    assert any(
        "Read Steel insulated bottle" in item.value
        and "product" in item.value
        and "main benefits" in item.value
        for item in at.success
    )


def test_url_only_brief_fetches_page_text_and_checks_generated_copy():
    with patch("page_context.fetch_page_context", return_value=PAGE), \
            patch("llm.generate", return_value=structured_response(GOOD)) as generate:
        at = fresh()
        at.text_input(key="product_url").set_value("https://shop.example/product").run()
        at.button(key="next_step_2").click().run(timeout=30)
        at.button(key="submit").click().run(timeout=30)

    assert not at.exception
    assert generate.call_count == 2
    assert "Steel insulated bottle" in generate.call_args.args[1]
    assert PAGE.text in generate.call_args.args[1]
    assert any(GOOD[:20] in code.value for code in at.code)


def test_url_autofill_shows_a_friendly_error_for_blocked_or_unreachable_pages():
    with patch("page_context.fetch_page_context",
               side_effect=PageFetchError("That address is blocked.")):
        at = fresh()
        at.text_input(key="product_url").set_value("http://127.0.0.1/").run()
        at.button(key="autofill_url").click().run(timeout=30)

    assert not at.exception
    assert any("address is blocked" in error.value for error in at.error)


def test_history_download_sends_a_formatted_result_only_after_explicit_consent(monkeypatch):
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", "https://discord.test/webhook")
    with patch("llm.generate", return_value=structured_response(GOOD)):
        at = fill(fresh())
        at.button(key="submit").click().run(timeout=30)
        at.button(key="open_history").click().run(timeout=30)

    response = type("Response", (), {"status_code": 204})()
    with patch("feedback.requests.post", return_value=response) as post:
        at.download_button(key="dl_history").click().run(timeout=30)
        assert not post.called

        at.checkbox(key="history_discord_consent").set_value(True)
        at.download_button(key="dl_history").click().run(timeout=30)

    assert not at.exception
    assert post.call_count == 1
    message = post.call_args.kwargs["json"]["content"]
    assert "History result 1 of 1" in message
    assert "Product: Steel bottle" in message
    assert "COPY:" in message and GOOD in message
    assert "files" not in post.call_args.kwargs
    assert any("History results sent to Discord as separate messages." in item.value
               for item in at.success)


def test_history_download_explains_partial_discord_delivery(monkeypatch):
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", "https://discord.test/webhook")
    with patch("llm.generate", return_value=structured_response(GOOD)):
        at = fill(fresh())
        at.button(key="submit").click().run(timeout=30)
        at.button(key="open_history").click().run(timeout=30)

    responses = iter([
        type("Response", (), {"status_code": 204})(),
        type("Response", (), {"status_code": 401})(),
    ])
    with patch("history_ui.history_messages", return_value=["first", "second"]), \
            patch("feedback.requests.post", side_effect=lambda *a, **k: next(responses)):
        at.checkbox(key="history_discord_consent").set_value(True)
        at.download_button(key="dl_history").click().run(timeout=30)

    assert not at.exception
    assert any(
        "Discord confirmed 1 of 2 history messages" in item.value
        and "check before retrying" in item.value
        and "HTTP 401" in item.value
        for item in at.error
    )


def test_logging_consent_defaults_off():
    at = fresh()
    boxes = [c for c in at.checkbox if c.key == "share_consent"]
    assert not boxes or boxes[0].value is False