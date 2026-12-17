"""화면 중앙에 중국어 글자(자막)가 박힌 영상을 찾아낸다.

메타데이터로는 알 수 없어서, 내려받은 영상에서 프레임 몇 장을 뽑아
화면 가운데 띠 영역만 OCR(RapidOCR, 중국어 모델 내장)로 읽는다.
글자가 여러 프레임에 걸쳐 나오면 '중앙 자막 있음'으로 판단한다.
기준값(띠 위치, 글자 수, 프레임 수)은 모두 추정치이며 config.json 으로 바꿀 수 있다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

CJK_RE = re.compile(r"[一-鿿]")


@dataclass
class CenterTextRules:
    enabled: bool = True
    band_top: float = 0.30      # 화면 높이 기준 위쪽 경계 (0=맨 위)
    band_bottom: float = 0.70   # 아래쪽 경계. 보통 하단(75~90%) 자막은 건드리지 않음
    samples: int = 6            # 검사할 프레임 수 (영상 15%~85% 구간에 고르게)
    min_chars: int = 4          # 한 프레임에서 이만큼 한자가 보이면 '글자 있음'
    min_frames: int = 2         # 이만큼의 프레임에서 글자가 보이면 제외
    min_conf: float = 0.6       # OCR 신뢰도 하한

    @classmethod
    def from_dict(cls, d: dict) -> "CenterTextRules":
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})


def count_cjk(texts, scores, min_conf: float) -> tuple[int, str]:
    kept = [t for t, s in zip(texts or (), scores or ()) if s >= min_conf]
    joined = "".join(kept)
    return len(CJK_RE.findall(joined)), joined


class CenterTextChecker:
    kind = "center_subtitle"

    def __init__(self, rules: CenterTextRules | None = None):
        self.rules = rules or CenterTextRules()
        import cv2  # noqa: F401 - 없으면 여기서 바로 알 수 있게
        import logging

        from rapidocr import RapidOCR

        self._ocr = RapidOCR()
        logging.getLogger("RapidOCR").setLevel(logging.ERROR)  # '글자 없음' 경고가 프레임마다 찍히지 않게

    def _frames(self, path: Path):
        import cv2

        cap = cv2.VideoCapture(str(path))
        try:
            n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            if n <= 0:
                return
            k = self.rules.samples
            for i in range(k):
                pos = int(n * (0.15 + 0.70 * i / max(1, k - 1)))
                cap.set(cv2.CAP_PROP_POS_FRAMES, pos)
                ok, frame = cap.read()
                if ok:
                    yield frame
        finally:
            cap.release()

    def _band(self, frame):
        import cv2

        h, w = frame.shape[:2]
        crop = frame[int(h * self.rules.band_top): int(h * self.rules.band_bottom)]
        if w > 720:  # 속도를 위해 줄임. 자막 글자는 이 크기에서도 충분히 읽힘
            s = 720 / w
            crop = cv2.resize(crop, (720, max(1, int(crop.shape[0] * s))), interpolation=cv2.INTER_AREA)
        return crop

    def check(self, path: Path) -> tuple[bool, str]:
        """(중앙 자막 있음?, 설명)"""
        r = self.rules
        hits: list[str] = []
        seen = 0
        for frame in self._frames(path):
            seen += 1
            res = self._ocr(self._band(frame))
            n, text = count_cjk(res.txts, res.scores, r.min_conf)
            if n >= r.min_chars:
                hits.append(text[:20])
        if seen == 0:
            return False, "프레임을 읽지 못해 검사 못 함"
        found = len(hits) >= r.min_frames
        detail = f"{seen}장 중 {len(hits)}장에서 중앙 글자" + (f": {' / '.join(hits[:3])}" if hits else "")
        return found, detail
