"""GMS/OpenAI 호출 및 콘텐츠 기반 임베딩 캐시."""

import hashlib
import json
import math
import os

from .settings import ROOT, read_json, write_json


class ServiceError(RuntimeError):
    """사용자에게 그대로 표시해도 되는 안내."""


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def connection(config):
    provider = config.get("llm_provider", "gms")
    if provider == "gms":
        key = os.environ.get("GMS_KEY", "").strip()
        endpoint = os.environ.get("OPENAI_BASE_URL", "").strip() or "https://gms.ssafy.io/gmsapi/api.openai.com/v1"
        if not key:
            raise ServiceError(".env의 GMS_KEY를 설정하세요.")
    elif provider == "openai":
        key = os.environ.get("OPENAI_API_KEY", "").strip()
        endpoint = "https://api.openai.com/v1"
        if not key:
            raise ServiceError(".env의 OPENAI_API_KEY를 설정하세요.")
    else:
        raise ServiceError("llm_provider는 gms 또는 openai여야 합니다.")
    return key, endpoint.rstrip("/")


class LLM:
    def __init__(self, config):
        from openai import OpenAI
        self.config = config
        key, self.endpoint = connection(config)
        self.client = OpenAI(api_key=key, base_url=self.endpoint,
                             timeout=config.get("llm_timeout_seconds", 45), max_retries=2)

    def chat_json(self, system, payload):
        try:
            result = self.client.chat.completions.create(
                model=self.config["chat_model"], temperature=0,
                response_format={"type": "json_object"},
                messages=[{"role": "system", "content": system},
                          {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}],
                max_tokens=2500,
            )
            value = json.loads(result.choices[0].message.content or "")
            if not isinstance(value, dict):
                raise ValueError()
            return value
        except Exception:
            raise ServiceError("LLM 요청에 실패했습니다. 키·크레딧·모델 권한과 연결 상태를 확인하세요.") from None

    def embed(self, texts):
        model = self.config["embedding_model"]
        output = [None] * len(texts)
        pending = []
        for i, text in enumerate(texts):
            # UTF-8 바이트 수는 BPE 토큰 수의 보수적인 상한입니다.
            if not text.strip() or len(text.encode()) > 8000:
                raise ServiceError("임베딩 입력이 비어 있거나 안전 길이(UTF-8 8000바이트)를 넘었습니다.")
            path = ROOT / "data/embedding_cache" / (digest([self.endpoint, model, text]) + ".json")
            if path.exists():
                output[i] = read_json(path)["embedding"]
            else:
                pending.append((i, text, path))
        size = self.config["embedding_batch_size"]
        for start in range(0, len(pending), size):
            batch = pending[start:start + size]
            try:
                result = self.client.embeddings.create(model=model, input=[r[1] for r in batch])
                data = sorted(result.data, key=lambda r: r.index)
                if [r.index for r in data] != list(range(len(batch))):
                    raise ValueError()
                for (i, _, path), item in zip(batch, data):
                    vector = item.embedding
                    if not vector or not all(math.isfinite(x) for x in vector):
                        raise ValueError()
                    output[i] = vector
                    write_json(path, {"model": model, "embedding": vector})
            except Exception:
                raise ServiceError("임베딩 요청에 실패했습니다. GMS 키·크레딧·모델 권한과 연결 상태를 확인하세요.") from None
        return output
