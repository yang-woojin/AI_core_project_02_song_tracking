"""루트 기준 경로와 비밀 값 로드. 값 자체를 로그에 출력하지 않습니다."""

import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_environment():
    path = ROOT / ".env"
    if path.exists():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def config():
    load_environment()
    value = read_json(ROOT / "config.json")
    if not 0 <= value["chunk_overlap"] < value["chunk_size"]:
        raise ValueError("청크 중복 길이는 0 이상, 청크 크기 미만이어야 합니다.")
    if value["top_k"] < 1 or value["embedding_batch_size"] < 1:
        raise ValueError("Top-k와 임베딩 배치 크기는 1 이상이어야 합니다.")
    return value


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)


def songs():
    path = ROOT / "data/processed/songs.json"
    if not path.exists():
        raise ValueError("먼저 Genius 곡 수집을 실행하세요.")
    return read_json(path)
