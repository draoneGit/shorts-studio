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
    a = ui.App(tmp_path / "data", tmp_path / "dl", tmp_path / "p", None, tmp_path / "config.json", [])
    a.save_settings(list("abcdefg"), 5)
    cfg = a.load_config()
    cfg["round_size"] = 2
    a.config.write_text(__import__("json").dumps(cfg), encoding="utf-8")
    return a


def test_run_until_enough_keeps_searching(tmp_path, monkeypatch):
    a = _app(tmp_path)
    searched, gains = [], iter([1, 0, 3, 9])
    monkeypatch.setattr(a, "_search", lambda kws: searched.append(kws))
    monkeypatch.setattr(a, "_select", lambda: None)
    monkeypatch.setattr(a, "_download_round", lambda need, att, base=0: min(need, next(gains)))
    a._run_until_enough()
    assert searched == [["a", "b"], ["c", "d"], ["e", "f"], ["g"]]
    assert keywords.load_start(a.data / "keyword_state.json") == 8  # 다음엔 b(8 % 7 = 1)부터


def test_run_until_enough_stops_when_full_and_resumes(tmp_path, monkeypatch):
    a = _app(tmp_path)
    searched = []
    monkeypatch.setattr(a, "_search", lambda kws: searched.append(kws))
    monkeypatch.setattr(a, "_select", lambda: None)
    monkeypatch.setattr(a, "_download_round", lambda need, att, base=0: need)
    a._run_until_enough()
    a._run_until_enough()
    assert searched == [["a", "b"], ["c", "d"]]
