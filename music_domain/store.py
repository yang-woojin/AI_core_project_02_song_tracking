"""명시적 임베딩을 사용하는 두 Chroma 컬렉션."""

from contextlib import contextmanager

from .llm import ServiceError, digest
from .settings import ROOT, read_json, write_json


def database(config):
    import chromadb
    from chromadb.config import Settings
    return chromadb.PersistentClient(path=str(ROOT / config["chroma_directory"]),
                                    settings=Settings(anonymized_telemetry=False))


@contextmanager
def collection(config, llm, name):
    identity = {"embedding_model": config["embedding_model"], "embedding_endpoint": llm.endpoint}
    with database(config) as db:
        result = db.get_or_create_collection(name, embedding_function=None, metadata=identity)
        meta = result.metadata or {}
        if any(meta.get(k) != v for k, v in identity.items()):
            raise ServiceError("컬렉션의 임베딩 모델/호출 주소가 다릅니다. 새 컬렉션명을 설정하세요.")
        yield result


def upsert_records(config, llm, name, records, progress=None):
    size = config["embedding_batch_size"]
    with collection(config, llm, name) as result:
        for start in range(0, len(records), size):
            batch = records[start:start + size]
            vectors = llm.embed([r["document"] for r in batch])
            result.upsert(ids=[r["id"] for r in batch], documents=[r["document"] for r in batch],
                          metadatas=[r["metadata"] for r in batch], embeddings=vectors)
            if progress:
                progress(f"색인 {min(start + size, len(records))}/{len(records)}")
        return result.count()


def index_metadata(config, llm, progress=print):
    path = ROOT / "data/processed/song_meta.jsonl"
    if not path.exists():
        raise ServiceError("곡 데이터가 없습니다. 먼저 collect 명령을 실행하세요.")
    import json
    records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not records or any(not r["metadata"].get("source_url") for r in records):
        raise ServiceError("색인할 곡이 없거나 출처가 누락되었습니다.")
    count = upsert_records(config, llm, config["metadata_collection"], records, progress)
    with collection(config, llm, config["metadata_collection"]) as result:
        stored = result.get(ids=[r["id"] for r in records], include=["documents", "metadatas"])
    got = dict(zip(stored["ids"], stored["documents"]))
    if any(got.get(r["id"]) != r["document"] for r in records):
        raise ServiceError("색인된 문서와 입력 문서가 일치하지 않습니다.")
    report = {"collection": config["metadata_collection"], "input_count": len(records),
              "matched_count": len(got), "collection_count": count,
              "input_fingerprint": digest(records), "embedding_model": config["embedding_model"],
              "verified": True}
    write_json(ROOT / "data/processed/index_report.json", report)
    return report


def counts(config):
    with database(config) as db:
        found = {c.name: c.count() for c in db.list_collections()}
    return {name: found.get(name, 0) for name in
            [config["metadata_collection"], config["documents_collection"]]}
