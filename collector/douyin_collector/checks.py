"""받은 영상 검사 묶음: 영상 중간에 사람(얼굴) → 중국어 자막(화면 중앙, 또는 위·아래 여러 곳) 순서로 검사한다.

하나라도 걸리면 그 영상은 제외(downloads/_rejected/)하고 다음 후보를 받는다.
"""
from __future__ import annotations

from pathlib import Path




class VideoChecks:
    def __init__(self, checkers: list):
        self.checkers = checkers

    def check(self, path: Path) -> tuple[bool, str, str]:
        """(제외?, 설명, 제외 사유 종류)"""
        details = []
        for c in self.checkers:
            found, detail, *rest = c.check(path)
            if found:
                return True, detail, (rest[0] if rest and rest[0] else c.kind)
            details.append(detail)
        return False, " · ".join(details), ""


def make_checker(cfg: dict, data: Path, log=print) -> VideoChecks | None:
    from .person import PersonChecker, PersonRules
    from .subtitle import CenterTextChecker, CenterTextRules

    checkers = []
    pr = PersonRules.from_dict(cfg.get("person", {}))
    if pr.enabled:
        try:
            checkers.append(PersonChecker(pr, data / "models", log=log))
        except Exception as e:  # noqa: BLE001
            log(f"[경고] 사람 검사를 건너뜁니다: {str(e)[:150]}")
    ct = CenterTextRules.from_dict(cfg.get("center_text", {}))
    if ct.enabled:
        try:
            checkers.append(CenterTextChecker(ct))
        except ImportError:
            log("[경고] rapidocr 가 없어 중앙 자막 검사를 건너뜁니다:  python -m pip install -r requirements.txt")
    return VideoChecks(checkers) if checkers else None
