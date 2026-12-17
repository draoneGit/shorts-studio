"""가지고 있는 도우인 쿠키 파일로 로그인한다 (QR 로그인 대신).

읽을 수 있는 형식
- Netscape cookies.txt (브라우저 확장 'Get cookies.txt' 등, yt-dlp 형식)
- JSON 배열 (확장 'Cookie-Editor', 'EditThisCookie' 의 내보내기)
- 쿠키 문자열 한 줄 ("sessionid=...; ttwid=..." , 개발자 도구의 Cookie 헤더)

도우인 관련 도메인 쿠키만 골라 로그인 프로필(.douyin_profile)에 넣는다.
쿠키 파일 자체는 어디에도 복사해 두지 않는다.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

DOMAIN_KEYS = ("douyin", "iesdouyin", "amemv", "snssdk", "bytedance")
KEEP_DAYS = 30
LOGIN_NAMES = ("sessionid", "sessionid_ss", "sid_tt", "sid_guard", "uid_tt")
_SAMESITE = {"strict": "Strict", "lax": "Lax", "none": "None", "no_restriction": "None",
             "unspecified": "Lax"}


def _ok_domain(domain: str) -> bool:
    return any(k in (domain or "").lower() for k in DOMAIN_KEYS)


def parse_cookies(text: str) -> list[dict]:
    """여러 형식의 쿠키 파일 내용을 Playwright add_cookies 형식으로."""
    text = (text or "").lstrip("﻿").strip()
    if not text:
        return []
    out: list[dict] = []
    if text[:1] in "[{":
        try:
            data = json.loads(text)
        except ValueError:
            raise ValueError("쿠키 파일 형식을 읽지 못했습니다 (cookies.txt 또는 JSON 내보내기 파일인지 확인해 주세요).") from None
        if isinstance(data, dict):
            data = data.get("cookies") or [data]
        for c in data:
            domain = c.get("domain") or c.get("host") or ""
            exp = c.get("expirationDate") or c.get("expires") or c.get("expiry")
            ck = {"name": str(c["name"]), "value": str(c.get("value", "")),
                  "domain": domain, "path": c.get("path") or "/",
                  "secure": bool(c.get("secure")), "httpOnly": bool(c.get("httpOnly"))}
            if exp and not c.get("session"):
                try:
                    ck["expires"] = float(exp)
                except (TypeError, ValueError):
                    pass
            ss = _SAMESITE.get(str(c.get("sameSite", "")).lower())
            if ss:
                ck["sameSite"] = ss
            out.append(ck)
    elif "\t" in text:  # Netscape
        for line in text.splitlines():
            httponly = line.startswith("#HttpOnly_")
            if httponly:
                line = line[len("#HttpOnly_"):]
            if not line.strip() or line.startswith("#"):
                continue
            parts = line.split("\t")
            if len(parts) < 7:
                continue
            domain, _flag, path, secure, exp, name, value = parts[:7]
            ck = {"name": name, "value": value.strip(), "domain": domain, "path": path or "/",
                  "secure": secure.upper() == "TRUE", "httpOnly": httponly}
            if exp.strip().isdigit() and int(exp) > 0:
                ck["expires"] = float(exp)
            out.append(ck)
    else:  # "a=b; c=d" 쿠키 문자열
        if text.lower().startswith("cookie:"):
            text = text[7:]
        for part in text.replace("\n", ";").split(";"):
            if "=" in part:
                name, value = part.split("=", 1)
                if name.strip():
                    out.append({"name": name.strip(), "value": value.strip(), "domain": ".douyin.com",
                                "path": "/", "secure": True, "httpOnly": False})
    now = time.time()
    keep = []
    for c in out:
        if not _ok_domain(c["domain"]):
            continue
        if c.get("expires") and c["expires"] < now:
            continue  # 이미 만료된 쿠키
        if not c.get("expires"):
            # 만료일 없는 쿠키는 브라우저를 닫으면 사라지므로 프로필에 남도록 30일 기한을 준다
            c["expires"] = now + KEEP_DAYS * 86400
        if c.get("sameSite") == "None":
            c["secure"] = True
        keep.append(c)
    return keep


def summary(cookies: list[dict]) -> tuple[bool, str]:
    names = {c["name"] for c in cookies}
    has_login = any(n in names for n in LOGIN_NAMES)
    msg = f"도우인 쿠키 {len(cookies)}개" + (" (로그인 쿠키 포함)" if has_login else
                                             " - 로그인 쿠키(sessionid)가 없어 로그인 상태가 아닐 수 있음")
    return has_login, msg


def import_into_profile(text: str, profile: Path, channel: str | None = None, log=print) -> int:
    from . import browser

    cookies = parse_cookies(text)
    if not cookies:
        raise ValueError("파일에서 도우인 쿠키를 찾지 못했습니다 (만료됐거나 다른 사이트 쿠키일 수 있음).")
    has_login, msg = summary(cookies)
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        ctx = browser._launch(pw, profile, headless=True, channel=channel)
        ctx.add_cookies(cookies)
        ctx.close()
    log(f"쿠키 파일로 로그인 정보를 넣었습니다: {msg}")
    return len(cookies)
