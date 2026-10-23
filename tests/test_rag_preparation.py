import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from music_domain.domain import normalize_song, index_record
from music_domain.documents import chunks, prepare_documents, search_queries
from music_domain.llm import LLM, ServiceError, connection
from music_domain.settings import config
from music_domain.store import index_metadata
from test_domain import raw_song


class TestLLM:
    """외부 API를 호출하지 않는 테스트 전용 구현. 실제 데이터에 사용하지 않습니다."""
    endpoint = "https://test.invalid/v1"

    def __init__(self):
        self.chat_calls = 0

    def embed(self, texts):
        return [[0.1, 0.2, 0.3] for _ in texts]

    def chat_json(self, system, payload):
        self.chat_calls += 1
        if "candidates" in payload:
            return {"selected_ids": [payload["candidates"][0]["id"]], "reason": "test"}
        return {"queries": []}


class TestSource:
    def __init__(self):
        self.searches = 0
        self.downloads = 0

    def search(self, query):
        self.searches += 1
        return [{"id": "wikipedia:en:1", "title": "Test", "summary": "summary",
                 "language": "en", "page_id": 1, "search_query": query}]

    def document(self, candidate):
        self.downloads += 1
        return {"document_id": candidate["id"], "title": "Test", "text": "Long test document. " * 100,
                "source_url": "https://en.wikipedia.org/wiki/Test", "source_type": "wikipedia",
                "search_query": candidate["search_query"], "license": "test-only", "language": "en"}


class PreparationTests(unittest.TestCase):
    def test_gms_key_never_falls_back_to_genius_or_openai_key(self):
        with patch.dict(os.environ, {"GENIUS_ACCESS_TOKEN": "not-llm", "OPENAI_API_KEY": "not-gms"}, clear=True):
            with self.assertRaises(ServiceError):
                connection({"llm_provider": "gms"})
        with patch.dict(os.environ, {"GMS_KEY": "test-only"}, clear=True):
            key, url = connection({"llm_provider": "gms"})
            self.assertEqual(key, "test-only")
            self.assertEqual(url, "https://gms.ssafy.io/gmsapi/api.openai.com/v1")

    def test_embedding_cache_reorders_response_and_reuses_vectors(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = SimpleNamespace(embeddings=SimpleNamespace(create=lambda **kw: SimpleNamespace(data=[
                SimpleNamespace(index=1, embedding=[0.3, 0.4]),
                SimpleNamespace(index=0, embedding=[0.1, 0.2]),
            ])))
            instance = object.__new__(LLM)
            instance.endpoint = "https://test.invalid/v1"
            instance.config = {"embedding_model": "test", "embedding_batch_size": 2}
            instance.client = fake
            with patch("music_domain.llm.ROOT", Path(tmp)):
                self.assertEqual(instance.embed(["first", "second"]), [[0.1, 0.2], [0.3, 0.4]])
                instance.client = None  # 캐시 재사용 때 네트워크를 호출하면 실패
                self.assertEqual(instance.embed(["second", "first"]), [[0.3, 0.4], [0.1, 0.2]])

    def test_query_always_includes_selected_song(self):
        song = normalize_song(raw_song())
        result = search_queries(song, "question", TestLLM(), config())
        self.assertIn(song["title"], result[0])
        self.assertIn(song["primary_artists"][0]["name"], result[0])

    def test_actual_chroma_upsert_reindex_and_document_matching(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            settings = config()
            settings["chroma_directory"] = str(root / "chroma")
            settings["embedding_model"] = "test-only"
            row = index_record(normalize_song(raw_song()))
            path = root / "data/processed/song_meta.jsonl"
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps(row) + "\n", encoding="utf-8")
            with patch("music_domain.store.ROOT", root):
                first = index_metadata(settings, TestLLM(), progress=None)
                second = index_metadata(settings, TestLLM(), progress=None)
            self.assertEqual(first, second)
            self.assertEqual(second["collection_count"], 1)
            self.assertTrue(second["verified"])

    def test_pipeline_cache_rechunk_and_cross_song_isolation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            settings = config()
            settings["chroma_directory"] = str(root / "chroma")
            settings["embedding_model"] = "test-only"
            settings["chunk_size"], settings["chunk_overlap"] = 200, 20
            song = normalize_song(raw_song())
            llm, source = TestLLM(), TestSource()
            with patch("music_domain.documents.ROOT", root), patch("music_domain.store.ROOT", root):
                first = prepare_documents(song, "question", settings, llm, source=source)
                second = prepare_documents(song, "question", settings, llm, source=source)
                self.assertTrue(second["cache_hit"])
                self.assertEqual(source.searches, 1)
                self.assertEqual(source.downloads, 1)
                self.assertEqual(llm.chat_calls, 2)  # 검색어 1회 + 선별 1회
                self.assertEqual(first["chunk_ids"], second["chunk_ids"])
                settings["chunk_size"] = 1000
                third = prepare_documents(song, "question", settings, llm, source=source)
                self.assertLess(third["chunk_count"], first["chunk_count"])
                other = prepare_documents(normalize_song(raw_song(song_id=2)), "question", settings, llm, source=source)
                self.assertFalse(set(other["chunk_ids"]) & set(third["chunk_ids"]))
                from music_domain.store import collection
                with collection(settings, llm, settings["documents_collection"]) as stored:
                    self.assertEqual(stored.count(), third["chunk_count"] + other["chunk_count"])
            self.assertTrue(any(d.get("is_self") for d in first["documents"]))


if __name__ == "__main__":
    unittest.main()
