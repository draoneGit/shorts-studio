"""선별된 영상을 내려받는다.

기본은 '브라우저 방식'이다. 로그인된 Edge 창에서 영상 페이지를 열면 도우인 자바스크립트가
서명이 붙은 상세 정보(/aweme/v1/web/aweme/detail/)를 직접 받아 오는데, 거기서 영상 주소를
읽어 같은 브라우저 세션으로 내려받는다.

yt-dlp 는 이 상세 정보를 서명 없이 요청해서, 도우인이 빈 응답을 주면
"Fresh cookies are needed"(쿠키 만료) 오류를 낸다. 다시 로그인해도 해결되지 않아서
yt-dlp 는 설정(config.json 의 "downloader": "ytdlp")으로만 쓰는 예비 방식으로 남겨 둔다.

checker 가 있으면 받은 영상을 바로 검사해서, 영상 중간에 사람이 나오거나 화면 중앙에 중국어 자막이
있는 영상은 downloads/_rejected/ 로 옮기고 다음 후보를 받는다. 통과한 영상이 want 편이 될 때까지 계속한다.
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import random
import re
import shutil
import time
from pathlib import Path

from .parse import Video

LOG_FIELDS = ["downloaded_at", "aweme_id", "url", "author_name", "title", "keyword",
              "file_path", "status", "detail"]
DETAIL_API = "/aweme/v1/web/aweme/detail/"


def _safe(s: str, limit: int = 40) -> str:
    s = re.sub(r'[\\/:*?"<>|\r\n\t  ]+', "_", s or "").strip(" ._")
    return (s or "unknown")[:limit]


def _move_rejected(fp: Path, out: Path) -> Path:
    dest_dir = out / "_rejected"
    dest_dir.mkdir(parents=True, exist_ok=True)
    for p in fp.parent.glob(fp.stem + ".*"):  # 영상 + .info.json
        shutil.move(str(p), str(dest_dir / p.name))
    return dest_dir / fp.name


class Archive:
    """이미 받았거나 제외한 영상 ID. 예전 yt-dlp archive.txt 와 같은 형식("douyin <id>")."""

    def __init__(self, path: Path):
        self.path = path
        self.ids: set[str] = set()
        if path.exists():
            for line in path.read_text(encoding="utf-8").split("\n"):
                parts = line.split()
                if len(parts) == 2:
                    self.ids.add(parts[1])

    def __contains__(self, vid: str) -> bool:
        return vid in self.ids

    def add(self, vid: str) -> None:
        if vid not in self.ids:
            self.ids.add(vid)
            with self.path.open("a", encoding="utf-8") as f:
                f.write(f"douyin {vid}\n")


# ---------------- 받아 오는 방법 ----------------

def video_urls_from_detail(detail: dict) -> list[str]:
    """상세 정보에서 영상 주소 후보를 화질 높은 순으로."""
    video = (detail or {}).get("video") or {}
    urls: list[str] = []
    for br in sorted(video.get("bit_rate") or [], key=lambda b: b.get("bit_rate") or 0, reverse=True):
        urls += ((br.get("play_addr") or {}).get("url_list") or [])
    urls += ((video.get("play_addr") or {}).get("url_list") or [])
    urls += ((video.get("download_addr") or {}).get("url_list") or [])  # 워터마크가 있을 수 있어 맨 뒤
    out, seen = [], set()
    for u in urls:
        if u.startswith("//"):
            u = "https:" + u
        if u.startswith("http") and u not in seen:
            seen.add(u)
            out.append(u)
    return out


class BrowserFetcher:
    """로그인된 브라우저 프로필로 영상 페이지를 열어 영상 주소를 얻고 내려받는다."""

    def __init__(self, profile: Path, channel: str | None = None, headless: bool = False,
                 sleep: float = 3.0, log=print, on_event=None):
        self.profile, self.channel, self.headless = profile, channel, headless
        self.sleep, self.log, self.on_event = sleep, log, on_event

    def __enter__(self):
        from playwright.sync_api import sync_playwright

        from . import browser

        self._browser_mod = browser
        self._pw = sync_playwright().start()
        self.ctx = browser._launch(self._pw, self.profile, self.headless, self.channel)
        self.page = self.ctx.pages[0] if self.ctx.pages else self.ctx.new_page()
        return self

    def __exit__(self, *exc):
        try:
            self.ctx.close()
        finally:
            self._pw.stop()
        return False

    def _find_urls(self, v: Video) -> tuple[list[str], dict]:
        captured: dict = {}

        def on_response(resp):
            if DETAIL_API in resp.url and "detail" not in captured:
                try:
                    d = resp.json().get("aweme_detail")
                except Exception:  # noqa: BLE001
                    return
                if d:
                    captured["detail"] = d

        page = self.page
        page.on("response", on_response)
        try:
            page.goto(v.url, wait_until="domcontentloaded", timeout=60000)
            for _ in range(30):  # 최대 약 15초
                if "detail" in captured:
                    break
                page.wait_for_timeout(500)
            if "detail" not in captured:
                self._browser_mod._wait_captcha(page, self.headless, self.log, on_event=self.on_event)
                page.wait_for_timeout(2000)
        finally:
            page.remove_listener("response", on_response)

        detail = captured.get("detail") or {}
        urls = video_urls_from_detail(detail)
        # 예비: 페이지에서 재생 중인 <video> 주소
        try:
            srcs = page.eval_on_selector_all(
                "video source, video", "els => els.map(e => e.getAttribute('src') || e.currentSrc).filter(Boolean)")
        except Exception:  # noqa: BLE001
            srcs = []
        for s in srcs:
            if s.startswith("//"):
                s = "https:" + s
            if s.startswith("http") and s not in urls:
                urls.append(s)
        return urls, detail

    def fetch(self, v: Video, out: Path) -> Path:
        urls, detail = self._find_urls(v)
        if not urls:
            raise RuntimeError("영상 페이지에서 영상 주소를 찾지 못했습니다 (로그인이 풀렸거나 인증이 필요할 수 있음)")
        author = (detail.get("author") or {}).get("nickname") or v.author_name
        dest = out / f"{_safe(author)}_{v.aweme_id}.mp4"
        last = ""
        for u in urls:
            try:
                r = self.ctx.request.get(u, headers={"Referer": "https://www.douyin.com/"}, timeout=180000)
            except Exception as e:  # noqa: BLE001
                last = str(e).splitlines()[0][:120]
                continue
            body = r.body() if r.ok else b""
            if len(body) > 20000 and b"ftyp" in body[:64]:
                dest.write_bytes(body)
                info = detail or {"aweme_id": v.aweme_id, "desc": v.title, "author": {"nickname": v.author_name}}
                dest.with_suffix(".info.json").write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
                time.sleep(random.uniform(self.sleep, self.sleep * 2))
                return dest
            last = f"HTTP {r.status}, {len(body)} bytes"
        raise RuntimeError(f"영상 파일을 받지 못했습니다 ({last})")


class YtDlpFetcher:
    """예비 방식. 도우인이 서명 없는 요청을 막으면 '쿠키 만료' 오류가 난다."""

    def __init__(self, cookiefile: Path | None, sleep: float = 3.0):
        self.cookiefile, self.sleep = cookiefile, sleep

    def __enter__(self):
        try:
            import yt_dlp
        except ImportError as e:
            raise SystemExit("yt-dlp 가 필요합니다:  python -m pip install -U yt-dlp") from e
        self._yt = yt_dlp
        return self

    def __exit__(self, *exc):
        return False

    def fetch(self, v: Video, out: Path) -> Path:
        opts = {
            "outtmpl": str(out / "%(uploader|unknown).40B_%(id)s.%(ext)s"),
            "writeinfojson": True, "noplaylist": True, "retries": 3,
            "sleep_interval": self.sleep, "max_sleep_interval": self.sleep * 2,
            "format": "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/b", "merge_output_format": "mp4",
            "quiet": True, "no_warnings": True,
        }
        if self.cookiefile:
            opts["cookiefile"] = str(self.cookiefile)
        with self._yt.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(v.url, download=True)
        files = [d.get("filepath") for d in (info or {}).get("requested_downloads") or [] if d.get("filepath")]
        if not files:
            raise RuntimeError("yt-dlp 가 파일을 만들지 않았습니다")
        return Path(files[0])


# ---------------- 공통 반복 ----------------

REJECT_LABELS = {"person": "영상 중간에 사람", "center_subtitle": "화면 중앙 중국어 자막",
                 "multi_subtitle": "위·아래 여러 곳 중국어 자막"}


def download(videos: list[Video], out: Path, want: int, fetcher, checker=None,
             log=print, on_event=None, checkpoint=None) -> int:
    """fetcher.fetch(video, out) 로 하나씩 받는다. on_event('download', row) 로 결과를 알린다."""
    out.mkdir(parents=True, exist_ok=True)
    archive = Archive(out / "archive.txt")
    log_path = out / "download_log.csv"
    new_log = not log_path.exists()
    ok = rejected = 0
    with log_path.open("a", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=LOG_FIELDS)
        if new_log:
            w.writeheader()
        for i, v in enumerate(videos, 1):
            if ok >= want:
                break
            if checkpoint:
                checkpoint()
            row = {"downloaded_at": dt.datetime.now().isoformat(timespec="seconds"),
                   "aweme_id": v.aweme_id, "url": v.url, "author_name": v.author_name,
                   "title": v.title[:200], "keyword": v.keyword}
            if v.aweme_id in archive:
                row["status"] = "skipped_already_downloaded"
                log(f"[후보 {i}/{len(videos)}] 이미 받았거나 제외했던 영상 → 건너뜀  {v.title[:30]}")
            else:
                log(f"[후보 {i}/{len(videos)} · 확보 {ok}/{want}] {v.url}  {v.title[:40]}")
                try:
                    fp = fetcher.fetch(v, out)
                    archive.add(v.aweme_id)
                    found, detail, *rest = checker.check(fp) if checker else (False, "")
                    kind = (rest[0] if rest else "") or "center_subtitle"
                    row["detail"] = detail
                    if found:
                        moved = _move_rejected(fp, out)
                        row.update(file_path=str(moved), status="rejected_" + kind)
                        rejected += 1
                        log(f"   제외 ({REJECT_LABELS.get(kind, kind)}): {detail}")
                    else:
                        row.update(file_path=str(fp), status="ok")
                        ok += 1
                        log(f"   저장: {fp}")
                except Exception as e:  # noqa: BLE001 - 한 영상 실패가 전체를 멈추지 않게
                    msg = str(e).splitlines()[0][:200]
                    row["status"] = f"failed: {msg}"
                    log(f"   실패: {msg}")
            w.writerow(row)
            f.flush()
            if on_event:
                on_event("download", dict(row, accepted=ok, want=want))
    if ok < want:
        log(f"후보가 모자라 {ok}편만 확보했습니다 (사람·자막 검사로 제외 {rejected}편).")
    elif rejected:
        log(f"사람·자막 검사로 {rejected}편 제외 → {out / '_rejected'}")
    return ok


def make_fetcher(cfg: dict, profile: Path, channel: str | None, data: Path, log=print, on_event=None,
                 sleep: float = 3.0):
    if cfg.get("downloader") == "ytdlp":
        from . import browser

        cookiefile = browser.export_cookies(profile, data / "cookies.txt", channel)
        return YtDlpFetcher(cookiefile, sleep)
    return BrowserFetcher(profile, channel, sleep=sleep, log=log, on_event=on_event)
