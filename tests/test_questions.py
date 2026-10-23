import unittest
from unittest.mock import patch

from music_domain.questions import basic_question_valid, question_language, meaningful_question
from music_domain.service import ask
from music_domain.pipeline import build_graph, render_answer, release_records
from music_domain.settings import config


class QuestionTests(unittest.TestCase):
    def test_jamo_keyboard_fragments_and_symbols_are_rejected(self):
        for text in ["ㄱㄴㄷ", "ㅋㅋㅋㅋ", "ㅏㅓㅗ", "ᆨᆫ", "bcdfgh", "wh prdcd ths sng", "zzzzz", "????", "12345", ""]:
            with self.subTest(text=text):
                self.assertFalse(basic_question_valid(text))

    def test_short_words_music_acronyms_and_mixed_questions_are_allowed(self):
        for text in ["프로듀서?", "왜?", "album?", "why", "Who produced Brown Sugar?", "BPM?", "R&B", "DJ", "D’Angelo", "Brown Sugar의 프로듀서는?", "Who is 디안젤로?"]:
            with self.subTest(text=text):
                self.assertTrue(basic_question_valid(text))
        self.assertEqual(question_language("Brown Sugar의 프로듀서는?"), "ko")
        self.assertEqual(question_language("Who is 디안젤로?"), "en")

    def test_invalid_inputs_do_not_call_llm_or_database(self):
        with patch("music_domain.service.LLM", side_effect=AssertionError("LLM must not run")), patch("music_domain.service.counts") as db:
            self.assertEqual(ask("unused", "ㄱㄴㄷ", {})["answer"], "확인할 수 없습니다.")
            self.assertEqual(ask("unused", "bcdfgh", {})["answer"], "Unable to verify.")
            db.assert_not_called()

    def test_semantic_gibberish_is_rejected_before_search(self):
        class Classifier:
            def chat_json(self, *args):
                return {"valid": False}

        song = {"title": "Brown Sugar", "primary_artists": []}
        with patch("music_domain.service.song_by_id", return_value=song), patch("music_domain.service.counts") as db, patch("music_domain.service.prepare_documents") as collect:
            result = ask("unused", "asdfghjkl", {}, llm=Classifier())
            self.assertEqual(result["answer"], "Unable to verify.")
            db.assert_not_called()
            collect.assert_not_called()

    def test_english_question_sets_generation_language_and_citations(self):
        class Generator:
            def chat_json(self, system, payload):
                self.payload = payload
                return {"claims": [{"text": "D’Angelo produced the song.", "evidence_ids": [1]}], "unconfirmed": ""}

        llm = Generator()
        evidence = [{"number": 1, "title": "Brown Sugar", "source_type": "genius_metadata", "text": "Producer: D’Angelo"}]
        with patch("music_domain.pipeline.retrieve", return_value=evidence):
            result = build_graph(config(), llm).invoke({"song_id": "genius:32841", "question": "Who produced this song?"})
        self.assertEqual(llm.payload["response_language"], "en")
        self.assertIn("[Evidence 1]", result["answer"])
        self.assertNotIn("[근거", result["answer"])

    def test_english_unknown_and_release_date_notices(self):
        result = render_answer({"claims": [], "unconfirmed": "unknown"}, [], "en")
        self.assertIn("cannot be verified", result["answer"])
        self.assertEqual(result["notice"], "No sources were cited in this answer.")
        evidence = [{"number": 1, "title": "Brown Sugar", "source_type": "genius_metadata", "text": "발매일: 1995-07-03"}]
        result = release_records("When was this song released?", evidence, "en")
        self.assertIn("Genius song metadata", result["answer"])
        self.assertNotIn("근거", result["answer"])


if __name__ == "__main__":
    unittest.main()
