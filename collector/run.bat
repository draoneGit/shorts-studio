@echo off
chcp 65001 >nul
setlocal
rem ============================================================
rem  도우인 아이 아침요리 영상 수집기 - 한 번에 실행
rem  더블클릭하면: 필요한 패키지 설치 -> (처음이면) 로그인 -> 검색+선별+다운로드
rem  받을 개수 바꾸기:  run.bat 30   (기본: 70점 이상 중 상위 20편)
rem  다시 로그인하기:   run.bat login
rem ============================================================
cd /d "%~dp0"
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
set BROWSER=msedge
set TOP=

rem 파이썬 찾기 (python 이 없으면 py 런처)
set PY=python
%PY% --version >nul 2>&1 || set PY=py
%PY% --version >nul 2>&1 || (
  echo [오류] 파이썬을 찾지 못했습니다. https://www.python.org 에서 설치해 주세요.
  goto :end
)

rem 패키지가 없을 때만 설치 (pip.exe 대신 python -m pip 사용)
%PY% -c "import playwright, yt_dlp, rapidocr, cv2" >nul 2>&1 || (
  echo [설치] 필요한 패키지 설치 중... - 처음 한 번, 몇 분 걸릴 수 있음
  %PY% -m pip install -r requirements.txt || goto :fail
)

if /i "%~1"=="login" goto :login
if not "%~1"=="" set TOP=--top %~1
if not exist ".douyin_profile" goto :login
goto :run

:login
echo.
echo [로그인] Edge 창이 열리면 도우인 앱으로 QR 코드를 스캔하세요.
%PY% -m douyin_collector --channel %BROWSER% login || goto :fail
if /i "%~1"=="login" goto :end

:run
echo.
echo [수집] 검색 + 선별 + 다운로드를 시작합니다.
%PY% -m douyin_collector --channel %BROWSER% run %TOP% || goto :fail
echo.
echo [완료] 후보 목록: data\candidates.csv   영상: downloads\
start "" "downloads" 2>nul
goto :end

:fail
echo.
echo [실패] 위 오류 메시지를 캡처해서 보내 주세요.

:end
echo.
pause
