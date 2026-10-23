import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from music_domain.localization import korean_description, translate_descriptions
from music_domain.llm import ServiceError


class LocalizationTests(unittest.TestCase):
    def test_translation_is_cached_and_original_is_preserved(self):
        song = {"song_id": "genius:1", "description": "An English description."}
        settings = {"chat_model": "test-only"}

        class Translator:
            calls = 0

            def chat_json(self, prompt, payload):
                self.calls += 1
                return {"translations": [{"id": "genius:1", "text_ko": "곡에 대한 한국어 설명입니다."}]}

        translator = Translator()
        with tempfile.TemporaryDirectory() as tmp, patch("music_domain.localization.ROOT", Path(tmp)):
            self.assertNotIn(song["description"], korean_description(song, settings))
            translate_descriptions([song], settings, translator, progress=None)
            translate_descriptions([song], settings, translator, progress=None)
            self.assertEqual(translator.calls, 1)
            self.assertEqual(korean_description(song, settings), "곡에 대한 한국어 설명입니다.")
            self.assertEqual(song["description"], "An English description.")

    def test_missing_translation_id_does_not_write_false_success(self):
        class Translator:
            def chat_json(self, *args):
                return {"translations": [{"id": "other-id", "text_ko": "다른 곡"}]}

        with tempfile.TemporaryDirectory() as tmp, patch("music_domain.localization.ROOT", Path(tmp)):
            with self.assertRaises(ServiceError):
                translate_descriptions([{"song_id": "genius:1", "description": "Original."}],
                                       {"chat_model": "test-only"}, Translator(), progress=None)
            self.assertEqual(list(Path(tmp).rglob("*.json")), [])


if __name__ == "__main__":
    unittest.main()
