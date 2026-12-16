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


class FakeFetcher:
    """도우인 대신 작은 파일을 만들어 주는 가짜."""
    def fetch(self, v, out):
        fp = out / f"u_{v.aweme_id}.mp4"
        fp.write_bytes(b"x")
        (out / f"u_{v.aweme_id}.info.json").write_text("{}")
        return fp


class FakeChecker:
    def check(self, path):
        bad = path.stem.endswith(("_1", "_3"))
        return bad, "중앙 글자" if bad else "없음"


def test_download_skips_center_subtitles_until_want(tmp_path, monkeypatch):
    vids = [Video(aweme_id=str(i), url=f"https://www.douyin.com/video/{i}", title=f"t{i}") for i in range(1, 7)]
    n = dl.download(vids, tmp_path, 3, FakeFetcher(), checker=FakeChecker(), log=lambda *_: None)
    assert n == 3
    kept = sorted(p.name for p in tmp_path.glob("*.mp4"))
    assert kept == ["u_2.mp4", "u_4.mp4", "u_5.mp4"]          # 1, 3 은 제외, 6 은 받을 필요 없음
    rejected = sorted(p.name for p in (tmp_path / "_rejected").iterdir())
    assert rejected == ["u_1.info.json", "u_1.mp4", "u_3.info.json", "u_3.mp4"]
    log = (tmp_path / "download_log.csv").read_text(encoding="utf-8-sig")
    assert log.count("rejected_center_subtitle") == 2 and log.count(",ok,") == 3

    # 두 번째 실행: 받았거나 제외한 영상(1~5)은 건너뛰고 6 만 받는다
    n2 = dl.download(vids, tmp_path, 3, FakeFetcher(), checker=FakeChecker(), log=lambda *_: None)
    assert n2 == 1
    assert (tmp_path / "archive.txt").read_text().split("\n")[:2] == ["douyin 1", "douyin 2"]


def test_video_urls_from_detail_prefers_high_bitrate_and_skips_watermark_last():
    detail = {"video": {
        "bit_rate": [{"bit_rate": 100, "play_addr": {"url_list": ["https://a/low"]}},
                     {"bit_rate": 900, "play_addr": {"url_list": ["//a/high"]}}],
        "play_addr": {"url_list": ["https://a/play", "https://a/low"]},
        "download_addr": {"url_list": ["https://a/wm"]},
    }}
    assert dl.video_urls_from_detail(detail) == ["https://a/high", "https://a/low", "https://a/play", "https://a/wm"]
    assert dl.video_urls_from_detail({}) == []


def test_archive_reads_old_ytdlp_format(tmp_path):
    p = tmp_path / "archive.txt"
    p.write_text("douyin 111\ndouyin 222\n")
    a = dl.Archive(p)
    assert "111" in a and "333" not in a
    a.add("333")
    assert "333" in dl.Archive(p)
