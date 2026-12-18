"""도우인 아이 아침요리 영상 수집기 명령줄.

    python -m douyin_collector login              # 처음 한 번: 도우인 로그인
    python -m douyin_collector login --cookies cookies.txt   # 또는 쿠키 파일로 로그인
    python -m douyin_collector search             # 키워드 검색 → data/collected.jsonl
    python -m douyin_collector select             # 선별 → data/candidates.csv
    python -m douyin_collector download           # 70점 이상 중 상위 20편 다운로드
    python -m douyin_collector run                # 위 세 단계를 한 번에
    python -m douyin_collector ui                 # 웹 화면에서 실행하고 진행 상황 보기
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from . import browser, keywords, store
from .scoring import Rules, rank
from .checks import make_checker

DEFAULT_KEYWORDS = keywords.DEFAULT_KEYWORDS


def _load_config(path: Path) -> dict:
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {}


def _keywords(args, cfg) -> list[str]:
    if args.keywords:
        return args.keywords
    return keywords.effective(cfg.get("keywords"))


def cmd_login(args, cfg) -> None:
    if args.cookies:
        from . import cookies

        cookies.import_into_profile(args.cookies.read_text(encoding="utf-8", errors="replace"),
                                    args.profile, args.channel)
        return
    browser.login(args.profile, args.channel)


def cmd_search(args, cfg) -> None:
    kws = _keywords(args, cfg)
    found = browser.search(
        kws, args.profile,
        max_per_keyword=args.max_per_keyword,
        headless=args.headless, channel=args.channel,
        raw_dir=args.data / "raw" if args.save_raw else None,
    )
    collected_path = args.data / "collected.jsonl"
    collected = store.load_collected(collected_path)
    added = store.merge(collected, found)
    store.save_collected(collected_path, collected)
    print(f"이번에 {len(found)}개 확인, 새 영상 {added}개. 누적 {len(collected)}개 → {collected_path}")


def cmd_select(args, cfg) -> list:
    collected = store.load_collected(args.data / "collected.jsonl")
    if not collected:
        raise SystemExit("수집된 영상이 없습니다. 먼저 search 를 실행하세요.")
    rules = Rules.from_dict(cfg.get("rules", {}))
    manual = store.load_manual_scores(args.data / "manual_scores.csv")
    from .download import Archive

    for vid in store.load_deleted(args.data / "deleted.json"):
        collected.pop(vid, None)
    out_dir = getattr(args, "out", None) or Path("downloads")
    videos, n_done, n_dup = store.dedupe(list(collected.values()), Archive(out_dir / "archive.txt").ids)
    if n_done or n_dup:
        print(f"이미 받은 영상 {n_done}개, 중복 영상 {n_dup}개는 후보에서 뺍니다.")
    judged = rank(videos, rules, manual)
    out = args.data / "candidates.csv"
    store.save_candidates(out, judged)
    passed = [j for j in judged if j.passed]
    print(f"{len(judged)}개 중 {len(passed)}개 통과 → {out}")
    for j in passed[:10]:
        print(f"  {j.score:5.1f}점  ♥{j.video.digg_count:>8,}  {j.video.duration_s:>4.0f}s  {j.video.title[:40]}")
    return passed


def cmd_download(args, cfg, passed=None) -> None:
    from .download import download, make_fetcher

    if passed is None:
        passed = cmd_select(args, cfg)
    top = args.top or Rules.from_dict(cfg.get("rules", {})).top_n
    # 중앙 자막으로 빠지는 영상이 있으니 통과한 후보 전체를 순서대로 넘기고, top 편이 모이면 멈춘다
    targets = [j.video for j in passed]
    if not targets:
        print("다운로드할 영상이 없습니다.")
        return
    checker = make_checker(cfg, args.data)
    with make_fetcher(cfg, args.profile, args.channel, args.data, sleep=args.sleep) as fetcher:
        n = download(targets, args.out, top, fetcher, checker=checker)
    print(f"다운로드 완료 {n}편 → {args.out}")


def cmd_shortcut(args, cfg) -> None:
    from . import shortcut

    shortcut.create(args.data, force=args.force)


def cmd_ui(args, cfg) -> None:
    from .ui import App, serve

    app = App(args.data, args.out, args.profile, args.channel, args.config, DEFAULT_KEYWORDS)
    serve(app, port=args.port, open_browser=not args.no_browser)


def cmd_run(args, cfg) -> None:
    """목표 편수가 모일 때까지 검색어 묶음을 바꿔 가며 검색 → 선별 → 다운로드 (웹 화면과 같은 흐름)."""
    from .ui import App

    app = App(args.data, args.out, args.profile, args.channel, args.config, DEFAULT_KEYWORDS)
    app.log = lambda msg: print(msg, flush=True)  # 명령창에서는 화면 기록 없이 출력만
    if args.keywords or args.top:
        app.save_settings(args.keywords, args.top)
    if not args.profile.exists():
        browser.login(args.profile, args.channel)
    app._run("all")
    if app.error:
        raise SystemExit(1)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="douyin_collector", description="도우인 아이 아침요리 영상 수집기")
    ap.add_argument("--config", type=Path, default=Path("config.json"), help="설정 파일 (없으면 기본값)")
    ap.add_argument("--profile", type=Path, default=Path(".douyin_profile"), help="브라우저 로그인 프로필 폴더")
    ap.add_argument("--channel", default=None, help="PC 에 설치된 브라우저 사용: msedge 또는 chrome")
    ap.add_argument("--data", type=Path, default=Path("data"), help="수집 결과 폴더")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("login", help="도우인 로그인 (처음 한 번)")
    p.add_argument("--cookies", type=Path, help="QR 대신 가지고 있는 쿠키 파일(cookies.txt / JSON)로 로그인")
    for name in ("search", "run"):
        p = sub.add_parser(name, help="키워드 검색" if name == "search" else "검색+선별+다운로드")
        p.add_argument("-k", "--keywords", nargs="+", help="검색어 (기본: 설정 파일 또는 기본 목록)")
        p.add_argument("--max-per-keyword", type=int, default=60)
        p.add_argument("--headless", action="store_true", help="브라우저 창 숨김 (캡차가 뜨면 풀 수 없음)")
        p.add_argument("--save-raw", action="store_true", help="API 원본 응답 저장 (문제 해결용)")
    sub.add_parser("select", help="수집한 영상 선별")
    p = sub.add_parser("shortcut", help="바탕화면에 실행 아이콘 만들기 (Windows)")
    p.add_argument("--force", action="store_true", help="이미 만든 적이 있어도 다시 만들기")
    p = sub.add_parser("ui", help="웹 화면으로 실행·진행 상황 보기")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--no-browser", action="store_true", help="브라우저를 자동으로 열지 않음")
    p.add_argument("--out", type=Path, default=Path("downloads"))
    for name in ("download", "run"):
        p = sub.choices[name] if name in sub.choices else sub.add_parser(name, help="선별된 영상 다운로드")
        p.add_argument("--top", type=int, default=None, help="통과한 영상 중 상위 몇 편을 받을지 (기본 20)")
        p.add_argument("--out", type=Path, default=Path("downloads"))
        p.add_argument("--sleep", type=float, default=3.0, help="영상 사이 대기 초")

    args = ap.parse_args(argv)
    cfg = _load_config(args.config)
    {"login": cmd_login, "search": cmd_search, "select": cmd_select, "ui": cmd_ui, "shortcut": cmd_shortcut,
     "download": cmd_download, "run": cmd_run}[args.cmd](args, cfg)


if __name__ == "__main__":
    main()
