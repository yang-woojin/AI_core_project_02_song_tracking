import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from music_domain.domain import index_record, normalize_song
from music_domain.pipeline import build_graph, render_answer, retrieve, release_records
from music_domain.service import discover
from music_domain.settings import config
from music_domain.store import upsert_records
from test_domain import raw_song
from test_rag_preparation import TestLLM


class AnswerTests(unittest.TestCase):
    def test_release_date_conflict_preserves_both_source_records(self):
        evidence = [
            {"number": 1, "title": "Brown Sugar", "source_type": "genius_metadata", "text": "발매일: 1995-07-03"},
            {"number": 2, "title": "Brown Sugar (D'Angelo song)", "source_type": "wikipedia", "text": "It was released in June 1995."},
            {"number": 3, "title": "Brown Sugar (album)", "source_type": "wikipedia", "text": "The album was released in July 1995."},
        ]
        result = release_records("노래의 발매일은 언제야?", evidence)
        self.assertIn("1995-07-03", result["answer"])
        self.assertIn("June 1995", result["answer"])
        self.assertNotIn("The album", result["answer"])
        self.assertEqual([s["number"] for s in result["sources"]], [1, 2])

    def test_only_cited_evidence_is_shown(self):
        evidence = [{"number": 1, "title": "one"}, {"number": 2, "title": "two"}]
        result = render_answer({"claims": [{"text": "claim", "evidence_ids": [2]}]}, evidence)
        self.assertEqual(result["sources"], [evidence[1]])
        self.assertIn("[근거 2]", result["answer"])
        self.assertNotIn("[근거 1]", result["answer"])

    def test_invalid_evidence_claim_is_not_rendered(self):
        result = render_answer({"claims": [{"text": "must not appear", "evidence_ids": [99]}]}, [{"number": 1}])
        self.assertNotIn("must not appear", result["answer"])
        self.assertEqual(result["sources"], [])
        self.assertTrue(result["notice"])

    def test_model_cannot_inject_extra_citation_number(self):
        result = render_answer({"claims": [{"text": "claim [근거 999]", "evidence_ids": [1]}]}, [{"number": 1}])
        self.assertNotIn("999", result["answer"])

    def test_unknown_answer_is_not_an_uncited_model_assertion(self):
        result = render_answer({"claims": [], "unconfirmed": "invented statement"}, [{"number": 1}])
        self.assertNotIn("invented statement", result["answer"])
        self.assertIn("확인되지 않습니다", result["answer"])

    def test_retrieval_filters_other_song_and_deduplicates(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = config()
            settings["chroma_directory"] = str(Path(tmp) / "chroma")
            settings["embedding_model"] = "test-only"
            settings["top_k"] = 3
            llm = TestLLM()
            selected = index_record(normalize_song(raw_song()))
            other = index_record(normalize_song(raw_song(song_id=2)))
            with patch("music_domain.store.ROOT", Path(tmp)):
                upsert_records(settings, llm, settings["metadata_collection"], [selected, other])
                docs = [
                    {"id": "duplicate", "document": selected["document"], "metadata": {"song_id": "genius:1", "source_type": "genius_api_document"}},
                    {"id": "relevant", "document": "Relevant document", "metadata": {"song_id": "genius:1", "source_type": "wikipedia"}},
                    {"id": "foreign", "document": "Other song document", "metadata": {"song_id": "genius:2", "source_type": "wikipedia"}},
                ]
                upsert_records(settings, llm, settings["documents_collection"], docs)
                evidence = retrieve("genius:1", "question", settings, llm)
                self.assertEqual(evidence[0]["id"], selected["id"])
                self.assertEqual({e["id"] for e in evidence}, {selected["id"], "relevant"})
                settings["top_k"] = 1
                self.assertEqual(len(retrieve("genius:1", "question", settings, llm)), 1)

    def test_langgraph_has_two_business_nodes(self):
        graph = build_graph(config(), TestLLM()).get_graph()
        self.assertEqual(set(graph.nodes), {"__start__", "retrieve", "generate", "__end__"})

    def test_discovery_rejects_fabricated_ids_and_quotes(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = config()
            settings["chroma_directory"] = str(Path(tmp) / "chroma")
            settings["embedding_model"] = "test-only"
            song = normalize_song(raw_song())
            llm = TestLLM()
            llm.chat_json = lambda *args: {"matches": [
                {"song_id": "genius:999", "quotes": ["피처링 참여자: Guest"]},
                {"song_id": song["song_id"], "quotes": ["nonexistent quote"]},
                {"song_id": song["song_id"], "quotes": ["피처링 참여자: Guest"], "reason": "Guest participation"},
            ]}
            with patch("music_domain.store.ROOT", Path(tmp)), patch("music_domain.service.songs", return_value=[song]), \
                 patch("music_domain.settings.ROOT", Path(tmp)):
                upsert_records(settings, llm, settings["metadata_collection"], [index_record(song)])
                matches = discover("Guest featuring before 2000", settings, llm=llm)
                self.assertEqual(len(matches), 1)
                self.assertEqual(matches[0]["song"]["song_id"], song["song_id"])


if __name__ == "__main__":
    unittest.main()
