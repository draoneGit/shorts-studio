"""수집한 영상을 거르고 점수를 매긴다 (1차 자동 선별).

여기서는 메타데이터만으로 판단할 수 있는 것만 본다.
비주얼, 아이 얼굴 노출 같은 항목은 사람이 영상을 보고 판단해야 한다.
모든 기준값은 config.json 으로 바꿀 수 있고, 기본값은 추정치다.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from .parse import Video

DEFAULT_KID_WORDS = [
    "宝宝", "儿童", "孩子", "小朋友", "幼儿", "早餐", "早饭", "辅食",
    "简单", "快手", "懒人", "5分钟", "10分钟", "零失败",
    "可爱", "造型", "卡通", "鸡蛋", "吐司", "松饼", "饭团", "三明治", "蛋饼", "牛奶",
]
DEFAULT_EXCLUDE_WORDS = [
    "麻辣", "特辣", "变态辣", "辣椒油",            # 매운맛 중심
    "啤酒", "白酒", "红酒", "黄酒", "鸡尾酒",       # 술
    "广告", "链接", "下单", "购买", "橱窗", "带货",  # 광고·판매
]


@dataclass
class Rules:
    min_duration_s: float = 10
    max_duration_s: float = 90
    require_vertical: bool = True
    min_likes: int = 1000
    kid_words: list[str] = field(default_factory=lambda: list(DEFAULT_KID_WORDS))
    exclude_words: list[str] = field(default_factory=lambda: list(DEFAULT_EXCLUDE_WORDS))
    min_score: float = 50

    @classmethod
    def from_dict(cls, d: dict) -> "Rules":
        known = {k: v for k, v in d.items() if k in cls.__dataclass_fields__}
        return cls(**known)


@dataclass
class Judged:
    video: Video
    passed: bool
    score: float
    reasons: list[str]

    def to_row(self) -> dict:
        row = self.video.to_row()
        row.update(score=round(self.score, 1), passed=self.passed,
                   reasons="; ".join(self.reasons))
        return row


def _text(v: Video) -> str:
    return v.title + " " + " ".join(v.hashtags)


def popularity_points(v: Video) -> float:
    """0~60점. 좋아요 + 저장×2 + 공유×2 + 댓글 을 로그 척도로.

    저장·공유는 '따라 만들고 싶다'는 신호라서 가중치를 더 줌 (추정).
    1만 → 약 34점, 10만 → 약 46점, 100만 → 약 58점.
    """
    eng = v.digg_count + 2 * v.collect_count + 2 * v.share_count + v.comment_count
    if eng <= 0:
        return 0.0
    return min(60.0, 12 * math.log10(eng) - 14)


def judge(v: Video, r: Rules) -> Judged:
    reasons: list[str] = []
    passed = True
    text = _text(v)

    if v.duration_s and not (r.min_duration_s <= v.duration_s <= r.max_duration_s):
        passed = False
        reasons.append(f"길이 {v.duration_s:.0f}초 (기준 {r.min_duration_s:.0f}~{r.max_duration_s:.0f}초)")
    if r.require_vertical and v.width and v.height and not v.is_vertical:
        passed = False
        reasons.append(f"세로 영상 아님 ({v.width}x{v.height})")
    if v.digg_count < r.min_likes:
        passed = False
        reasons.append(f"좋아요 {v.digg_count} < {r.min_likes}")
    bad = [w for w in r.exclude_words if w in text]
    if bad:
        passed = False
        reasons.append("제외어: " + ",".join(bad))

    pop = popularity_points(v)
    kid_hits = [w for w in r.kid_words if w in text]
    kid = min(25.0, 5.0 * len(kid_hits))
    # 짧을수록 따라 하기 쉽고 쇼츠 편집에도 맞음: 30초 이하 15점, 90초에 0점
    short = 15.0 if v.duration_s <= 30 else max(0.0, 15.0 * (90 - v.duration_s) / 60)
    score = pop + kid + short
    reasons.append(f"인기 {pop:.0f} + 아이·간단 키워드 {kid:.0f}({','.join(kid_hits[:5])}) + 짧음 {short:.0f}")

    if passed and score < r.min_score:
        passed = False
        reasons.append(f"점수 {score:.0f} < {r.min_score:.0f}")
    return Judged(v, passed, score, reasons)


def rank(videos: list[Video], r: Rules) -> list[Judged]:
    judged = [judge(v, r) for v in videos]
    judged.sort(key=lambda j: (j.passed, j.score), reverse=True)
    return judged
