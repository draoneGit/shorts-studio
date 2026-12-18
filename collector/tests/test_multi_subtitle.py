"""실제 OCR 로 위·아래 여러 곳 자막 판정을 확인 (중국어 글꼴이 없으면 건너뜀)."""
from pathlib import Path

import numpy as np
import pytest

FONT = Path("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc")
pytest.importorskip("rapidocr")
if not FONT.exists():
    pytest.skip("중국어 글꼴 없음", allow_module_level=True)


def _video(path, texts):
    import cv2
    from PIL import Image, ImageDraw, ImageFont

    font = ImageFont.truetype(str(FONT), 46)
    im = Image.new("RGB", (720, 1280), (90, 140, 90))
    d = ImageDraw.Draw(im)
    for y, t in texts:
        w = d.textlength(t, font=font)
        d.text(((720 - w) / 2, int(1280 * y)), t, font=font, fill="white", stroke_width=4, stroke_fill="black")
    frame = np.array(im)[:, :, ::-1].copy()
    vw = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 5, (720, 1280))
    for _ in range(20):
        vw.write(frame)
    vw.release()
    return path


@pytest.fixture(scope="module")
def checker():
    from douyin_collector.subtitle import CenterTextChecker, CenterTextRules

    return CenterTextChecker(CenterTextRules(samples=3))


@pytest.mark.parametrize("texts,kind", [
    ([(0.85, "今天做一个简单早餐")], ""),                                   # 아래 한 곳: 통과
    ([(0.06, "宝宝早餐鸡蛋饼"), (0.85, "今天做一个简单早餐")], "multi_subtitle"),  # 위 + 아래: 제외
    ([(0.48, "今天做一个简单早餐")], "center_subtitle"),                     # 가운데: 제외
    ([(0.04, "抖音号 宝宝早餐"), (0.85, "今天做一个简单早餐")], ""),           # 抖音 워터마크는 세지 않음
])
def test_subtitle_positions(tmp_path, checker, texts, kind):
    found, detail, got = checker.check(_video(tmp_path / "v.mp4", texts))
    assert (found, got) == (bool(kind), kind), detail
