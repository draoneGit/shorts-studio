# 도우인 아이 아침요리 영상 수집기 (1차 버전)

도우인에서 `儿童早餐`, `宝宝早餐` 같은 키워드로 영상을 검색해 메타데이터를 모으고,
한국 아이들에게 맞을 만한 영상을 1차로 걸러서 내려받습니다.

## 동작 방식

1. **검색**: Playwright 로 실제 브라우저를 띄워 도우인 검색 페이지를 엽니다.
   페이지가 받는 검색 API 응답(JSON)을 그대로 읽어서 제목, 작성자, 길이, 해상도,
   좋아요·댓글·저장·공유 수, 해시태그를 저장합니다. 도우인 서명(a_bogus)을 직접 만들지 않아서
   도우인이 서명 방식을 바꿔도 덜 깨집니다.
2. **선별**: 아래 선별 기준대로 거르고 100점 만점으로 점수를 매깁니다.
3. **다운로드**: 70점 이상 중 상위 20편을 받습니다. 로그인된 Edge 창으로 영상 페이지를 열고, 도우인이 그 페이지에 주는
   영상 주소로 바로 내려받습니다. (yt-dlp 는 도우인이 서명 없는 요청을 막아 "쿠키 만료" 오류가 나서 예비용으로만 남겼습니다.
   쓰려면 `config.json` 에 `"downloader": "ytdlp"`.)

## 가장 쉬운 방법: run.bat 더블클릭 → 웹 화면

run.bat 을 더블클릭하면 브라우저에 **진행 화면**이 열립니다 (내 PC 안에서만 열리는 주소 `http://127.0.0.1:8765`).

- 검색어와 받을 개수를 고치고 **전체 실행**, 검색+선별, 다시 선별, 다운로드만, 도우인 로그인 버튼으로 실행
- 로그인 → 검색(검색어별 진행) → 선별(통과 수) → 다운로드(확보 수) 단계가 실시간으로 보임
- 캡차가 실제로 뜨면 화면 위에 노란 안내가 뜨고, Edge 창에서 풀면 자동으로 계속
- **후보 영상** 탭: 점수와 항목별 점수, 비주얼·편집 점수를 직접 입력하면 바로 반영
- **골라 받기**: 후보 영상 왼쪽 칸에 체크하면 아래에 "선택한 영상 다운로드" 버튼이 뜸 (70점 미만도 가능, 중앙 자막 검사는 그대로 적용)
- **받은 영상** 탭: 받은 영상을 바로 재생 / **제외된 영상** 탭: 중앙 자막 등 제외 이유
- 영상 제목·설명 아래에 **한국어 번역**이 함께 표시됨 (구글 번역, 한 번 번역한 문장은 `data\\translations.json` 에 저장. 끄려면 `config.json` 에 `"translate": false`)
- **진행 기록** 탭: 전체 로그
- 작업 중에는 **⏸ 일시정지 / ▶ 다시 시작 / ■ 중지** 버튼이 뜸. 중지해도 그때까지 찾은 후보와 받은 영상은 남음

작업이 끝날 때까지 검은 명령창은 닫지 마세요. 웹 화면 없이 예전처럼 실행하려면 `run.bat cli` 를 쓰면 됩니다.

### run.bat 이 하는 일

`collector` 폴더의 **run.bat** 을 더블클릭하면 아래를 한 번에 합니다.

1. GitHub 에서 최신 코드 받기
2. 필요한 패키지가 없거나 바뀌었으면 설치 (`python -m pip` 사용)
3. 처음 한 번: 바탕화면에 **도우인 수집기** 실행 아이콘 만들기 (다음부터는 그 아이콘을 더블클릭)
4. 웹 화면 열기 (처음이면 실행할 때 Edge 로 도우인 로그인)

바탕화면 아이콘을 지웠다가 다시 만들려면 `run.bat shortcut` 을 실행하세요.

**자동 업데이트**: run.bat 은 실행할 때마다 GitHub main 의 최신 코드를 ZIP 으로 받아 덮어씁니다 (git 필요 없음).
로그인 정보(`.douyin_profile`), `data`, `downloads`, `config.json` 은 그대로 둡니다.
인터넷이 안 되면 지금 있는 코드로 그냥 실행합니다. 끄려면 run.bat 안의 `set AUTO_UPDATE=1` 을 `0` 으로 바꾸세요.

PC 에 설치된 Edge 를 쓰므로 별도 브라우저(크로미움)를 받지 않습니다.
다시 로그인하려면 웹 화면의 **도우인 로그인** 버튼이나 `run.bat login` 을 쓰면 됩니다.

### 쿠키 파일로 로그인 (QR 없이)

도우인에 로그인된 브라우저에서 쿠키를 내보낸 파일이 있으면, 웹 화면의 **쿠키 파일로 로그인** 버튼으로 골라 넣으면 됩니다.
명령창에서는 `python -m douyin_collector --channel msedge login --cookies 쿠키파일.txt`.

- 읽는 형식: Netscape `cookies.txt`(Get cookies.txt 등), JSON 내보내기(Cookie-Editor, EditThisCookie), `sessionid=...; ttwid=...` 한 줄
- 도우인 관련 도메인 쿠키만 골라 로그인 프로필(`.douyin_profile`)에 넣고, 파일 자체는 어디에도 저장하지 않습니다.
- `sessionid` 쿠키가 없거나 만료됐으면 로그인 상태가 아니므로 QR 로그인을 쓰세요.
- 쿠키 파일은 계정 비밀번호와 같습니다. 남에게 주거나 저장소에 올리지 마세요.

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
python -m douyin_collector download              # 70점 이상 중 상위 20편 → downloads\
python -m douyin_collector run                   # 검색+선별+다운로드 한 번에
```

- 검색어 직접 지정: `search -k 儿童早餐 宝宝辅食`
- Edge 를 그대로 쓰기: `--channel msedge` (모든 명령에 같은 값을 주세요)
- 웹 화면으로 실행: `python -m douyin_collector --channel msedge ui`
- 캡차(인증) 화면이 실제로 보이면 브라우저 창에서 풀면 됩니다. Enter 없이 최대 3분 기다렸다가 자동으로 계속합니다.
- 결과가 0개로 나오면 `search --save-raw` 로 돌려 `data\raw\` 의 응답을 확인하세요.

## 선별 기준

[한국 아이 취향 영상 선별 기준](https://claude.ai/artifact/E9m1aEqVksM6RNuPobrjTG) 문서(2026-12-16 확정)를 따릅니다.

**하드 필터** (하나라도 걸리면 제외): 길이 40초 미만 또는 3분 이상, 좋아요 500 미만, 가로 영상, 720p 미만,
매운맛(辣·麻辣·剁椒·小米辣·花椒·辣椒油, 단 不辣 는 통과), 광고(购物车·带货·广告), 술(料酒·啤酒·米酒).

**100점 채점**, 70점 이상 통과, 점수 높은 순으로 **20편** 다운로드.
20편이 모자라면 다음 검색어 묶음(기본 6개)으로 다시 검색 → 선별 → 다운로드를 반복합니다.
기본 검색어는 34개(`douyin_collector/keywords.py`)이고, 다음 실행은 지난번에 멈춘 검색어부터 이어서 합니다. 항목마다 만점 / 절반 / 0 세 단계입니다.

| 항목 | 점수 | 자동 판단 방법 (키워드는 모두 추정) |
|---|---|---|
| 재료 | 20 | 한국 마트 재료 2개 이상이면 만점, 중국 전용 재료(油条·腐乳 등)가 있으면 0 |
| 인기 | 20 | 같은 검색어 안에서 좋아요+저장+공유+댓글 상위 10% 만점, 하위 50% 0. 저장÷좋아요 0.3 이상이면 한 단계 위, 12개월 넘은 영상은 한 단계 아래 |
| 아이 입맛 | 15 | 익숙한 맛(吐司·芝士·饭团 등) 만점, 낯선 맛(孜然·香菜 등) 0 |
| 간단함 | 15 | 설명의 "N分钟" 이 10분 이하 만점, 30분 이상 또는 오븐·찜기 0 |
| 비주얼 | 20 | 사람이 매김. 매기기 전에는 절반(10)으로 가정 |
| 편집 적합성 | 10 | 사람이 매김. 매기기 전에는 절반(5)으로 가정 |

**영상 중간에 사람 나오는 영상 제외**: 처음과 마지막에 나오는 사람은 괜찮고, 중간에 나오면 제외합니다.
손만 나오는 장면은 통과하도록 '사람'은 얼굴이 보이는 경우로 봅니다. 영상 15%~85% 구간에서 프레임 8장을 뽑아
얼굴을 찾고(OpenCV YuNet 모델, 처음 한 번 `data\models\` 에 약 230KB 내려받음), 2장 이상에서 얼굴이 보이면
`downloads\_rejected\` 로 옮긴 뒤 다음 후보를 받습니다. 기준은 추정치이며 `config.json` 의 `person` 으로 바꿀 수 있습니다.

**화면 중앙 중국어 자막 제외**: 메타데이터로는 알 수 없어서 다운로드 직후 영상을 검사합니다.
영상 15%~85% 구간에서 프레임 6장을 뽑아 화면 전체를 OCR(RapidOCR, 중국어 모델 내장)로 읽어 높이 30~70% 띠에서
2장 이상에서 한자가 4자 이상 보이면 `downloads\_rejected\` 로 옮긴 뒤 다음 후보를 받습니다.
통과한 영상이 20편이 될 때까지 계속합니다.

**위·아래 여러 곳 중국어 자막 제외**: 같은 OCR 결과에서 글자 위치를 위(0~30%)·가운데·아래(70~100%)로 나눠,
두 곳 이상(예: 위에 제목 + 아래에 자막)에 한자가 4자 이상 있는 프레임이 2장 이상이면 제외합니다.
아래쪽 한 곳에만 있는 자막은 통과하고, '抖音' 워터마크(抖音号 등)는 세지 않습니다. 끄려면 `center_text` 의 `"multi": false`.
기준은 추정치이며 `config.json` 의 `center_text` 로 바꿀 수 있습니다 (`"enabled": false` 로 끄기).

비주얼·편집 점수를 직접 넣으려면 `data\manual_scores.csv` 를 만들어 `aweme_id,visual,edit` 열로 적고
`select` 를 다시 실행하면 됩니다. `candidates.csv` 에 항목별 점수와 이유가 함께 나옵니다.

## 설정

`config.example.json` 을 `config.json` 으로 복사해 검색어와 기준을 바꿉니다.
`min_duration_s`, `max_duration_s`, `min_likes`, `min_resolution`, `require_vertical`, `pass_score`, `top_n`, 한 번에 검색할 검색어 수 `round_size` 와
키워드 목록(`spicy_words`, `korean_mart`, `kid_familiar` 등, `douyin_collector/scoring.py` 참고)을 바꿀 수 있습니다.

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
