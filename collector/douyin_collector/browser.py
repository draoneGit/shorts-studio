"""Playwright 로 실제 브라우저를 띄워 도우인 검색 결과를 모은다.

- 로그인 정보는 프로필 폴더에 남아서 한 번만 로그인하면 된다.
- 페이지가 받는 검색 API 응답을 가로채 읽으므로 서명 생성을 직접 하지 않는다.
- 사람이 보는 속도에 가깝게 천천히 스크롤한다 (차단 방지).
"""
from __future__ import annotations

import json
import random
import time
from pathlib import Path
from urllib.parse import quote

from .parse import Video, is_search_api, videos_from_response

HOME = "https://www.douyin.com/"


def _launch(pw, profile: Path, headless: bool, channel: str | None):
    profile.mkdir(parents=True, exist_ok=True)
    kwargs = dict(
        user_data_dir=str(profile),
        headless=headless,
        viewport={"width": 1280, "height": 900},
        locale="zh-CN",
        timezone_id="Asia/Shanghai",
    )
    if channel:
        kwargs["channel"] = channel  # 예: "msedge", "chrome" (PC 에 설치된 브라우저 사용)
    return pw.chromium.launch_persistent_context(**kwargs)


def login(profile: Path, channel: str | None = None, wait=None, log=print) -> None:
    """도우인 로그인 창을 연다. wait 는 로그인이 끝날 때까지 막는 함수 (기본: 터미널 Enter)."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        ctx = _launch(pw, profile, headless=False, channel=channel)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(HOME)
        log("브라우저 창에서 도우인에 로그인하세요 (QR 코드를 도우인 앱으로 스캔).")
        if wait is None:
            input("로그인이 끝나면 여기서 Enter 를 누르세요... ")
        else:
            wait()
        ctx.close()
    log(f"로그인 정보 저장됨: {profile}")


CAPTCHA_SELECTORS = ("#captcha_container", ".captcha_verify_container", "iframe[src*='captcha']",
                     "iframe[src*='verify']")


def _captcha_visible(page) -> bool:
    """캡차가 '실제로 화면에 보일 때만' True.

    도우인 페이지에는 숨겨진 캡차 틀이 늘 들어 있어서, 요소가 있는지만 보면 잘못 감지한다.
    """
    for sel in CAPTCHA_SELECTORS:
        try:
            for el in page.query_selector_all(sel):
                if not el.is_visible():
                    continue
                box = el.bounding_box()
                if box and box["width"] >= 150 and box["height"] >= 150:
                    return True
        except Exception:  # noqa: BLE001 - 페이지 이동 중 등
            continue
    return False


def _wait_captcha(page, headless: bool, log, timeout_s: int = 180, on_event=None) -> bool:
    """캡차가 보이면 사람이 풀 때까지 기다린다 (Enter 필요 없음). 풀렸으면 True."""
    if not _captcha_visible(page):
        return True
    if on_event:
        on_event("captcha", True)
    try:
        return _wait_captcha_inner(page, headless, log, timeout_s)
    finally:
        if on_event:
            on_event("captcha", False)


def _wait_captcha_inner(page, headless: bool, log, timeout_s: int) -> bool:
    if headless:
        log("  인증(캡차) 화면이 떠서 이 검색어는 건너뜁니다. --headless 없이 다시 실행하세요.")
        return False
    log(f"  인증(캡차) 화면이 떴습니다. 브라우저 창에서 풀어 주세요. 최대 {timeout_s}초 기다립니다.")
    waited = 0
    while waited < timeout_s:
        page.wait_for_timeout(2000)
        waited += 2
        if not _captcha_visible(page):
            log("  인증이 풀려서 계속합니다.")
            page.wait_for_timeout(1500)
            return True
    log("  인증이 풀리지 않아 이 검색어는 건너뜁니다.")
    return False


def search(
    keywords: list[str],
    profile: Path,
    max_per_keyword: int = 60,
    max_scrolls: int = 20,
    headless: bool = False,
    channel: str | None = None,
    raw_dir: Path | None = None,
    log=print,
    on_event=None,
    checkpoint=None,
) -> list[Video]:
    """on_event(kind, value): 'keyword'(검색어, 순번), 'found'(개수), 'captcha'(True/False) 를 알린다."""
    from playwright.sync_api import sync_playwright

    found: dict[str, Video] = {}

    def _cp(batch: dict) -> None:
        """checkpoint 가 중지 예외를 던지면, 그때까지 찾은 영상을 예외에 실어 보낸다."""
        if not checkpoint:
            return
        try:
            checkpoint()
        except Exception as e:
            e.partial = list({**batch, **found}.values())  # type: ignore[attr-defined]
            raise

    with sync_playwright() as pw:
        ctx = _launch(pw, profile, headless=headless, channel=channel)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()

        for kw in keywords:
            _cp({})  # 일시정지면 여기서 기다리고, 중지면 예외로 빠져나감
            batch: dict[str, Video] = {}

            def on_response(resp, kw=kw, batch=batch):
                if not is_search_api(resp.url):
                    return
                try:
                    payload = resp.json()
                except Exception:  # noqa: BLE001 - 스트림 응답 등은 무시
                    return
                if raw_dir:
                    raw_dir.mkdir(parents=True, exist_ok=True)
                    name = f"{int(time.time() * 1000)}.json"
                    (raw_dir / name).write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
                for v in videos_from_response(payload, kw):
                    batch.setdefault(v.aweme_id, v)
                if on_event:
                    on_event("found", len(batch))

            page.on("response", on_response)
            log(f"[검색] {kw}")
            if on_event:
                on_event("keyword", (kw, keywords.index(kw) + 1, len(keywords)))
            page.goto(f"https://www.douyin.com/search/{quote(kw)}?type=video", wait_until="domcontentloaded")
            page.wait_for_timeout(4000)

            idle = 0
            ok = _wait_captcha(page, headless, log, on_event=on_event)
            for _ in range(max_scrolls if ok else 0):
                _cp(batch)
                if len(batch) >= max_per_keyword:
                    break
                before = len(batch)
                page.mouse.wheel(0, random.randint(1800, 2600))
                page.wait_for_timeout(random.randint(1800, 3200))
                idle = idle + 1 if len(batch) == before else 0
                if idle and not _wait_captcha(page, headless, log, on_event=on_event):  # 스크롤 도중 캡차가 뜬 경우
                    break
                if idle >= 3:  # 세 번 연속 새 결과가 없으면 끝
                    break

            page.remove_listener("response", on_response)
            kept = list(batch.values())[:max_per_keyword]
            new = [v for v in kept if v.aweme_id not in found]
            for v in new:
                found[v.aweme_id] = v
            log(f"  {len(kept)}개 확인 (이번 실행에서 처음 본 영상 {len(new)}개)")
            if not batch:
                log("  결과가 없습니다. 로그인이 풀렸거나 도우인 API 경로가 바뀌었을 수 있습니다 (--save-raw 로 확인).")
            page.wait_for_timeout(random.randint(3000, 6000))

        ctx.close()
    return list(found.values())


def export_cookies(profile: Path, out: Path, channel: str | None = None) -> Path:
    """프로필의 도우인 쿠키를 yt-dlp 가 읽는 Netscape cookies.txt 로 저장."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        ctx = _launch(pw, profile, headless=True, channel=channel)
        cookies = ctx.cookies(["https://www.douyin.com"])
        ctx.close()
    lines = ["# Netscape HTTP Cookie File"]
    for c in cookies:
        domain = c["domain"]
        lines.append("\t".join([
            domain,
            "TRUE" if domain.startswith(".") else "FALSE",
            c.get("path", "/"),
            "TRUE" if c.get("secure") else "FALSE",
            str(int(c["expires"])) if c.get("expires", -1) > 0 else "0",
            c["name"],
            c["value"],
        ]))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out
