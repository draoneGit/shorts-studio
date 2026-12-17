import time

from douyin_collector.translate import Translator


def _wait(cond, t=3.0):
    end = time.time() + t
    while time.time() < end and not cond():
        time.sleep(0.02)


def test_translator_batches_caches_and_persists(tmp_path):
    calls = []

    def backend(lines):
        calls.append(list(lines))
        return [f"KO:{x}" for x in lines]

    updates = []
    p = tmp_path / "tr.json"
    t = Translator(p, backend=backend, on_update=lambda: updates.append(1), log=lambda *_: None)
    assert t.get("宝宝早餐") == ""            # 처음엔 비어 있고 뒤에서 번역
    assert t.get("鸡蛋饼  简单") == ""
    _wait(lambda: len(t.cache) == 2)
    assert t.get("宝宝早餐") == "KO:宝宝早餐"
    assert t.get("鸡蛋饼 简单") == "KO:鸡蛋饼 简单"   # 공백·특수 줄바꿈은 정리해서 같은 문장으로
    assert updates
    # 저장된 캐시를 다시 읽으면 번역기를 다시 부르지 않음
    n = len(calls)
    t2 = Translator(p, backend=backend, log=lambda *_: None)
    assert t2.get("宝宝早餐") == "KO:宝宝早餐" and len(calls) == n


def test_translator_failure_keeps_original_and_backs_off(tmp_path):
    def bad(lines):
        raise OSError("blocked")

    logs = []
    t = Translator(tmp_path / "tr.json", backend=bad, log=logs.append)
    assert t.get("早餐") == ""
    _wait(lambda: bool(logs))
    assert "실패" in logs[0]
    assert t.get("早餐") == "" and t.pending == ["早餐"]
