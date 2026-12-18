"""검색어 목록.

기본 5개(기준 문서)에 더해, 아이 아침요리 영상이 걸릴 만한 검색어를 넓게 모았다 (추정).
목표 편수가 모일 때까지 이 목록을 몇 개씩 나눠서 차례로 검색하고,
다음 실행은 지난번에 멈춘 검색어부터 이어서 한다.
"""
from __future__ import annotations

import json
from pathlib import Path

CORE = ["儿童早餐", "宝宝早餐", "小学生早餐", "5分钟早餐", "快手早餐"]

DEFAULT_KEYWORDS = CORE + [
    # 대상·상황
    "幼儿园早餐", "上学早餐", "孩子早餐吃什么", "儿童早餐食谱", "一周早餐不重样", "营养早餐 孩子",
    "10分钟早餐", "懒人早餐", "早餐简单做法",
    # 보기 좋은 것
    "可爱早餐", "卡通早餐", "造型早餐", "创意早餐 儿童", "儿童便当",
    # 요리 종류 (한국 아이에게 익숙한 것 위주)
    "吐司早餐", "早餐三明治", "儿童三明治", "宝宝松饼", "鸡蛋饼 早餐", "早餐蛋卷", "芝士早餐",
    "饭团 早餐", "香蕉早餐", "土豆早餐", "鸡蛋早餐 孩子", "早餐小饼", "燕麦早餐", "空气炸锅早餐",
]

OLD_DEFAULT = CORE  # 예전 버전이 config.json 에 저장해 둔 기본값 → 새 목록으로 바꿔 읽음


def effective(cfg_keywords: list[str] | None) -> list[str]:
    if not cfg_keywords or list(cfg_keywords) == OLD_DEFAULT:
        return list(DEFAULT_KEYWORDS)
    return list(cfg_keywords)


def rounds(keywords: list[str], size: int, start: int) -> list[list[str]]:
    """start 번째 검색어부터 한 바퀴를 size 개씩 나눈다."""
    if not keywords:
        return []
    start %= len(keywords)
    order = keywords[start:] + keywords[:start]
    size = max(1, size)
    return [order[i:i + size] for i in range(0, len(order), size)]


def load_start(path: Path) -> int:
    try:
        return int(json.loads(path.read_text(encoding="utf-8")).get("next", 0))
    except (OSError, ValueError):
        return 0


def save_start(path: Path, value: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"next": value}), encoding="utf-8")


# 검색어를 한 바퀴 다 돌았는데도 목표 편수가 안 차면, 다음 바퀴부터는 검색어 뒤에 이 말을 붙여
# 도우인이 다른 결과를 보여 주게 한다 (같은 검색어를 그대로 다시 찾으면 같은 영상만 나옴).
LAP_SUFFIXES = ["简单", "快手", "营养", "10分钟", "教程", "做法", "家常", "懒人", "一周不重样", "幼儿园",
                "小学生", "高颜值", "无油", "空气炸锅", "早饭"]


def lap_keywords(batch: list[str], lap: int) -> list[str]:
    """lap 0 은 검색어 그대로, 1 부터는 꾸밈말을 붙인다. 이미 그 말이 들어 있으면 다음 꾸밈말."""
    if lap <= 0:
        return list(batch)
    out = []
    for i, k in enumerate(batch):
        for j in range(len(LAP_SUFFIXES)):
            suf = LAP_SUFFIXES[(lap - 1 + j) % len(LAP_SUFFIXES)]
            if suf not in k:
                out.append(f"{k} {suf}")
                break
        else:
            out.append(k)
    return out
