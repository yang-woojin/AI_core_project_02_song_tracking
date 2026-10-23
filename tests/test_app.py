import unittest
from unittest.mock import patch
from pathlib import Path

from streamlit.testing.v1 import AppTest
from music_domain.llm import ServiceError


class AppTests(unittest.TestCase):
    def open_conversation(self):
        app = AppTest.from_file(str(Path(__file__).resolve().parent.parent / "app.py"), default_timeout=15)
        app.session_state["page"] = "곡과 대화"
        return app.run()

    def test_first_page_is_artist_search_without_song_or_database_work(self):
        with patch("music_domain.store.counts") as counts, patch("music_domain.catalog.GeniusClient") as genius:
            app = AppTest.from_file(str(Path(__file__).resolve().parent.parent / "app.py"), default_timeout=15).run()
            self.assertFalse(app.exception)
            self.assertEqual(len(app.text_input), 0)
            self.assertEqual(len(app.get("bidi_component")), 1)
            self.assertEqual(len(app.selectbox), 0)
            self.assertEqual(len(app.chat_input), 0)
            self.assertEqual(app.session_state["page"], "홈")
            counts.assert_not_called()
            genius.assert_not_called()

    def test_home_search_connects_to_existing_artist_library(self):
        app = AppTest.from_file(str(Path(__file__).resolve().parent.parent / "app.py"), default_timeout=15).run()
        with patch("music_domain.home_ui.render_artist_search", side_effect=[{"type": "search", "query": "바두"}, None]):
            app.run()
        self.assertFalse(app.exception)
        self.assertIn("Erykah Badu", [s.value for s in app.subheader])
        next(b for b in app.button if b.label == "아티스트의 곡 보기").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.session_state["page"], "곡 목록")
        self.assertEqual(app.session_state["library_artist"], 909)

    def test_autocomplete_selection_opens_saved_artist_without_fetching(self):
        from music_domain.artist_directory import directory_artists
        entry = next(a for a in directory_artists() if a.get("id") == 909)
        with patch("music_domain.home_ui.render_artist_search", return_value={"type": "select", "key": entry["directory_key"]}), \
             patch("music_domain.home_ui.load_artist") as load:
            app = AppTest.from_file(str(Path(__file__).resolve().parent.parent / "app.py"), default_timeout=15).run()
        self.assertFalse(app.exception)
        self.assertEqual(app.session_state["page"], "곡 목록")
        self.assertEqual(app.session_state["library_artist"], 909)
        load.assert_not_called()

    def test_uncached_artist_selection_does_not_fetch_genius_or_generate_embeddings(self):
        from music_domain.artist_directory import directory_artists
        entry = directory_artists('Dwele')[0]
        with patch('music_domain.home_ui.render_artist_search', return_value={'type': 'select', 'key': entry['directory_key']}), \
             patch('music_domain.home_ui.artist_songs', return_value=[]), \
             patch('music_domain.home_ui.import_artist_page') as fetch, \
             patch('music_domain.home_ui.index_imported') as index:
            app = AppTest.from_file(str(Path(__file__).resolve().parent.parent / 'app.py'), default_timeout=15).run()
        self.assertFalse(app.exception)
        self.assertFalse(app.error)
        self.assertEqual(app.session_state['page'], '곡 목록')
        self.assertEqual(app.session_state['library_artist'], entry['id'])
        fetch.assert_not_called()
        index.assert_not_called()

    def test_explicit_refresh_failure_keeps_library_and_does_not_show_raw_error(self):
        from music_domain.genius import GeniusError
        app = AppTest.from_file(str(Path(__file__).resolve().parent.parent / 'app.py'), default_timeout=15)
        app.session_state['page'] = '곡 목록'
        app.session_state['library_artist'] = 177
        app.run()
        with patch('music_domain.catalog_ui.import_artist_page', side_effect=GeniusError('Genius 호출 재시도 한도를 초과했습니다.')), patch('music_domain.music_catalog.import_apple_page', side_effect=ServiceError('offline')):
            next(b for b in app.button if b.label in ['곡 불러오기', '이 아티스트의 다음 최대 50곡 수집']).click().run()
        self.assertFalse(app.exception)
        self.assertFalse(app.error)
        self.assertTrue(any('저장된 곡은 계속 볼 수' in info.value for info in app.info))
        self.assertEqual(app.session_state['page'], '곡 목록')

    def test_artist_exploration_shows_full_directory_without_registered_section(self):
        from music_domain.artist_directory import directory_artists
        app = AppTest.from_file(str(Path(__file__).resolve().parent.parent / "app.py"), default_timeout=15)
        app.session_state["page"] = "아티스트 탐색"
        app.run()
        self.assertFalse(app.exception)
        self.assertIn("전체 Neo Soul 아티스트 목록", [s.value for s in app.subheader])
        self.assertNotIn("전체 Neo Soul 아티스트 목록", [e.label for e in app.expander])
        self.assertTrue(any(f"검색 결과 {len(directory_artists())}명" in c.value for c in app.caption))
        self.assertFalse(any("등록된 아티스트" in c.value for c in app.caption))
        app.text_input[0].set_value("바두").run()
        self.assertFalse(app.exception)
        self.assertIn("Erykah Badu", [s.value for s in app.subheader])
        next(b for b in app.button if b.label == "아티스트의 곡 보기").click().run()
        self.assertEqual(app.session_state["library_artist"], 909)

    def test_artist_information_opens_wikipedia_inside_app(self):
        profile = {"text": "Verified original", "language": "en", "related_note": "", "source_url": "https://en.wikipedia.org/wiki/Bilal_(American_singer)",
                   "revision_id": 123, "fetched_at": "2026-10-22", "license": "CC BY-SA"}
        with patch("music_domain.artist_wikipedia_ui.artist_profile", return_value=profile), \
             patch("music_domain.artist_wikipedia_ui.korean_profile", return_value="빌랄의 위키백과 소개입니다."):
            app = AppTest.from_file(str(Path(__file__).resolve().parent.parent / "app.py"), default_timeout=15)
            app.session_state["home_artist_query"] = "Bilal"
            app.run()
            next(b for b in app.button if b.label == "아티스트 정보 · 위키백과").click().run()
            self.assertFalse(app.exception)
            self.assertTrue(any("빌랄의 위키백과 소개입니다." in m.value for m in app.markdown))

    def test_invalid_question_is_displayed_without_generation_or_spinner(self):
        for question, expected in [("ㄱㄴㄷ", "확인할 수 없습니다."), ("bcdfgh", "Unable to verify.")]:
            with self.subTest(question=question), patch("music_domain.service.ask") as generate, patch("streamlit.spinner") as spinner:
                app = self.open_conversation()
                app.chat_input[0].set_value(question).run()
                self.assertFalse(app.exception)
                generate.assert_not_called()
                spinner.assert_not_called()
                turn = app.session_state["conversations"][app.session_state["selected_song_id"]][-1]
                self.assertEqual(turn["result"]["answer"], expected)

    def test_navigation_only_uses_song_cover_on_conversation_page(self):
        from music_domain.presentation import page_style
        with patch("music_domain.presentation.page_style", wraps=page_style) as style:
            app = self.open_conversation()
            selected = app.session_state["selected_song_id"]
            self.assertIsNotNone(style.call_args.args[0])
            for destination in ["조건 탐색", "아티스트 탐색", "곡 목록"]:
                app.radio[0].set_value(destination).run()
                self.assertFalse(app.exception)
                self.assertIsNone(style.call_args.args[0])
                self.assertEqual(app.session_state["selected_song_id"], selected)
            app.radio[0].set_value("곡과 대화").run()
            self.assertEqual(style.call_args.args[0]["song_id"], selected)

    def test_english_question_uses_english_spinner(self):
        result = {"answer": "D’Angelo produced this song.", "language": "en", "sources": [],
                  "notice": "", "warnings": [], "elapsed_seconds": 0.1, "collection": None}
        with patch("music_domain.service.ask", return_value=result), patch("streamlit.spinner") as spinner:
            app = self.open_conversation()
            app.chat_input[0].set_value("Who produced this song?").run()
            self.assertFalse(app.exception)
            spinner.assert_called_once_with("Thinking...")

    def test_chat_history_is_separated_by_song(self):
        result = {"answer": "검증용 응답", "sources": [], "notice": "답변에 인용된 근거가 없습니다.",
                  "warnings": [], "elapsed_seconds": 0.1, "collection": None}
        with patch("music_domain.service.ask", return_value=result):
            app = self.open_conversation()
            self.assertFalse(app.exception)
            first = app.session_state["selected_song_id"]
            app.chat_input[0].set_value("질문").run()
            self.assertFalse(app.exception)
            self.assertEqual(len(app.session_state["conversations"][first]), 1)
            # selectbox.options는 표시 이름이므로 내부 ID 목록은 데이터셋에서 확인합니다.
            from music_domain.settings import songs
            from music_domain.curation import core_songs
            second = next(s["song_id"] for s in core_songs(songs(), Path(__file__).resolve().parent.parent) if s["song_id"] != first)
            app.selectbox[0].set_value(second).run()
            self.assertFalse(app.exception)
            self.assertEqual(app.session_state["conversations"][second], [])
            self.assertEqual(len(app.session_state["conversations"][first]), 1)

    def test_missing_key_disables_chat_without_showing_exception(self):
        from music_domain.llm import ServiceError
        with patch("music_domain.llm.connection", side_effect=ServiceError("GMS_KEY를 설정하세요.")):
            app = self.open_conversation()
            self.assertFalse(app.exception)
            self.assertTrue(app.chat_input[0].disabled)
            self.assertTrue(app.warning)

    def test_missing_index_disables_chat(self):
        with patch("music_domain.store.counts", return_value={"song_meta": 0, "music_docs": 0}):
            app = self.open_conversation()
            self.assertFalse(app.exception)
            self.assertTrue(app.chat_input[0].disabled)
            self.assertTrue(any("색인이 없습니다" in w.value for w in app.warning))

    def test_discovery_result_opens_its_song_conversation(self):
        from music_domain.settings import songs
        song = next(s for s in songs() if s["song_id"] == "genius:32491")
        matches = [{"song": song, "reason": "Method Man 피처링 확인", "quotes": ["피처링 참여자: Method Man, Redman"]}]
        with patch("music_domain.service.discover", return_value=matches):
            app = self.open_conversation()
            app.radio[0].set_value("조건 탐색").run()
            self.assertFalse(any(s.label == "곡 검색" for s in app.selectbox))
            self.assertEqual([t.label for t in app.text_input], ["탐색 조건"])
            app.text_input[0].set_value("Method Man 피처링")
            next(b for b in app.button if b.label == "곡 찾기").click().run()
            self.assertFalse(app.exception)
            next(b for b in app.button if b.label == "이 곡으로 대화하기").click().run()
            self.assertFalse(app.exception)
            self.assertEqual(app.session_state["selected_song_id"], song["song_id"])
            self.assertEqual(app.session_state["page"], "곡과 대화")
            self.assertTrue(any(s.label == "곡 검색" for s in app.selectbox))

    def test_artist_library_filters_alias_and_opens_existing_song_format(self):
        app = self.open_conversation()
        app.radio[0].set_value("아티스트 탐색").run()
        next(t for t in app.text_input if t.label == "아티스트 검색").set_value("바두").run()
        self.assertFalse(app.exception)
        self.assertIn("Erykah Badu", [h.value for h in app.subheader])
        self.assertFalse(any("D’Angelo" == h.value for h in app.subheader))
        next(b for b in app.button if b.label == "아티스트의 곡 보기").click().run()
        self.assertEqual(app.session_state["page"], "곡 목록")
        self.assertEqual(app.session_state["library_artist"], 909)
        app.selectbox[1].set_value("primary")
        app.text_input[0].set_value("On & On").run()
        self.assertFalse(app.exception)
        next(b for b in app.button if b.label == "이 곡으로 대화하기").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.session_state["page"], "곡과 대화")
        self.assertEqual(app.session_state["selected_song_id"], "genius:9220")


if __name__ == "__main__":
    unittest.main()
