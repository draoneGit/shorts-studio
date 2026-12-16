"""중국어 제목·설명을 한국어로 번역한다.

API 키가 필요 없는 구글 번역 웹 주소(translate.googleapis.com, client=gtx)를 쓴다.
공식 API 가 아니라서 너무 자주 부르면 잠시 막힐 수 있다. 그래서
- 한 번 번역한 문장은 data/translations.json 에 저장해 두고 다시 묻지 않는다.
- 여러 문장을 줄바꿈으로 묶어 한 번에 보낸다.
- 실패하면 원문만 보여 주고 다음에 다시 시도한다.
config.json 에 "translate": false 로 끌 수 있다.
"""
from __future__ import annotations

import json
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

ENDPOINT = "https://translate.googleapis.com/translate_a/single"
MAX_CHARS = 1800  # 한 번에 보낼 글자 수 (주소 길이 제한 때문에)


def _clean(s: str) -> str:
    return " ".join((s or "").split())


def google_translate(lines: list[str], timeout: float = 20) -> list[str]:
    """줄 단위로 번역. 돌려받은 줄 수가 다르면 오류."""
    q = "\n".join(lines)
    url = ENDPOINT + "?" + urllib.parse.urlencode({"client": "gtx", "sl": "auto", "tl": "ko", "dt": "t", "q": q})
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = json.loads(r.read().decode("utf-8"))
    text = "".join(seg[0] for seg in data[0] if seg and seg[0])
    out = text.split("\n")
    if len(out) != len(lines):
        raise ValueError(f"번역 줄 수가 다름 ({len(out)} != {len(lines)})")
    return [o.strip() for o in out]


class Translator:
    """백그라운드에서 번역해 캐시에 채운다. get() 은 기다리지 않고 있는 것만 돌려준다."""

    def __init__(self, cache_path: Path, backend=google_translate, on_update=None, log=print):
        self.path = cache_path
        self.backend = backend
        self.on_update = on_update
        self.log = log
        self.lock = threading.Lock()
        self.cache: dict[str, str] = {}
        self.pending: list[str] = []
        self.failed_at = 0.0
        self.worker: threading.Thread | None = None
        if cache_path.exists():
            try:
                self.cache = json.loads(cache_path.read_text(encoding="utf-8"))
            except ValueError:
                self.cache = {}

    def get(self, text: str) -> str:
        key = _clean(text)
        if not key:
            return ""
        with self.lock:
            if key in self.cache:
                return self.cache[key]
            if key not in self.pending:
                self.pending.append(key)
            self._kick()
        return ""

    def _kick(self) -> None:
        if (self.worker is None or not self.worker.is_alive()) and time.time() - self.failed_at > 60:
            self.worker = threading.Thread(target=self._work, daemon=True)
            self.worker.start()

    def _work(self) -> None:
        while True:
            with self.lock:
                batch, size = [], 0
                while self.pending and size + len(self.pending[0]) < MAX_CHARS:
                    t = self.pending.pop(0)
                    batch.append(t)
                    size += len(t) + 1
                if not batch and self.pending:  # 아주 긴 문장 하나
                    batch = [self.pending.pop(0)[:MAX_CHARS]]
            if not batch:
                return
            try:
                result = self.backend(batch)
            except Exception as e:  # noqa: BLE001 - 번역 실패가 수집을 멈추지 않게
                with self.lock:
                    self.pending = batch + self.pending
                    self.failed_at = time.time()
                self.log(f"[번역] 실패, 1분 뒤 다시 시도: {str(e).splitlines()[0][:120]}")
                return
            with self.lock:
                self.cache.update(zip(batch, result))
                self._save()
            if self.on_update:
                self.on_update()
            time.sleep(0.5)

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.cache, ensure_ascii=True), encoding="utf-8")
        tmp.replace(self.path)
