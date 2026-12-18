"""수집 결과 저장: 전체 기록(JSONL)과 선별 결과(CSV)."""
from __future__ import annotations

import csv
import json
import re
from dataclasses import fields
from pathlib import Path

from .parse import Video
from .scoring import Judged

_VIDEO_FIELDS = {f.name for f in fields(Video)}


def load_collected(path: Path) -> dict[str, Video]:
    out: dict[str, Video] = {}
    if path.exists():
        # splitlines() 는 제목 안의 U+2028 같은 특수 줄바꿈 문자에서도 잘라 버려 JSON 이 깨진다.
        # 저장할 때 줄 구분은 '\n' 하나뿐이므로 그것으로만 나눈다.
        for line in path.read_text(encoding="utf-8").split("\n"):
            if not line.strip():
                continue
            try:
                d = json.loads(line)
            except ValueError:
                continue  # 깨진 줄 하나 때문에 전체가 멈추지 않게
            v = Video(**{k: d[k] for k in d if k in _VIDEO_FIELDS})
            out[v.aweme_id] = v
    return out


def save_collected(path: Path, videos: dict[str, Video]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        for v in videos.values():
            f.write(json.dumps(v.__dict__) + "\n")  # ASCII 로 저장: 특수 줄바꿈 문자도 \uXXXX 로 남음
    tmp.replace(path)


def merge(existing: dict[str, Video], new: list[Video]) -> int:
    """새로 찾은 영상을 합친다. 이미 있던 영상은 최신 통계로 갱신. 새 영상 수를 돌려줌."""
    added = 0
    for v in new:
        if v.aweme_id not in existing:
            added += 1
        existing[v.aweme_id] = v
    return added


def save_candidates(path: Path, judged: list[Judged]) -> None:
    """엑셀에서 바로 열리도록 UTF-8 BOM CSV. 'url', 'category' 열은 다운로드 도구 입력과 호환."""
    path.parent.mkdir(parents=True, exist_ok=True)
    cols = ["passed", "score", "재료", "인기", "아이입맛", "간단함", "비주얼", "편집",
            "url", "category", "title", "author_name", "duration_s",
            "digg_count", "collect_count", "share_count", "comment_count", "play_count",
            "width", "height", "create_time", "hashtags", "keyword", "aweme_id", "reasons"]
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for j in judged:
            row = j.to_row()
            row["category"] = j.video.keyword
            w.writerow(row)


def load_manual_scores(path: Path) -> dict[str, dict]:
    """사람이 매긴 비주얼(0~20)·편집(0~10) 점수. 열: aweme_id, visual, edit"""
    out: dict[str, dict] = {}
    if path.exists():
        with path.open(encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                aid = (row.get("aweme_id") or "").strip()
                if aid:
                    out[aid] = {k: (row.get(k) or "").strip() for k in ("visual", "edit")}
    return out


def load_deleted(path: Path) -> set[str]:
    """사용자가 화면에서 삭제한 후보 id. 다시 검색해도 목록·선별·다운로드에 나오지 않는다."""
    try:
        return {str(x) for x in json.loads(path.read_text(encoding="utf-8"))}
    except (OSError, ValueError, TypeError):
        return set()


def save_deleted(path: Path, ids: set[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(sorted(ids)), encoding="utf-8")
    tmp.replace(path)


_HASHTAG = re.compile(r"#\S+")
_KEY_DROP = re.compile(r"[\s\W_]+")


def content_key(v: Video) -> str:
    """같은 영상(다시 올린 것 포함)을 알아보는 열쇠: 해시태그·기호를 뺀 제목 앞부분 + 길이(초).
    제목이 거의 없으면 영상 ID 를 쓴다."""
    t = _KEY_DROP.sub("", _HASHTAG.sub("", v.title or "")).lower()[:30]
    if len(t) < 6:
        return "id:" + v.aweme_id
    return f"{t}|{round(v.duration_s or 0)}"


def dedupe(videos: list[Video], done_ids: set[str]) -> tuple[list[Video], int, int]:
    """이미 받았거나 제외한 영상(done_ids)과 그 영상과 같은 영상, 후보끼리 겹치는 영상을 뺀다.

    반환: (남은 영상, 이미 받은 영상 때문에 뺀 수, 중복이라 뺀 수). 겹치면 좋아요가 많은 쪽을 남긴다.
    """
    by_id = {v.aweme_id: v for v in videos}
    done_keys = {content_key(by_id[i]) for i in done_ids if i in by_id}
    n_done = n_dup = 0
    best: dict[str, Video] = {}
    for v in videos:
        if v.aweme_id in done_ids:
            n_done += 1
            continue
        k = content_key(v)
        if k in done_keys:
            n_dup += 1
            continue
        cur = best.get(k)
        if cur is None:
            best[k] = v
        else:
            n_dup += 1
            if v.digg_count > cur.digg_count:
                best[k] = v
    return list(best.values()), n_done, n_dup
