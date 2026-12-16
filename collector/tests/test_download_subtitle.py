import sys
import types
from pathlib import Path

from douyin_collector import download as dl
from douyin_collector.parse import Video
from douyin_collector.subtitle import CenterTextRules, count_cjk


def test_count_cjk_respects_confidence():
    n, text = count_cjk(["宝宝早餐", "abc 123", "鸡蛋"], [0.9, 0.99, 0.3], 0.6)
    assert n == 4 and text == "宝宝早餐abc 123"


def test_center_text_rules_from_dict():
    r = CenterTextRules.from_dict({"band_top": 0.25, "unknown": 1})
    assert r.band_top == 0.25 and r.enabled


class FakeYDL:
    """yt-dlp 대신 빈 파일을 만들어 주는 가짜."""
    def __init__(self, opts):
        self.out = Path(opts["outtmpl"]).parent

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def extract_info(self, url, download=True):
        vid = url.rsplit("/", 1)[1]
        fp = self.out / f"u_{vid}.mp4"
        fp.write_bytes(b"x")
        (self.out / f"u_{vid}.info.json").write_text("{}")
        return {"requested_downloads": [{"filepath": str(fp)}]}


class FakeChecker:
    def check(self, path):
        bad = path.stem.endswith(("_1", "_3"))
        return bad, "중앙 글자" if bad else "없음"


def test_download_skips_center_subtitles_until_want(tmp_path, monkeypatch):
    monkeypatch.setitem(sys.modules, "yt_dlp", types.SimpleNamespace(YoutubeDL=FakeYDL))
    vids = [Video(aweme_id=str(i), url=f"https://www.douyin.com/video/{i}", title=f"t{i}") for i in range(1, 7)]
    n = dl.download(vids, tmp_path, None, want=3, sleep=0, checker=FakeChecker(), log=lambda *_: None)
    assert n == 3
    kept = sorted(p.name for p in tmp_path.glob("*.mp4"))
    assert kept == ["u_2.mp4", "u_4.mp4", "u_5.mp4"]          # 1, 3 은 제외, 6 은 받을 필요 없음
    rejected = sorted(p.name for p in (tmp_path / "_rejected").iterdir())
    assert rejected == ["u_1.info.json", "u_1.mp4", "u_3.info.json", "u_3.mp4"]
    log = (tmp_path / "download_log.csv").read_text(encoding="utf-8-sig")
    assert log.count("rejected_center_subtitle") == 2 and log.count(",ok,") == 3
