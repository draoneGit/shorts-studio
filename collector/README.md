# 도우인 아이 아침요리 영상 수집기 (1차 버전)

도우인에서 `儿童早餐`, `宝宝早餐` 같은 키워드로 영상을 검색해 메타데이터를 모으고,
한국 아이들에게 맞을 만한 영상을 1차로 걸러서 내려받습니다.

## 동작 방식

1. **검색**: Playwright 로 실제 브라우저를 띄워 도우인 검색 페이지를 엽니다.
   페이지가 받는 검색 API 응답(JSON)을 그대로 읽어서 제목, 작성자, 길이, 해상도,
   좋아요·댓글·저장·공유 수, 해시태그를 저장합니다. 도우인 서명(a_bogus)을 직접 만들지 않아서
   도우인이 서명 방식을 바꿔도 덜 깨집니다.
2. **선별**: 길이, 세로 영상 여부, 최소 좋아요, 제외어(매운맛·술·광고)로 거르고 점수를 매깁니다.
3. **다운로드**: 통과한 상위 N개를 yt-dlp 로 내려받습니다. 쿠키는 로그인한 브라우저 프로필에서 자동으로 뽑습니다.

## 가장 쉬운 방법: run.bat 더블클릭

`collector` 폴더의 **run.bat** 을 더블클릭하면 아래를 한 번에 합니다.

1. 필요한 패키지가 없으면 설치 (`python -m pip` 사용)
2. 처음 실행이면 Edge 창을 열어 도우인 로그인 (QR 스캔)
3. 검색 → 선별 → 상위 10개 다운로드, 끝나면 `downloads` 폴더를 엽니다

PC 에 설치된 Edge 를 쓰므로 별도 브라우저(크로미움)를 받지 않습니다.
받을 개수를 바꾸려면 명령창에서 `run.bat 20`, 다시 로그인하려면 `run.bat login` 을 실행합니다.

## 직접 설치 (Windows PowerShell)

```powershell
cd collector
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python -m playwright install chromium   # 또는 아래 --channel msedge 사용
```

ffmpeg 가 있으면 영상·음성이 분리된 경우에도 mp4 하나로 합쳐집니다 (`winget install ffmpeg`).

## 사용법

```powershell
python -m douyin_collector login                 # 처음 한 번: 창이 뜨면 도우인 앱으로 QR 스캔
python -m douyin_collector search                # 기본 키워드 검색 → data\collected.jsonl
python -m douyin_collector select                # 선별 → data\candidates.csv (엑셀로 열림)
python -m douyin_collector download --top 10     # 통과한 상위 10개 → downloads\
python -m douyin_collector run --top 10          # 검색+선별+다운로드 한 번에
```

- 검색어 직접 지정: `search -k 儿童早餐 宝宝辅食`
- Edge 를 그대로 쓰기: `--channel msedge` (모든 명령에 같은 값을 주세요)
- 캡차(인증) 화면이 뜨면 브라우저 창에서 풀고 터미널에서 Enter 를 누르면 계속됩니다.
- 결과가 0개로 나오면 `search --save-raw` 로 돌려 `data\raw\` 의 응답을 확인하세요.

## 설정

`config.example.json` 을 `config.json` 으로 복사해 검색어와 기준을 바꿉니다.

| 항목 | 기본값 | 뜻 |
|---|---|---|
| `min_duration_s` / `max_duration_s` | 10 / 90 | 영상 길이(초) 범위 |
| `require_vertical` | true | 세로(9:16) 영상만 |
| `min_likes` | 1000 | 최소 좋아요 |
| `min_score` | 50 | 최소 점수 (100점 만점) |
| `kid_words` / `exclude_words` | 코드 참고 | 가산 키워드 / 제외 키워드 |

점수 = 인기(0~60, 좋아요+저장×2+공유×2+댓글의 로그) + 아이·간단 키워드(0~25) + 짧음(0~15).
가중치는 모두 추정값이며, 화면 구성이나 아이 얼굴 노출 같은 항목은 사람이 영상을 보고 판단해야 합니다.

## 알려진 제약

- 도우인 웹은 조회수(`play_count`)를 보통 0 으로 줍니다. 그래서 인기는 좋아요·저장·공유로 판단합니다.
- 도우인 API 경로가 바뀌면 `douyin_collector/parse.py` 의 `SEARCH_API_HINTS` 만 고치면 됩니다.
- 너무 자주 돌리면 차단될 수 있어 스크롤과 다운로드 사이에 대기 시간을 둡니다.
- 내려받은 영상을 다시 쓰기 전에 원작자 허락과 출처 표기를 확인하세요. `downloads\download_log.csv` 에 작성자와 원본 URL 이 남습니다.

## 테스트

```powershell
pip install pytest
python -m pytest tests
```
