import numpy as np

from douyin_collector import download as dl
from douyin_collector.checks import VideoChecks
from douyin_collector.person import PersonChecker, PersonRules


def _video(path, colors):
    """colors: 1초(10프레임)마다의 색. 빨강 = '얼굴 있는' 프레임으로 본다."""
    import cv2

    w = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 10, (64, 112))
    for c in colors:
        for _ in range(10):
            w.write(np.full((112, 64, 3), c, np.uint8))
    w.release()
    return path


class RedIsFace(PersonChecker):
    def __init__(self, rules=None):  # 모델 없이 판정 규칙만 시험
        self.rules = rules or PersonRules()

    def faces(self, frame):
        b, g, r = frame[56, 32]
        return int(r > 200 and g < 60)


RED, GRAY = (0, 0, 255), (128, 128, 128)


def test_people_only_at_start_and_end_pass(tmp_path):
    fp = _video(tmp_path / "a.mp4", [RED] + [GRAY] * 18 + [RED])
    found, detail = RedIsFace().check(fp)
    assert not found, detail


def test_people_in_middle_rejected(tmp_path):
    fp = _video(tmp_path / "b.mp4", [GRAY] * 6 + [RED] * 8 + [GRAY] * 6)
    found, detail = RedIsFace().check(fp)
    assert found and "얼굴" in detail


def test_rejected_status_by_kind(tmp_path):
    from douyin_collector.parse import Video

    class Fetch:
        def fetch(self, v, out):
            p = out / f"{v.aweme_id}.mp4"
            p.write_bytes(b"x")
            return p

    class Person:
        kind = "person"

        def check(self, p):
            return (p.stem == "1", "얼굴")

    class Sub:
        kind = "center_subtitle"

        def check(self, p):
            return (p.stem == "2", "글자")

    vids = [Video(aweme_id=str(i), url=f"u{i}", title=f"t{i}") for i in (1, 2, 3)]
    n = dl.download(vids, tmp_path, 1, Fetch(), checker=VideoChecks([Person(), Sub()]), log=lambda *_: None)
    assert n == 1
    log = (tmp_path / "download_log.csv").read_text(encoding="utf-8-sig")
    assert "rejected_person" in log and "rejected_center_subtitle" in log
    assert (tmp_path / "_rejected" / "1.mp4").exists() and (tmp_path / "3.mp4").exists()
