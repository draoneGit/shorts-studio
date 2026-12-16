"""수집한 영상을 거르고 점수를 매긴다.

기준은 '한국 아이 취향 영상 선별 기준' 문서(2026-12-16 확정)를 따른다.
  https://claude.ai/artifact/E9m1aEqVksM6RNuPobrjTG

1) 하드 필터: 하나라도 걸리면 채점 없이 제외
   (길이 40초 이상 3분 미만, 좋아요 500 이상은 사용자가 2026-12-16 따로 정함)
2) 100점 채점, 70점 이상 통과, 높은 순으로 상위 N편 다운로드
   - 자동/반자동 (70점): 재료 20, 인기 20, 아이 입맛 15, 짧고 간단함 15
   - 수동 (30점): 비주얼 20, 편집 적합성 10
     사람이 manual_scores.csv 에 매기기 전까지는 절반(10, 5)으로 가정 (추정)
각 항목은 문서대로 만점 / 절반 / 0 세 단계로 준다.
키워드 목록과 비율 기준은 모두 추정치이며 config.json 으로 바꿀 수 있다.
"""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field

from .parse import Video

# ---- 하드 필터 단어 (문서 표 그대로) ----
SPICY_WORDS = ["辣", "麻辣", "剁椒", "小米辣", "花椒", "辣椒油"]
NOT_SPICY = ["不辣", "无辣", "不放辣", "免辣"]  # '안 맵다'는 뜻이라 필터에서 뺀다
AD_WORDS = ["购物车", "带货", "广告"]
ALCOHOL_WORDS = ["料酒", "啤酒", "米酒"]

# ---- 채점용 단어 (추정) ----
KOREAN_MART = [  # 한국 동네 마트에서 쉽게 사는 재료
    "鸡蛋", "吐司", "面包", "牛奶", "奶酪", "芝士", "香肠", "火腿", "米饭", "海苔",
    "香蕉", "土豆", "胡萝卜", "面粉", "黄油", "酸奶", "苹果", "草莓", "玉米", "番茄", "培根",
]
CHINA_ONLY = ["油条", "腐乳", "皮蛋", "榨菜", "老干妈", "腊肠", "螺蛳粉", "折耳根", "豆汁"]
KID_FAMILIAR = [  # 한국 아이에게 익숙한 맛·형태
    "吐司", "饭团", "松饼", "鸡蛋卷", "蛋卷", "三明治", "芝士", "奶酪", "香甜", "香蕉", "蛋饼", "煎蛋",
]
KID_UNFAMILIAR = ["孜然", "八角", "香菜", "苦瓜", "芥末", "咖喱", "臭"]
SPECIAL_TOOLS = ["烤箱", "蒸锅", "蒸笼"]
MINUTES_RE = re.compile(r"(\d{1,3})\s*分钟")


@dataclass
class Rules:
    min_duration_s: float = 40         # 40초 이상 (사용자 지정 2026-12-16)
    max_duration_s: float = 180        # 3분 미만 (180초는 제외)
    min_likes: int = 500               # 좋아요 500 이상
    min_resolution: int = 720          # 짧은 변 기준 (720p)
    require_vertical: bool = True
    pass_score: float = 70
    top_n: int = 20
    collect_ratio_bonus: float = 0.3   # 저장÷좋아요 가 이 이상이면 인기 한 단계 올림 (추정)
    recent_months: int = 12            # 이보다 오래된 영상은 인기 한 단계 내림
    manual_default: float = 0.5        # 사람이 안 매긴 수동 항목은 만점의 절반으로 가정
    spicy_words: list[str] = field(default_factory=lambda: list(SPICY_WORDS))
    ad_words: list[str] = field(default_factory=lambda: list(AD_WORDS))
    alcohol_words: list[str] = field(default_factory=lambda: list(ALCOHOL_WORDS))
    korean_mart: list[str] = field(default_factory=lambda: list(KOREAN_MART))
    china_only: list[str] = field(default_factory=lambda: list(CHINA_ONLY))
    kid_familiar: list[str] = field(default_factory=lambda: list(KID_FAMILIAR))
    kid_unfamiliar: list[str] = field(default_factory=lambda: list(KID_UNFAMILIAR))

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
    parts: dict[str, float] = field(default_factory=dict)

    def to_row(self) -> dict:
        row = self.video.to_row()
        row.update(score=round(self.score, 1), passed=self.passed,
                   reasons="; ".join(self.reasons), **{k: round(v, 1) for k, v in self.parts.items()})
        return row


def _text(v: Video) -> str:
    return v.title + " " + " ".join(v.hashtags)


def _hits(text: str, words: list[str]) -> list[str]:
    return [w for w in words if w in text]


def engagement(v: Video) -> int:
    return v.digg_count + v.collect_count + v.share_count + v.comment_count


# ---------------- 하드 필터 ----------------

def hard_filter(v: Video, r: Rules) -> list[str]:
    """걸린 이유 목록. 비어 있으면 통과."""
    out: list[str] = []
    text = _text(v)
    if v.duration_s and not (r.min_duration_s <= v.duration_s < r.max_duration_s):
        out.append(f"길이 {v.duration_s:.0f}초 (기준 {r.min_duration_s:.0f}초 이상 {r.max_duration_s:.0f}초 미만)")
    if v.digg_count < r.min_likes:
        out.append(f"좋아요 {v.digg_count} < {r.min_likes}")
    if v.width and v.height:
        if r.require_vertical and v.width > v.height:
            out.append(f"가로 영상 ({v.width}x{v.height})")
        if min(v.width, v.height) < r.min_resolution:
            out.append(f"화질 {min(v.width, v.height)}p < {r.min_resolution}p")
    spicy_text = text
    for w in NOT_SPICY:
        spicy_text = spicy_text.replace(w, "")
    for label, words, t in (("매운맛", r.spicy_words, spicy_text),
                            ("광고", r.ad_words, text),
                            ("술", r.alcohol_words, text)):
        hit = _hits(t, words)
        if hit:
            out.append(f"{label}: {','.join(hit)}")
    return out


# ---------------- 항목별 점수 (만점 / 절반 / 0) ----------------

def ingredient_points(text: str, r: Rules) -> tuple[float, str]:
    if _hits(text, r.china_only):
        return 0, "중국 전용 재료: " + ",".join(_hits(text, r.china_only))
    hits = _hits(text, r.korean_mart)
    if len(hits) >= 2:
        return 20, "마트 재료: " + ",".join(hits[:4])
    return 10, ("마트 재료 일부: " + ",".join(hits)) if hits else "재료 정보 부족"


def popularity_level(pct: float) -> int:
    """같은 검색어 안 백분위(0~1, 클수록 인기) → 2(만점) / 1(절반) / 0."""
    if pct >= 0.9:
        return 2
    if pct >= 0.5:
        return 1
    return 0


def popularity_points(v: Video, pct: float, r: Rules, now: dt.datetime | None = None) -> tuple[float, str]:
    lvl = popularity_level(pct)
    note = f"상위 {100 * (1 - pct):.0f}%"
    if v.digg_count and v.collect_count / v.digg_count >= r.collect_ratio_bonus and lvl < 2:
        lvl += 1
        note += ", 저장 비율 높음"
    if v.create_time:
        now = now or dt.datetime.now(dt.timezone.utc)
        age_days = (now - dt.datetime.fromisoformat(v.create_time)).days
        if age_days > r.recent_months * 30.44 and lvl > 0:
            lvl -= 1
            note += f", {age_days // 30}개월 전 영상"
    return 10.0 * lvl, note


def kid_taste_points(text: str, r: Rules) -> tuple[float, str]:
    bad = _hits(text, r.kid_unfamiliar)
    if bad:
        return 0, "낯선 맛: " + ",".join(bad)
    good = _hits(text, r.kid_familiar)
    if good:
        return 15, "익숙한 맛: " + ",".join(good[:3])
    return 7.5, "맛 정보 부족"


def simplicity_points(text: str) -> tuple[float, str]:
    if _hits(text, SPECIAL_TOOLS):
        return 0, "특수 도구: " + ",".join(_hits(text, SPECIAL_TOOLS))
    mins = [int(m) for m in MINUTES_RE.findall(text)]
    if mins:
        m = min(mins)
        if m <= 10:
            return 15, f"{m}분"
        if m >= 30:
            return 0, f"{m}분"
        return 7.5, f"{m}분"
    return 7.5, "조리 시간 표기 없음"


# ---------------- 종합 ----------------

def judge(v: Video, r: Rules, pct: float = 0.5, manual: dict | None = None,
          now: dt.datetime | None = None) -> Judged:
    filtered = hard_filter(v, r)
    if filtered:
        return Judged(v, False, 0.0, ["제외: " + x for x in filtered])

    text = _text(v)
    ing, ing_n = ingredient_points(text, r)
    pop, pop_n = popularity_points(v, pct, r, now)
    kid, kid_n = kid_taste_points(text, r)
    simp, simp_n = simplicity_points(text)
    manual = manual or {}
    visual = manual.get("visual")
    edit = manual.get("edit")
    visual = float(visual) if visual not in (None, "") else 20 * r.manual_default
    edit = float(edit) if edit not in (None, "") else 10 * r.manual_default
    manual_note = "수동 점수 반영" if manual else "비주얼·편집은 가정값"

    parts = {"재료": ing, "인기": pop, "아이입맛": kid, "간단함": simp, "비주얼": visual, "편집": edit}
    score = sum(parts.values())
    reasons = [f"재료 {ing:g}({ing_n})", f"인기 {pop:g}({pop_n})", f"아이입맛 {kid:g}({kid_n})",
               f"간단함 {simp:g}({simp_n})", f"비주얼 {visual:g} 편집 {edit:g}({manual_note})"]
    return Judged(v, score >= r.pass_score, score, reasons, parts)


def percentiles(videos: list[Video]) -> dict[str, float]:
    """검색어별로 참여 지표(좋아요+저장+공유+댓글) 백분위. 1.0 이 가장 인기."""
    groups: dict[str, list[Video]] = {}
    for v in videos:
        groups.setdefault(v.keyword, []).append(v)
    out: dict[str, float] = {}
    for vs in groups.values():
        vs = sorted(vs, key=engagement)
        n = len(vs)
        for i, v in enumerate(vs):
            out[v.aweme_id] = (i + 1) / n if n > 1 else 0.5
    return out


def rank(videos: list[Video], r: Rules, manual: dict[str, dict] | None = None,
         now: dt.datetime | None = None) -> list[Judged]:
    pct = percentiles(videos)
    manual = manual or {}
    judged = [judge(v, r, pct.get(v.aweme_id, 0.5), manual.get(v.aweme_id), now) for v in videos]
    judged.sort(key=lambda j: (j.passed, j.score, engagement(j.video)), reverse=True)
    return judged
