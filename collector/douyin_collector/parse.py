"""도우인 검색 API 응답(JSON)에서 영상 메타데이터를 뽑아내는 순수 함수들.

브라우저가 받는 응답을 그대로 읽기 때문에 서명(a_bogus 등)을 직접 만들 필요가 없다.
응답 구조는 도우인이 자주 바꾸므로, 특정 경로에 의존하지 않고
'aweme_id 와 statistics 를 가진 dict' 를 재귀적으로 찾아낸다.
"""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import asdict, dataclass, field
from typing import Any, Iterator

# 검색 결과를 주는 것으로 알려진 API 경로 (2026-12 기준 추정, 바뀌면 여기만 고치면 됨)
SEARCH_API_HINTS = (
    "/aweme/v1/web/search/item/",            # '영상' 탭
    "/aweme/v1/web/general/search/single/",  # '종합' 탭
    "/aweme/v1/web/general/search/stream/",
)


@dataclass
class Video:
    aweme_id: str
    url: str
    title: str
    author_name: str = ""
    author_id: str = ""
    author_sec_uid: str = ""
    create_time: str = ""          # ISO 날짜시간 (UTC)
    duration_s: float = 0.0
    width: int = 0
    height: int = 0
    play_count: int = 0            # 도우인 웹은 보통 0 으로 줌 (비공개)
    digg_count: int = 0            # 좋아요
    comment_count: int = 0
    collect_count: int = 0         # 저장(즐겨찾기)
    share_count: int = 0
    hashtags: list[str] = field(default_factory=list)
    cover_url: str = ""
    keyword: str = ""              # 어떤 검색어로 찾았는지

    @property
    def is_vertical(self) -> bool:
        return self.height > self.width > 0

    def to_row(self) -> dict[str, Any]:
        row = asdict(self)
        row["hashtags"] = " ".join(f"#{t}" for t in self.hashtags)
        return row


def is_search_api(url: str) -> bool:
    return any(h in url for h in SEARCH_API_HINTS)


_LINE_BREAKS = re.compile(r"[\r\n\u2028\u2029\x0b\x0c\x1c-\x1e\x85]+")


def _one_line(s: str) -> str:
    """제목을 한 줄로. 도우인 제목에는 U+2028 같은 특수 줄바꿈이 섞여 있을 때가 있다."""
    return _LINE_BREAKS.sub(" ", s).strip()


def _int(v: Any) -> int:
    try:
        return int(v or 0)
    except (TypeError, ValueError):
        return 0


def _iter_aweme_dicts(node: Any) -> Iterator[dict]:
    if isinstance(node, dict):
        if node.get("aweme_id") and isinstance(node.get("statistics"), dict):
            yield node
            return
        for v in node.values():
            yield from _iter_aweme_dicts(v)
    elif isinstance(node, list):
        for v in node:
            yield from _iter_aweme_dicts(v)


def aweme_to_video(a: dict, keyword: str = "") -> Video | None:
    # aweme_type 0/4/51/55/61 등은 영상, 68 은 사진 묶음(图文) → 제외
    if a.get("images") or a.get("aweme_type") == 68:
        return None
    vid = str(a["aweme_id"])
    stats = a.get("statistics") or {}
    author = a.get("author") or {}
    video = a.get("video") or {}
    dur = video.get("duration") or a.get("duration") or 0
    # duration 은 보통 밀리초. 1000 미만이면 초 단위로 본다.
    dur_s = dur / 1000 if dur >= 1000 else float(dur)
    ct = _int(a.get("create_time"))
    tags = [t.get("hashtag_name") for t in a.get("text_extra") or [] if t.get("hashtag_name")]
    cover = ((video.get("cover") or {}).get("url_list") or [""])[0]
    return Video(
        aweme_id=vid,
        url=f"https://www.douyin.com/video/{vid}",
        title=_one_line(a.get("desc") or ""),
        author_name=author.get("nickname") or "",
        author_id=str(author.get("uid") or ""),
        author_sec_uid=author.get("sec_uid") or "",
        create_time=dt.datetime.fromtimestamp(ct, dt.timezone.utc).isoformat() if ct else "",
        duration_s=round(dur_s, 1),
        width=_int(video.get("width")),
        height=_int(video.get("height")),
        play_count=_int(stats.get("play_count")),
        digg_count=_int(stats.get("digg_count")),
        comment_count=_int(stats.get("comment_count")),
        collect_count=_int(stats.get("collect_count")),
        share_count=_int(stats.get("share_count")),
        hashtags=tags,
        cover_url=cover,
        keyword=keyword,
    )


def videos_from_response(payload: Any, keyword: str = "") -> list[Video]:
    """검색 응답 하나에서 영상 목록을 뽑는다. 합집(mix) 카드 안의 영상도 포함."""
    out: list[Video] = []
    seen: set[str] = set()
    for a in _iter_aweme_dicts(payload):
        v = aweme_to_video(a, keyword)
        if v and v.aweme_id not in seen:
            seen.add(v.aweme_id)
            out.append(v)
    return out
