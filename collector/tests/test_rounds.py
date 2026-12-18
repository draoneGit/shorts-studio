from douyin_collector import keywords, ui


def test_rounds_rotate_and_split():
    kws = list("abcdefg")
    assert keywords.rounds(kws, 3, 0) == [["a", "b", "c"], ["d", "e", "f"], ["g"]]
    assert keywords.rounds(kws, 3, 5) == [["f", "g", "a"], ["b", "c", "d"], ["e"]]
    assert keywords.rounds(kws, 3, 12) == keywords.rounds(kws, 3, 5)
    assert keywords.rounds([], 3, 0) == []


def test_effective_upgrades_old_default():
    assert keywords.effective(None) == keywords.DEFAULT_KEYWORDS
    assert keywords.effective(keywords.OLD_DEFAULT) == keywords.DEFAULT_KEYWORDS
    assert keywords.effective(["x"]) == ["x"]
    assert len(set(keywords.DEFAULT_KEYWORDS)) == len(keywords.DEFAULT_KEYWORDS) >= 30


def _app(tmp_path):
    (tmp_path / "config.json").write_text('{"translate": false}', encoding="utf-8")
    a = ui.App(tmp_path / "data", tmp_path / "dl", tmp_path / "p", None, tmp_path / "config.json", [])
    a.save_settings(list("abcdefg"), 5)
    cfg = a.load_config()
    cfg["round_size"] = 2
    a.config.write_text(__import__("json").dumps(cfg), encoding="utf-8")
    return a


def test_run_until_enough_keeps_searching(tmp_path, monkeypatch):
    a = _app(tmp_path)
    searched, gains = [], iter([1, 0, 3, 9])
    monkeypatch.setattr(a, "_search", lambda kws, max_per_keyword=60: searched.append(kws))
    monkeypatch.setattr(a, "_select", lambda: None)
    monkeypatch.setattr(a, "_download_round", lambda need, att, base=0: min(need, next(gains)))
    a._run_until_enough()
    assert searched == [["a", "b"], ["c", "d"], ["e", "f"], ["g"]]
    assert keywords.load_start(a.data / "keyword_state.json") == 1  # 다음엔 b 부터


def test_run_until_enough_stops_when_full_and_resumes(tmp_path, monkeypatch):
    a = _app(tmp_path)
    searched = []
    monkeypatch.setattr(a, "_search", lambda kws, max_per_keyword=60: searched.append(kws))
    monkeypatch.setattr(a, "_select", lambda: None)
    monkeypatch.setattr(a, "_download_round", lambda need, att, base=0: need)
    a._run_until_enough()
    a._run_until_enough()
    assert searched == [["a", "b"], ["c", "d"]]


def test_pause_resume_and_stop(tmp_path, monkeypatch):
    import threading
    import time

    a = _app(tmp_path)
    progressed = []

    def fake_search(kws, max_per_keyword=60):
        for k in kws:
            a.checkpoint()
            progressed.append(k)
            time.sleep(0.05)

    monkeypatch.setattr(a, "_search", fake_search)
    monkeypatch.setattr(a, "_select", lambda: None)
    monkeypatch.setattr(a, "_download_round", lambda need, att, base=0: 0)
    a.profile.mkdir()
    assert a.start("all", None, None) is None
    time.sleep(0.12)
    a.pause()
    time.sleep(0.2)
    n = len(progressed)
    assert a.state(0)["paused"] is True
    time.sleep(0.4)
    assert len(progressed) == n            # 일시정지 동안은 진행 안 함
    a.resume()
    time.sleep(0.15)
    assert len(progressed) > n             # 다시 시작하면 이어서 진행
    a.stop()
    for _ in range(50):
        if not a.state(0)["running"]:
            break
        time.sleep(0.05)
    s = a.state(0)
    assert not s["running"] and s["stage"] == "idle" and not s["error"]
    assert any("중지했습니다" in x["msg"] for x in s["logs"])
    assert len(progressed) < 7


def test_keeps_going_past_one_lap_with_new_keywords(tmp_path, monkeypatch):
    a = _app(tmp_path)
    searched = []
    gains = iter([0, 0, 0, 0, 2, 3])  # 첫 바퀴(4라운드)에선 하나도 못 받음
    monkeypatch.setattr(a, "_search", lambda kws, max_per_keyword=60: searched.append((kws, max_per_keyword)))
    monkeypatch.setattr(a, "_select", lambda: None)
    monkeypatch.setattr(a, "_download_round", lambda need, att, base=0: min(need, next(gains)))
    a._run_until_enough()
    assert len(searched) == 6
    assert searched[4] == (["b 简单", "c 简单"], 100) and searched[5][0] == ["d 简单", "e 简单"]


def test_lap_keywords_skip_suffix_already_in_keyword():
    assert keywords.lap_keywords(["x"], 0) == ["x"]
    assert keywords.lap_keywords(["简单早餐"], 1) == ["简单早餐 快手"]
