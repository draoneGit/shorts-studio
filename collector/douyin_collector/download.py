"""선별된 영상을 yt-dlp 로 내려받는다.

yt-dlp 의 Douyin 추출기는 영상 URL 하나씩만 받고, 신선한 도우인 쿠키가 필요하다.
쿠키는 로그인한 프로필에서 cookies.txt 로 뽑아 넘긴다.

checker 가 있으면 받은 영상을 바로 검사해서, 화면 중앙에 중국어 자막이 있는 영상은
downloads/_rejected/ 로 옮기고 다음 후보를 받는다. 통과한 영상이 want 편이 될 때까지 계속한다.
"""
from __future__ import annotations

import csv
import datetime as dt
import shutil
from pathlib import Path

from .parse import Video

LOG_FIELDS = ["downloaded_at", "aweme_id", "url", "author_name", "title", "keyword",
              "file_path", "status", "detail"]


def _move_rejected(fp: Path, out: Path) -> Path:
    dest_dir = out / "_rejected"
    dest_dir.mkdir(parents=True, exist_ok=True)
    for p in fp.parent.glob(fp.stem + ".*"):  # 영상 + .info.json
        shutil.move(str(p), str(dest_dir / p.name))
    return dest_dir / fp.name


def download(videos: list[Video], out: Path, cookiefile: Path | None, want: int,
             sleep: float = 3.0, checker=None, log=print, on_event=None) -> int:
    """on_event('download', row) 로 영상 하나 끝날 때마다 결과를 알린다."""
    try:
        import yt_dlp
    except ImportError as e:
        raise SystemExit("yt-dlp 가 필요합니다:  python -m pip install -U yt-dlp") from e

    out.mkdir(parents=True, exist_ok=True)
    opts = {
        "outtmpl": str(out / "%(uploader|unknown).40B_%(id)s.%(ext)s"),
        "download_archive": str(out / "archive.txt"),  # 이미 받은(또는 제외한) ID 는 건너뜀
        "writeinfojson": True,
        "noplaylist": True,
        "retries": 3,
        "sleep_interval": sleep,
        "max_sleep_interval": sleep * 2,
        "format": "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/b",
        "merge_output_format": "mp4",
        "quiet": True,
        "no_warnings": True,
    }
    if cookiefile:
        opts["cookiefile"] = str(cookiefile)

    log_path = out / "download_log.csv"
    new_log = not log_path.exists()
    ok = rejected = 0
    with log_path.open("a", encoding="utf-8-sig", newline="") as f, yt_dlp.YoutubeDL(opts) as ydl:
        w = csv.DictWriter(f, fieldnames=LOG_FIELDS)
        if new_log:
            w.writeheader()
        for i, v in enumerate(videos, 1):
            if ok >= want:
                break
            log(f"[후보 {i}/{len(videos)} · 확보 {ok}/{want}] {v.url}  {v.title[:40]}")
            row = {"downloaded_at": dt.datetime.now().isoformat(timespec="seconds"),
                   "aweme_id": v.aweme_id, "url": v.url, "author_name": v.author_name,
                   "title": v.title[:200], "keyword": v.keyword}
            try:
                info = ydl.extract_info(v.url, download=True)
                files = [d.get("filepath") for d in (info or {}).get("requested_downloads") or [] if d.get("filepath")]
                if not files:
                    row["status"] = "skipped_already_downloaded"
                    log("   이미 받았거나 제외했던 영상 → 건너뜀")
                else:
                    fp = Path(files[0])
                    found, detail = checker.check(fp) if checker else (False, "")
                    row["detail"] = detail
                    if found:
                        moved = _move_rejected(fp, out)
                        row.update(file_path=str(moved), status="rejected_center_subtitle")
                        rejected += 1
                        log(f"   제외 (화면 중앙 중국어 자막): {detail}")
                    else:
                        row.update(file_path=str(fp), status="ok")
                        ok += 1
                        log(f"   저장: {fp}")
            except Exception as e:  # noqa: BLE001 - 한 영상 실패가 전체를 멈추지 않게
                msg = str(e).splitlines()[0][:200]
                row["status"] = f"failed: {msg}"
                log(f"   실패: {msg}")
                if "cookies" in msg.lower():
                    log("   → 쿠키가 만료됐을 수 있습니다. 'run.bat login' 을 다시 실행하세요.")
            w.writerow(row)
            f.flush()
            if on_event:
                on_event("download", dict(row, accepted=ok, want=want))
    if ok < want:
        log(f"후보가 모자라 {ok}편만 확보했습니다 (중앙 자막으로 제외 {rejected}편). 검색어를 늘려 보세요.")
    elif rejected:
        log(f"중앙 자막으로 {rejected}편 제외 → {out / '_rejected'}")
    return ok
