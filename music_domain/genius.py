"""캐시, 호출 간격, 제한된 재시도를 적용하는 읽기 전용 API 클라이언트."""

import hashlib
import json
import os
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


class GeniusError(RuntimeError):
    pass


class GeniusClient:
    def __init__(self, config, cache_dir=Path("data/raw/api")):
        self.token = os.environ.get("GENIUS_ACCESS_TOKEN", "").strip()
        if not self.token:
            raise GeniusError(".env에 GENIUS_ACCESS_TOKEN을 설정하세요.")
        self.config = config
        self.cache_dir = Path(cache_dir)
        self.last_request = 0.0

    def get(self, endpoint, **params):
        query = urlencode(sorted(params.items()))
        url = f"https://api.genius.com/{endpoint.lstrip('/')}"
        if query:
            url += "?" + query
        key = hashlib.sha256(url.encode()).hexdigest()
        cache = self.cache_dir / f"{key}.json"
        if cache.exists():
            return json.loads(cache.read_text(encoding="utf-8"))["response"]
        for attempt in range(self.config["max_retries"] + 1):
            wait = self.config["request_interval_seconds"] - (time.monotonic() - self.last_request)
            if wait > 0:
                time.sleep(wait)
            request = Request(url, headers={
                "Authorization": f"Bearer {self.token}",
                "User-Agent": self.config["user_agent"],
                "Accept": "application/json",
            })
            self.last_request = time.monotonic()
            try:
                with urlopen(request, timeout=self.config["request_timeout_seconds"]) as response:
                    data = json.load(response)
                if not isinstance(data.get("response"), dict):
                    raise GeniusError("Genius 응답 형식이 예상과 다릅니다.")
                self.cache_dir.mkdir(parents=True, exist_ok=True)
                temporary = cache.with_suffix(".tmp")
                temporary.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
                temporary.replace(cache)
                return data["response"]
            except HTTPError as error:
                if error.code in (401, 403):
                    raise GeniusError("Genius 인증 또는 접근 권한을 확인하세요.") from None
                if error.code != 429 and error.code < 500:
                    raise GeniusError(f"Genius 요청 실패(HTTP {error.code}).") from None
                retry_after = error.headers.get("Retry-After", "") if error.headers else ""
                delay = float(retry_after) if retry_after.isdigit() else 2 ** attempt
            except (URLError, TimeoutError, OSError):
                delay = 2 ** attempt
            except (ValueError, KeyError):
                raise GeniusError("Genius 응답을 해석하지 못했습니다.") from None
            if attempt < self.config["max_retries"]:
                time.sleep(min(delay, 60))
        raise GeniusError("Genius 호출 재시도 한도를 초과했습니다. 잠시 후 다시 실행하세요.")

    def artist_songs(self, artist_id):
        page = 1
        visited = set()
        while page is not None:
            if page in visited:
                raise GeniusError("곡 목록의 페이지 번호가 반복되어 수집을 중단했습니다.")
            visited.add(page)
            response = self.get(f"artists/{artist_id}/songs", per_page=50, page=page, sort="title")
            yield from response["songs"]
            page = response.get("next_page")
