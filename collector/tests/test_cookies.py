import json
import time

from douyin_collector.cookies import parse_cookies, summary

FUTURE = int(time.time()) + 86400 * 30


def test_netscape():
    text = ("# Netscape HTTP Cookie File\n"
            f".douyin.com\tTRUE\t/\tTRUE\t{FUTURE}\tsessionid\tabc\n"
            f"#HttpOnly_.douyin.com\tTRUE\t/\tFALSE\t0\tttwid\tx y\n"
            f".google.com\tTRUE\t/\tTRUE\t{FUTURE}\tNID\tz\n"
            f".douyin.com\tTRUE\t/\tTRUE\t1000\told\tgone\n")
    cs = parse_cookies(text)
    assert [c["name"] for c in cs] == ["sessionid", "ttwid"]
    assert cs[0]["secure"] and cs[0]["expires"] == FUTURE and cs[1]["httpOnly"] and cs[1]["expires"] > time.time() + 29 * 86400
    assert summary(cs)[0] is True


def test_json_export():
    data = [{"domain": ".douyin.com", "name": "sessionid_ss", "value": "v", "path": "/",
             "expirationDate": FUTURE + 0.5, "secure": True, "httpOnly": True, "sameSite": "no_restriction"},
            {"domain": "www.douyin.com", "name": "s_v_web_id", "value": "w", "session": True, "sameSite": "lax"},
            {"domain": ".example.com", "name": "x", "value": "y"}]
    cs = parse_cookies(json.dumps(data))
    assert [c["name"] for c in cs] == ["sessionid_ss", "s_v_web_id"]
    assert cs[0]["sameSite"] == "None" and cs[1]["sameSite"] == "Lax" and cs[1]["expires"] > time.time() + 29 * 86400


def test_cookie_header_string():
    cs = parse_cookies("Cookie: ttwid=1; s_v_web_id=abc=def ; msToken=t")
    assert [(c["name"], c["value"]) for c in cs] == [("ttwid", "1"), ("s_v_web_id", "abc=def"), ("msToken", "t")]
    has_login, msg = summary(cs)
    assert has_login is False and "sessionid" in msg


def test_empty_and_bom():
    assert parse_cookies("") == []
    assert parse_cookies("﻿sessionid=1")[0]["name"] == "sessionid"
