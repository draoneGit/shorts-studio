import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

from douyin_collector import store, ui
from douyin_collector.parse import videos_from_response


def _app(tmp_path):
    data = tmp_path / "data"
    vids = videos_from_response({"data": [{"aweme_id": "1", "desc": "5分钟 芝士吐司 鸡蛋 牛奶",
                                           "statistics": {"digg_count": 9000},
                                           "video": {"duration": 45000, "width": 720, "height": 1280}}]}, "kw")
    coll = {}
    store.merge(coll, vids)
    store.save_collected(data / "collected.jsonl", coll)
    out = tmp_path / "downloads"
    out.mkdir()
    (out / "a.mp4").write_bytes(b"0123456789")
    (tmp_path / "secret.txt").write_text("no")
    (tmp_path / "config.json").write_text('{"translate": false}', encoding="utf-8")  # 테스트에선 번역 안 함
    return ui.App(data, out, tmp_path / "profile", None, tmp_path / "config.json", ["kw"])


def _serve(app):
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), ui.make_handler(app))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, f"http://127.0.0.1:{httpd.server_address[1]}"


def _get(url, headers=None):
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers or {})) as r:
        return r.status, r.read()


def test_ui_endpoints(tmp_path):
    app = _app(tmp_path)
    httpd, base = _serve(app)
    try:
        st, body = _get(base + "/")
        assert st == 200 and "수집기".encode() in body
        state = json.loads(_get(base + "/api/state?since=0")[1])
        assert state["stage"] == "idle" and state["logged_in"] is False
        assert state["settings"]["top"] == 20 and len(state["settings"]["keywords"]) >= 30

        cands = json.loads(_get(base + "/api/candidates")[1])
        assert cands[0]["id"] == "1" and "재료" in cands[0]["parts"]

        req = urllib.request.Request(base + "/api/manual", data=json.dumps({"id": "1", "visual": "20", "edit": "10"}).encode(),
                                     headers={"Content-Type": "application/json"})
        urllib.request.urlopen(req).read()
        cands = json.loads(_get(base + "/api/candidates")[1])
        assert cands[0]["parts"]["비주얼"] == 20 and cands[0]["manual"] == {"visual": "20", "edit": "10"}

        st, body = _get(base + "/media/a.mp4", {"Range": "bytes=2-4"})
        assert st == 206 and body == b"234"
        try:
            _get(base + "/media/../secret.txt")
            raise AssertionError("path traversal allowed")
        except urllib.error.HTTPError as e:
            assert e.code == 404
    finally:
        httpd.shutdown()


def test_log_and_events(tmp_path):
    app = _app(tmp_path)
    app.log("hello")
    app.on_event("keyword", ("kw", 1, 2))
    app.on_event("captcha", True)
    s = app.state(0)
    assert s["logs"][-1]["msg"] == "hello" and s["search"]["total"] == 2 and s["captcha"]
    assert app.state(s["last_seq"])["logs"] == []
