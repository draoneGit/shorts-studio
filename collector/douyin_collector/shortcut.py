"""바탕화면에 '도우인 수집기' 실행 아이콘(바로가기)을 만든다 (Windows).

run.bat 이 처음 실행될 때 한 번 만든다. 지운 뒤에 다시 만들려면  run.bat shortcut
아이콘 그림은 패키지에 든 icon.ico(아침 프라이팬 + 재생 버튼)를 data/douyin_collector.ico 로 복사해 쓴다.
없으면 간단한 주황 재생 아이콘을 직접 그린다.
"""
from __future__ import annotations

import base64
import hashlib
import struct
import subprocess
import sys
from pathlib import Path

NAME = "도우인 수집기"
COLLECTOR_DIR = Path(__file__).resolve().parents[1]
PACKAGE_ICON = Path(__file__).resolve().parent / "icon.ico"


def make_icon(path: Path) -> Path:
    """주황 원 + 흰 재생 삼각형 아이콘 (PNG 를 담은 .ico)."""
    import cv2
    import numpy as np

    s = 256
    img = np.zeros((s, s, 4), np.uint8)
    cv2.circle(img, (s // 2, s // 2), 120, (40, 120, 255, 255), -1, cv2.LINE_AA)
    tri = np.array([[100, 70], [100, 186], [192, 128]], np.int32)
    cv2.fillPoly(img, [tri], (255, 255, 255, 255), cv2.LINE_AA)
    ok, png = cv2.imencode(".png", img)
    if not ok:
        raise RuntimeError("아이콘 그림을 만들지 못했습니다")
    data = png.tobytes()
    header = struct.pack("<HHH", 0, 1, 1) + struct.pack("<BBBBHHII", 0, 0, 0, 0, 1, 32, len(data), 22)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(header + data)
    return path


def install_icon(data: Path) -> Path | None:
    """바로가기가 가리키는 아이콘 파일을 최신 그림으로 맞춘다 (이미 만든 바로가기도 새 그림으로 바뀜)."""
    dest = data / "douyin_collector.ico"
    try:
        if PACKAGE_ICON.exists():
            new = PACKAGE_ICON.read_bytes()
            if not dest.exists() or dest.read_bytes() != new:
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(new)
            return dest
        return make_icon(dest)
    except Exception:  # noqa: BLE001 - 아이콘 그림이 없어도 바로가기는 만든다
        return None


def _ps_quote(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def powershell_script(target: Path, workdir: Path, icon: Path | None, name: str = NAME) -> str:
    lines = [
        "$d = [Environment]::GetFolderPath('Desktop')",
        f"$l = Join-Path $d ({_ps_quote(name)} + '.lnk')",
        "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($l)",
        f"$s.TargetPath = {_ps_quote(str(target))}",
        f"$s.WorkingDirectory = {_ps_quote(str(workdir))}",
        f"$s.Description = {_ps_quote('도우인 아이 아침요리 영상 수집기 실행')}",
    ]
    if icon:
        lines.append(f"$s.IconLocation = {_ps_quote(str(icon) + ',0')}")
    lines += ["$s.Save()", "Write-Output $l"]
    return "\n".join(lines)


def create(data: Path, force: bool = False, log=print) -> Path | None:
    """바탕화면 바로가기를 만든다. 한 번 만든 뒤에는 force 이거나 아이콘 그림이 바뀌었을 때만 다시 만든다."""
    if sys.platform != "win32":
        log("바탕화면 아이콘은 Windows 에서만 만듭니다.")
        return None
    icon = install_icon(data)
    stamp = hashlib.sha256(icon.read_bytes()).hexdigest()[:16] if icon else "1"
    marker = data / ".shortcut_made"
    # 한 번 만든 뒤에는 다시 만들지 않는다. 단 아이콘 그림이 바뀌면 한 번 다시 저장해 새 그림이 보이게 한다.
    if marker.exists() and not force and marker.read_text(encoding="utf-8").strip() == stamp:
        return None
    script = powershell_script(COLLECTOR_DIR / "run.bat", COLLECTOR_DIR, icon)
    enc = base64.b64encode(script.encode("utf-16-le")).decode()
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-EncodedCommand", enc],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    if r.returncode != 0:
        log("[경고] 바탕화면 아이콘을 만들지 못했습니다: " + (r.stderr or r.stdout).strip()[:200])
        return None
    data.mkdir(parents=True, exist_ok=True)
    marker.write_text(stamp, encoding="utf-8")
    log(f"바탕화면에 '{NAME}' 아이콘을 만들었습니다. 다음부터는 그 아이콘을 더블클릭하세요.")
    return Path(r.stdout.strip().splitlines()[-1]) if r.stdout.strip() else None
