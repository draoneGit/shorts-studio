"""중국어 자막이 박힌 영상을 찾아낸다.

제외하는 경우 (사용자 기준)
1. 화면 중앙(높이 30~70%)에 중국어 글자가 있는 영상
2. 중국어 자막이 위·아래 등 두 곳 이상(위 0~30%, 가운데, 아래 70~100% 중 2곳 이상)에 있는 영상
   예: 위에 제목, 아래에 자막. 아래쪽 한 곳에만 있는 자막은 통과.

메타데이터로는 알 수 없어서, 내려받은 영상에서 프레임 몇 장을 뽑아 화면 전체를
OCR(RapidOCR, 중국어 모델 내장)로 읽고 글자 상자의 세로 위치로 위/가운데/아래를 나눈다.
'抖音' 워터마크(抖音号 등)는 세지 않는다.
글자가 여러 프레임에 걸쳐 나오면 해당 경우로 판단한다.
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
    multi: bool = True          # 위·아래 등 두 곳 이상에 자막이 있으면 제외
    multi_min_bands: int = 2    # 글자가 있는 위치(위/가운데/아래)가 이만큼 이상이면 '여러 곳'

    @classmethod
    def from_dict(cls, d: dict) -> "CenterTextRules":
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})


def count_cjk(texts, scores, min_conf: float) -> tuple[int, str]:
    kept = [t for t, s in zip(texts or (), scores or ()) if s >= min_conf]
    joined = "".join(kept)
    return len(CJK_RE.findall(joined)), joined


BANDS = ("위", "가운데", "아래")
IGNORE_RE = re.compile(r"抖音")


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

    def _resize(self, frame):
        import cv2

        h, w = frame.shape[:2]
        if w > 720:  # 속도를 위해 줄임. 자막 글자는 이 크기에서도 충분히 읽힘
            s = 720 / w
            frame = cv2.resize(frame, (720, max(1, int(h * s))), interpolation=cv2.INTER_AREA)
        return frame

    def bands(self, frame) -> dict[str, str]:
        """프레임 한 장에서 위/가운데/아래 위치별로 읽힌 중국어 글자 (min_chars 이상인 곳만)."""
        r = self.rules
        img = self._resize(frame)
        h = img.shape[0]
        res = self._ocr(img)
        boxes = res.boxes if res.boxes is not None else ()
        texts: dict[str, str] = {}
        for box, t, sc in zip(boxes, res.txts or (), res.scores or ()):
            if sc < r.min_conf or IGNORE_RE.search(t):
                continue
            yc = float(sum(pt[1] for pt in box)) / len(box) / h
            band = BANDS[0] if yc < r.band_top else BANDS[1] if yc <= r.band_bottom else BANDS[2]
            texts[band] = texts.get(band, "") + t
        return {b: t for b, t in texts.items() if len(CJK_RE.findall(t)) >= r.min_chars}

    def check(self, path: Path) -> tuple[bool, str, str]:
        """(제외?, 설명, 종류: center_subtitle | multi_subtitle)"""
        r = self.rules
        center: list[str] = []
        multi: list[str] = []
        seen = 0
        for frame in self._frames(path):
            seen += 1
            found = self.bands(frame)
            if BANDS[1] in found:
                center.append(found[BANDS[1]][:20])
            if r.multi and len(found) >= r.multi_min_bands:
                multi.append("+".join(b for b in BANDS if b in found))
        if seen == 0:
            return False, "프레임을 읽지 못해 검사 못 함", ""
        if len(center) >= r.min_frames:
            return True, f"{seen}장 중 {len(center)}장에서 중앙 글자: {' / '.join(center[:3])}", "center_subtitle"
        if len(multi) >= r.min_frames:
            return True, f"{seen}장 중 {len(multi)}장에서 여러 곳 자막 ({', '.join(sorted(set(multi)))})", "multi_subtitle"
        return False, f"{seen}장 중 중앙 글자 {len(center)}장, 여러 곳 자막 {len(multi)}장", ""
