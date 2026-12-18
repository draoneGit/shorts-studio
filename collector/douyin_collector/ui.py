"""웹 화면으로 수집기를 실행하고 진행 과정을 본다.

    python -m douyin_collector --channel msedge ui

내 PC 에서만 열리는 작은 웹 서버(127.0.0.1)를 띄우고 기본 브라우저로 화면을 연다.
추가 패키지 없이 파이썬 표준 라이브러리만 쓴다.
"""
from __future__ import annotations

import collections
import csv
import json
import mimetypes
import threading
import time
import traceback
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from . import browser, cookies, keywords, store
from .download import Archive
from .scoring import Rules, rank
from .checks import make_checker

HTML_PATH = Path(__file__).with_name("ui.html")
STAGES = ("idle", "login", "search", "select", "download", "done", "error")


class Stopped(Exception):
    """사용자가 '중지' 를 눌렀을 때."""


class App:
    def __init__(self, data: Path, out: Path, profile: Path, channel: str | None, config: Path,
                 default_keywords: list[str]):
        self.hidden = {"done": 0, "dup": 0}
        self.data, self.out, self.profile, self.channel, self.config = data, out, profile, channel, config
        self.default_keywords = default_keywords
        self.lock = threading.Lock()
        self.logs: collections.deque = collections.deque(maxlen=1000)
        self.seq = 0
        self.stage = "idle"
        self.running = False
        self.captcha = False
        self.login_event: threading.Event | None = None
        self.search = {"keyword": "", "index": 0, "total": 0, "found": 0}
        self.dl = {"accepted": 0, "want": 0, "current": ""}
        self.round = {"index": 0, "total": 0}
        self._dl_base = 0  # 앞 라운드까지 확보한 편수
        self.error = ""
        self.version = 0
        self.resume_event = threading.Event()  # set = 진행, clear = 일시정지
        self.resume_event.set()
        self.stop_requested = False
        self.translator = None
        if self.load_config().get("translate", True):
            from .translate import Translator

            self.translator = Translator(self.data / "translations.json", on_update=self._bump, log=self.log)  # 후보·다운로드 목록이 바뀔 때마다 증가 → 화면이 다시 불러옴

    # ---------- 설정 ----------
    def load_config(self) -> dict:
        if self.config.exists():
            return json.loads(self.config.read_text(encoding="utf-8"))
        return {}

    def save_settings(self, keywords: list[str] | None, top: int | None) -> None:
        cfg = self.load_config()
        if keywords:
            cfg["keywords"] = keywords
        if top:
            cfg.setdefault("rules", {})["top_n"] = top
        self.config.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def settings(self) -> dict:
        cfg = self.load_config()
        return {"keywords": keywords.effective(cfg.get("keywords")),
                "top": Rules.from_dict(cfg.get("rules", {})).top_n,
                "round_size": int(cfg.get("round_size", 6))}

    # ---------- 진행 상태 ----------
    def log(self, msg: str) -> None:
        print(msg, flush=True)
        with self.lock:
            self.seq += 1
            self.logs.append({"seq": self.seq, "t": time.strftime("%H:%M:%S"), "msg": str(msg)})

    def on_event(self, kind: str, value) -> None:
        with self.lock:
            if kind == "captcha":
                self.captcha = bool(value)
            elif kind == "keyword":
                kw, i, n = value
                self.search.update(keyword=kw, index=i, total=n, found=0)
            elif kind == "found":
                self.search["found"] = value
            elif kind == "download":
                self.dl.update(accepted=self._dl_base + value["accepted"], current=value.get("title", ""))
                self.version += 1

    def state(self, since: int) -> dict:
        with self.lock:
            return {
                "stage": self.stage, "running": self.running, "captcha": self.captcha,
                "paused": self.running and not self.resume_event.is_set(),
                "login_waiting": self.login_event is not None,
                "logged_in": self.profile.exists(),
                "search": dict(self.search), "download": dict(self.dl), "round": dict(self.round), "error": self.error,
                "version": self.version, "settings": self.settings(),
                "deleted": len(store.load_deleted(self._deleted_path)), "hidden": dict(self.hidden),
                "logs": [x for x in self.logs if x["seq"] > since], "last_seq": self.seq,
            }

    # ---------- 작업 ----------
    def start(self, action: str, keywords: list[str] | None, top: int | None,
              ids: list[str] | None = None, cookie_text: str | None = None) -> str | None:
        if action == "import_cookies" and not (cookie_text or "").strip():
            return "쿠키 파일 내용이 비어 있습니다."
        with self.lock:
            if self.running:
                return "이미 작업이 진행 중입니다."
            self.running = True
            self.error = ""
            self.stop_requested = False
            self.resume_event.set()
        if action == "download_selected" and not ids:
            with self.lock:
                self.running = False
            return "다운로드할 영상을 먼저 골라 주세요."
        if action != "import_cookies":
            self.save_settings(keywords, top)
        threading.Thread(target=self._run, args=(action, ids, cookie_text), daemon=True).start()
        return None

    def _bump(self) -> None:
        with self.lock:
            self.version += 1

    def ko(self, text: str) -> str:
        """한국어 번역 (아직 없으면 빈 문자열, 뒤에서 번역해 화면이 다시 불러옴)."""
        return self.translator.get(text) if self.translator else ""

    # ---------- 일시정지 / 다시 시작 / 중지 ----------
    def pause(self) -> None:
        if self.running and self.resume_event.is_set():
            self.resume_event.clear()
            self.log("일시정지했습니다. 지금 하던 검색어 스크롤이나 영상 하나가 끝나면 멈춥니다.")

    def resume(self) -> None:
        if not self.resume_event.is_set():
            self.resume_event.set()
            self.log("다시 시작합니다.")

    def stop(self) -> None:
        if self.running:
            self.stop_requested = True
            self.resume_event.set()
            self.log("중지 요청을 받았습니다. 지금 하던 단계가 끝나면 멈춥니다.")

    def checkpoint(self) -> None:
        """작업 중간중간 불린다. 일시정지면 풀릴 때까지 기다리고, 중지면 Stopped 를 던진다."""
        if self.stop_requested:
            raise Stopped()
        while not self.resume_event.wait(0.5):
            pass
        if self.stop_requested:
            raise Stopped()

    def _set_stage(self, stage: str) -> None:
        with self.lock:
            self.stage = stage
            self.version += 1

    def _run(self, action: str, ids: list[str] | None = None, cookie_text: str | None = None) -> None:
        try:
            if action == "login":
                self._login()
            elif action == "import_cookies":
                self._set_stage("login")
                self.log("쿠키 파일을 로그인 프로필에 넣는 중… (파일은 따로 저장하지 않습니다)")
                cookies.import_into_profile(cookie_text or "", self.profile, self.channel, self.log)
                cookie_text = None
            else:
                if not self.profile.exists():
                    self._login()
                if action == "all":
                    self._run_until_enough()
                elif action == "search":
                    self._search(self._next_rounds()[0])
                    self._select()
                elif action == "select":
                    self._select()
                elif action == "download":
                    top = self.settings()["top"]
                    with self.lock:
                        self.dl.update(accepted=0, want=top, current="")
                    self._download_round(top, set())
                elif action == "download_selected":
                    with self.lock:
                        self.dl.update(accepted=0, want=len(ids), current="")
                    self._download_round(len(ids), set(), only=ids)
            self._set_stage("done")
            self.log("작업이 끝났습니다.")
        except Stopped:
            self._set_stage("idle")
            self.log("중지했습니다. 지금까지 모은 후보와 받은 영상은 그대로 남아 있습니다.")
        except Exception as e:  # noqa: BLE001 - 화면에 오류를 보여 주기 위해
            self.log("오류: " + str(e).splitlines()[0][:300])
            print(traceback.format_exc(), flush=True)
            with self.lock:
                self.error = str(e).splitlines()[0][:300]
            self._set_stage("error")
        finally:
            with self.lock:
                self.running = False
                self.captcha = False
                self.login_event = None

    @property
    def _kw_state(self) -> Path:
        return self.data / "keyword_state.json"

    def _next_rounds(self) -> list[list[str]]:
        st = self.settings()
        return keywords.rounds(st["keywords"], st["round_size"], keywords.load_start(self._kw_state))

    def _run_until_enough(self) -> None:
        """목표 편수가 모일 때까지 검색어 묶음을 바꿔 가며 검색 → 선별 → 다운로드를 반복.

        검색어를 한 바퀴 다 돌아도 모자라면 멈추지 않고, 검색어에 꾸밈말을 붙여(简单, 快手 …)
        다음 바퀴를 계속 돈다. 꾸밈말까지 모두 써 버리거나 '중지'를 누르면 멈춘다.
        """
        st = self.settings()
        want = st["top"]
        size = st["round_size"]
        n_kw = len(st["keywords"])
        pos = keywords.load_start(self._kw_state)
        got = 0
        attempted: set[str] = set()
        with self.lock:
            self._dl_base = 0
            self.dl.update(accepted=0, want=want, current="")
        max_laps = 1 + len(keywords.LAP_SUFFIXES)
        for lap in range(max_laps):
            rounds = keywords.rounds(st["keywords"], size, pos)
            if lap:
                self.log(f"검색어를 한 바퀴 다 돌았지만 {got}/{want}편이라, 검색어를 바꿔 {lap + 1}바퀴째를 계속합니다.")
            for i, batch in enumerate(rounds, 1):
                self.checkpoint()
                kws = keywords.lap_keywords(batch, lap)
                with self.lock:
                    self.round.update(index=i, total=len(rounds), lap=lap + 1)
                self.log(f"===== {lap + 1}바퀴 라운드 {i}/{len(rounds)}: {', '.join(kws)} (확보 {got}/{want}편) =====")
                self._search(kws, max_per_keyword=60 if lap == 0 else 100)
                pos = (pos + size) % max(1, n_kw)
                keywords.save_start(self._kw_state, pos)  # 다음 실행은 이번에 검색하지 않은 검색어부터
                self._select()
                got += self._download_round(want - got, attempted, base=got)
                if got >= want:
                    self.log(f"목표 {want}편을 모두 확보했습니다.")
                    return
                self.log(f"아직 {want - got}편 모자라서 다음 검색어로 계속 찾습니다.")
        self.log(f"검색어를 {max_laps}바퀴(꾸밈말 포함) 모두 돌았지만 {got}/{want}편만 확보했습니다. "
                 "검색어를 더 넣고 다시 실행하세요.")

    def _login(self) -> None:
        self._set_stage("login")
        ev = threading.Event()
        with self.lock:
            self.login_event = ev
        browser.login(self.profile, self.channel, wait=ev.wait, log=self.log)
        with self.lock:
            self.login_event = None

    def login_done(self) -> None:
        with self.lock:
            ev = self.login_event
        if ev:
            ev.set()

    def _search(self, kws: list[str], max_per_keyword: int = 60) -> None:
        self._set_stage("search")
        try:
            found = browser.search(kws, self.profile, max_per_keyword=max_per_keyword, channel=self.channel,
                                   log=self.log, on_event=self.on_event, checkpoint=self.checkpoint)
        except Stopped as e:  # 중지해도 그때까지 찾은 영상은 저장
            self._save_found(getattr(e, "partial", []))
            raise
        collected, added = self._save_found(found)
        self.log(f"검색 완료: 이번에 {len(found)}개 확인, 새 영상 {added}개, 누적 {len(collected)}개")

    def _save_found(self, found):
        path = self.data / "collected.jsonl"
        collected = store.load_collected(path)
        added = store.merge(collected, found)
        store.save_collected(path, collected)
        return collected, added

    def ranked(self):
        collected = store.load_collected(self.data / "collected.jsonl")
        for vid in store.load_deleted(self._deleted_path):
            collected.pop(vid, None)
        # 영상 Key 관리: 이미 받았거나 제외한 영상(downloads/archive.txt)과 같은 영상, 후보끼리 겹치는 영상은 뺀다
        done = Archive(self.out / "archive.txt").ids
        videos, n_done, n_dup = store.dedupe(list(collected.values()), done)
        with self.lock:
            self.hidden = {"done": n_done, "dup": n_dup}
        cfg = self.load_config()
        manual = store.load_manual_scores(self.data / "manual_scores.csv")
        return rank(videos, Rules.from_dict(cfg.get("rules", {})), manual), manual

    def _select(self) -> None:
        self._set_stage("select")
        judged, _ = self.ranked()
        if not judged:
            raise RuntimeError("수집된 영상이 없습니다. 먼저 검색을 실행하세요.")
        store.save_candidates(self.data / "candidates.csv", judged)
        n = sum(j.passed for j in judged)
        h = self.hidden
        self.log(f"선별 완료: {len(judged)}개 중 {n}개가 70점 이상"
                 f" (이미 받은 영상 {h['done']}개, 중복 영상 {h['dup']}개는 후보에서 뺌)")

    def _download_round(self, need: int, attempted: set[str], base: int = 0,
                        only: list[str] | None = None) -> int:
        """70점 이상 후보 중 아직 시도하지 않은 것을 need 편이 모일 때까지 받는다.

        only 가 있으면 점수와 상관없이 그 영상들만 (사용자가 화면에서 고른 것) 받는다.
        """
        from .download import Archive, download, make_fetcher

        self._set_stage("download")
        cfg = self.load_config()
        judged, _ = self.ranked()
        if only is not None:
            chosen = set(only)
            targets = [j.video for j in judged if j.video.aweme_id in chosen]
            self.log(f"고른 영상 {len(targets)}편을 받습니다.")
        else:
            done = Archive(self.out / "archive.txt")  # 이미 받았거나 제외한 영상은 다시 시도하지 않음
            targets = [j.video for j in judged
                       if j.passed and j.video.aweme_id not in attempted and j.video.aweme_id not in done]
        if not targets:
            self.log("새로 받을 후보가 없습니다.")
            return 0
        checker = make_checker(cfg, self.data, self.log)
        with self.lock:
            self._dl_base = base
            if not self.dl["want"]:
                self.dl["want"] = need
        def on_event(kind, value):
            if kind == "download":
                attempted.add(value["aweme_id"])
            self.on_event(kind, value)

        self.log("로그인된 Edge 창으로 영상 페이지를 열어 내려받습니다.")
        with make_fetcher(cfg, self.profile, self.channel, self.data, log=self.log, on_event=self.on_event) as fetcher:
            n = download(targets, self.out, need, fetcher, checker=checker, log=self.log, on_event=on_event,
                         checkpoint=self.checkpoint)
        self.log(f"이번 라운드 다운로드 {n}편 → {self.out}")
        return n

    # ---------- 목록 ----------
    def candidates(self) -> list[dict]:
        judged, manual = self.ranked()
        status = {r["aweme_id"]: r for r in self.download_rows()}
        rows = []
        for j in judged:
            v = j.video
            d = status.get(v.aweme_id, {})
            rows.append({
                "id": v.aweme_id, "url": v.url, "title": v.title, "title_ko": self.ko(v.title),
                "author": v.author_name,
                "keyword": v.keyword, "duration": v.duration_s, "likes": v.digg_count,
                "collects": v.collect_count, "shares": v.share_count, "comments": v.comment_count,
                "cover": v.cover_url, "score": round(j.score, 1), "passed": j.passed,
                "parts": {k: round(x, 1) for k, x in j.parts.items()}, "reasons": j.reasons,
                "manual": manual.get(v.aweme_id, {}), "status": d.get("status", ""),
            })
        return rows

    def download_rows(self) -> list[dict]:
        path = self.out / "download_log.csv"
        if not path.exists():
            return []
        with path.open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        latest: dict[str, dict] = {}
        for r in rows:  # 같은 영상은 마지막 기록만
            latest[r.get("aweme_id", "")] = r
        out = []
        for r in reversed(list(latest.values())):
            fp = r.get("file_path") or ""
            try:
                rel = Path(fp).resolve().relative_to(self.out.resolve()).as_posix() if fp else ""
            except ValueError:
                rel = ""
            out.append(dict(r, media=rel, title_ko=self.ko(r.get("title", ""))))
        return out

    @property
    def _deleted_path(self) -> Path:
        return self.data / "deleted.json"

    def delete_candidates(self, ids: list[str]) -> int:
        """후보 목록에서 지운다. 받은 영상 파일은 건드리지 않는다."""
        with self.lock:
            deleted = store.load_deleted(self._deleted_path)
            before = len(deleted)
            deleted.update(str(i) for i in ids)
            store.save_deleted(self._deleted_path, deleted)
            self.version += 1
        n = len(deleted) - before
        self.log(f"후보 {n}편을 목록에서 삭제했습니다. 다시 검색해도 나오지 않습니다.")
        return n

    def restore_deleted(self) -> int:
        with self.lock:
            n = len(store.load_deleted(self._deleted_path))
            self._deleted_path.unlink(missing_ok=True)
            self.version += 1
        self.log(f"삭제했던 후보 {n}편을 되돌렸습니다.")
        return n

    def save_manual(self, aweme_id: str, visual: str, edit: str) -> None:
        path = self.data / "manual_scores.csv"
        scores = store.load_manual_scores(path)
        scores[aweme_id] = {"visual": visual, "edit": edit}
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["aweme_id", "visual", "edit"])
            for k, v in scores.items():
                w.writerow([k, v.get("visual", ""), v.get("edit", "")])
        with self.lock:
            self.version += 1


def make_handler(app: App):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):  # 콘솔을 요청 기록으로 채우지 않음
            pass

        def _json(self, obj, status=200):
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _body(self) -> dict:
            n = int(self.headers.get("Content-Length") or 0)
            return json.loads(self.rfile.read(n) or b"{}") if n else {}

        def do_GET(self):  # noqa: N802
            u = urlparse(self.path)
            q = parse_qs(u.query)
            try:
                if u.path == "/":
                    body = HTML_PATH.read_bytes()
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                elif u.path == "/api/state":
                    self._json(app.state(int((q.get("since") or ["0"])[0])))
                elif u.path == "/api/candidates":
                    self._json(app.candidates())
                elif u.path == "/api/downloads":
                    self._json(app.download_rows())
                elif u.path.startswith("/media/"):
                    self._media(unquote(u.path[len("/media/"):]))
                else:
                    self.send_error(HTTPStatus.NOT_FOUND)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def _media(self, rel: str):
            root = app.out.resolve()
            p = (root / rel).resolve()
            if root not in p.parents or not p.is_file():
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            size = p.stat().st_size
            start, end = 0, size - 1
            rng = self.headers.get("Range")
            if rng and rng.startswith("bytes="):
                a, _, b = rng[6:].partition("-")
                start = int(a) if a else 0
                end = min(int(b), size - 1) if b else size - 1
                self.send_response(206)
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            else:
                self.send_response(200)
            self.send_header("Content-Type", mimetypes.guess_type(p.name)[0] or "application/octet-stream")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(end - start + 1))
            self.end_headers()
            with p.open("rb") as f:
                f.seek(start)
                left = end - start + 1
                while left > 0:
                    chunk = f.read(min(1 << 20, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)

        def do_POST(self):  # noqa: N802
            u = urlparse(self.path)
            b = self._body()
            if u.path == "/api/run":
                kws = [k.strip() for k in b.get("keywords") or [] if k.strip()]
                top = int(b["top"]) if str(b.get("top") or "").isdigit() else None
                ids = [str(x) for x in b.get("ids") or []]
                err = app.start(b.get("action", "all"), kws or None, top, ids or None)
                self._json({"ok": err is None, "error": err})
            elif u.path in ("/api/pause", "/api/resume", "/api/stop"):
                getattr(app, u.path.rsplit("/", 1)[1])()
                self._json({"ok": True})
            elif u.path == "/api/cookies":
                err = app.start("import_cookies", None, None, cookie_text=str(b.get("text") or ""))
                self._json({"ok": err is None, "error": err})
            elif u.path == "/api/delete":
                n = app.delete_candidates([str(x) for x in b.get("ids") or []])
                self._json({"ok": True, "deleted": n})
            elif u.path == "/api/restore_deleted":
                self._json({"ok": True, "restored": app.restore_deleted()})
            elif u.path == "/api/login_done":
                app.login_done()
                self._json({"ok": True})
            elif u.path == "/api/manual":
                app.save_manual(str(b["id"]), str(b.get("visual", "")), str(b.get("edit", "")))
                self._json({"ok": True})
            else:
                self.send_error(HTTPStatus.NOT_FOUND)

    return Handler


def serve(app: App, port: int = 8765, open_browser: bool = True) -> None:
    for p in (port, *range(port + 1, port + 20), 0):
        try:
            httpd = ThreadingHTTPServer(("127.0.0.1", p), make_handler(app))
            break
        except OSError:
            continue
    url = f"http://127.0.0.1:{httpd.server_address[1]}/"
    print(f"웹 화면: {url}  (이 창을 닫으면 수집기도 꺼집니다)", flush=True)
    if open_browser:
        webbrowser.open(url)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
