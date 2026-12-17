"""영상 중간에 사람이 나오는 영상을 찾아낸다.

사용자 기준: 영상 처음과 마지막에 나오는 사람은 괜찮고, 중간에 사람이 나오면 제외.
요리 영상은 거의 모두 손이 나오므로 '사람'은 얼굴이 보이는 경우로 본다(손만 나오는 건 통과).

내려받은 영상의 중간 구간(기본 15%~85%)에서 프레임을 고르게 뽑아 얼굴을 찾는다.
얼굴 찾기는 OpenCV 의 YuNet 모델(약 230KB, MIT 라이선스)을 쓰며, 처음 한 번
data/models/ 에 내려받는다. 받지 못하면 OpenCV 4 의 Haar 얼굴 검출기로 대신하고, 그것도 없으면 사람 검사를 건너뛴다.
기준값은 모두 추정치이며 config.json 의 "person" 으로 바꿀 수 있다.
"""
from __future__ import annotations

import hashlib
import urllib.request
from dataclasses import dataclass
from pathlib import Path

MODEL_NAME = "face_detection_yunet_2023mar.onnx"
MODEL_URLS = (
    "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_detection_yunet/" + MODEL_NAME,
    "https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/" + MODEL_NAME,
)
MODEL_SHA256 = "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"


@dataclass
class PersonRules:
    enabled: bool = True
    skip_start: float = 0.15   # 앞부분(인트로)은 검사하지 않음: 영상 길이의 비율
    skip_end: float = 0.15     # 뒷부분(마무리)도 검사하지 않음
    samples: int = 8           # 중간 구간에서 검사할 프레임 수
    min_score: float = 0.8     # 얼굴 판정 신뢰도 하한
    min_face: float = 0.05     # 얼굴 너비가 화면 너비의 이 비율 이상일 때만 (아주 작은 배경 얼굴 무시)
    min_frames: int = 2        # 이만큼의 프레임에서 얼굴이 보이면 제외

    @classmethod
    def from_dict(cls, d: dict) -> "PersonRules":
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})


def ensure_model(model_dir: Path, log=print) -> Path | None:
    path = model_dir / MODEL_NAME
    if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == MODEL_SHA256:
        return path
    log("얼굴 찾기 모델을 처음 한 번 내려받습니다 (약 230KB)…")
    err = ""
    for url in MODEL_URLS:
        try:
            with urllib.request.urlopen(url, timeout=30) as r:
                data = r.read()
            if hashlib.sha256(data).hexdigest() != MODEL_SHA256:
                raise ValueError("받은 모델 파일이 예상과 다릅니다")
            model_dir.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            return path
        except Exception as e:  # noqa: BLE001
            err = str(e)[:120]
    log(f"[경고] 얼굴 찾기 모델을 받지 못했습니다: {err}")
    return None


class PersonChecker:
    kind = "person"

    def __init__(self, rules: PersonRules | None = None, model_dir: Path | None = None, log=print):
        import cv2

        self.rules = rules or PersonRules()
        model = ensure_model(model_dir, log) if model_dir else None
        self._yunet = None
        self._haar = None
        if model:
            self._yunet = cv2.FaceDetectorYN.create(str(model), "", (320, 320), self.rules.min_score, 0.3, 5000)
        elif hasattr(cv2, "CascadeClassifier"):  # OpenCV 4 에만 있음
            self._haar = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
        else:
            raise RuntimeError("얼굴 찾기 모델이 없어 사람 검사를 할 수 없습니다 (인터넷 연결 확인)")

    def _frames(self, path: Path):
        import cv2

        r = self.rules
        cap = cv2.VideoCapture(str(path))
        try:
            n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            if n <= 0:
                return
            lo, hi = r.skip_start, 1.0 - r.skip_end
            k = max(1, r.samples)
            for i in range(k):
                pos = int(n * (lo + (hi - lo) * (i + 0.5) / k))
                cap.set(cv2.CAP_PROP_POS_FRAMES, pos)
                ok, frame = cap.read()
                if ok:
                    yield pos / n, frame
        finally:
            cap.release()

    def faces(self, frame) -> int:
        """프레임에서 기준 크기 이상인 얼굴 수."""
        import cv2

        h, w = frame.shape[:2]
        if w > 640:  # 속도를 위해 줄임
            s = 640 / w
            frame = cv2.resize(frame, (640, max(1, int(h * s))), interpolation=cv2.INTER_AREA)
            h, w = frame.shape[:2]
        min_w = self.rules.min_face * w
        if self._yunet is not None:
            self._yunet.setInputSize((w, h))
            _, found = self._yunet.detect(frame)
            if found is None:
                return 0
            return sum(1 for f in found if f[2] >= min_w and f[-1] >= self.rules.min_score)
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        found = self._haar.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=8,
                                            minSize=(int(min_w), int(min_w)))
        return len(found)

    def check(self, path: Path) -> tuple[bool, str]:
        """(중간에 사람 있음?, 설명)"""
        hits: list[str] = []
        seen = 0
        for at, frame in self._frames(path):
            seen += 1
            if self.faces(frame):
                hits.append(f"{int(at * 100)}%")
        if seen == 0:
            return False, "프레임을 읽지 못해 검사 못 함"
        found = len(hits) >= self.rules.min_frames
        detail = f"중간 {seen}장 중 {len(hits)}장에서 얼굴" + (f" (영상 {', '.join(hits[:4])} 지점)" if hits else "")
        return found, detail
