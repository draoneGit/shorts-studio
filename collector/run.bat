@echo off
chcp 65001 >nul
setlocal
rem ============================================================
rem  도우인 아이 아침요리 영상 수집기 - 한 번에 실행
rem  더블클릭하면: 최신 코드 받기 -> 필요한 패키지 설치 -> 웹 화면 열기
rem  웹 화면에서 로그인, 검색, 선별, 다운로드를 실행하고 진행 상황을 봅니다.
rem  웹 화면 없이 실행:  run.bat cli 30   (30 = 받을 개수, 기본 20편)
rem  다시 로그인하기:     run.bat login
rem  바탕화면 아이콘 다시 만들기: run.bat shortcut   (처음 실행할 때 한 번 자동으로 만듦)
rem  최신 코드는 GitHub main 에서 ZIP 으로 받습니다 (git 필요 없음). 끄려면 AUTO_UPDATE=0.
rem  로그인 정보(.douyin_profile), data, downloads, config.json 은 건드리지 않습니다.
rem ============================================================
cd /d "%~dp0"
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
set BROWSER=msedge
set TOP=
set AUTO_UPDATE=1
set "REPO_ZIP=https://github.com/draoneGit/shorts-studio/archive/refs/heads/main.zip"
set "COLLECTOR_DIR=%~dp0"

rem ---------- 최신 코드 받기 ----------
if "%AUTO_UPDATE%"=="1" if not "%DOUYIN_UPDATED%"=="1" call :update
if exist "run.bat.new" (
  fc /b "run.bat.new" "%~f0" >nul 2>&1
  if errorlevel 1 (
    echo [업데이트] run.bat 이 바뀌어 새 버전으로 다시 시작합니다.
    set DOUYIN_UPDATED=1
    copy /y "run.bat.new" "%~f0" >nul & del "run.bat.new" >nul & "%~f0" %* & exit /b
  )
  del "run.bat.new" >nul 2>&1
)

rem ---------- 파이썬 찾기 (python 이 없으면 py 런처) ----------
set PY=python
%PY% --version >nul 2>&1 || set PY=py
%PY% --version >nul 2>&1 || (
  echo [오류] 파이썬을 찾지 못했습니다. https://www.python.org 에서 설치해 주세요.
  goto :end
)

rem ---------- 패키지: 없거나 requirements.txt 가 바뀌었을 때만 설치 (pip.exe 대신 python -m pip) ----------
set NEED_INSTALL=0
fc /b "requirements.txt" ".installed_requirements.txt" >nul 2>&1 || set NEED_INSTALL=1
%PY% -c "import playwright, yt_dlp, rapidocr, cv2" >nul 2>&1 || set NEED_INSTALL=1
if "%NEED_INSTALL%"=="1" (
  echo [설치] 필요한 패키지 설치 중... - 몇 분 걸릴 수 있음
  %PY% -m pip install -U -r requirements.txt || goto :fail
  copy /y "requirements.txt" ".installed_requirements.txt" >nul
)

if /i "%~1"=="shortcut" (
  %PY% -m douyin_collector shortcut --force
  goto :end
)
rem 처음 한 번: 바탕화면에 실행 아이콘 만들기 (실패해도 계속)
%PY% -m douyin_collector shortcut 2>nul

if /i "%~1"=="login" goto :login
if /i "%~1"=="cli" goto :cli

rem ---------- 기본: 웹 화면 ----------
echo.
echo [웹 화면] 브라우저에 진행 화면이 열립니다. 작업이 끝날 때까지 이 창은 닫지 마세요.
%PY% -m douyin_collector --channel %BROWSER% ui || goto :fail
goto :end

rem ---------- run.bat cli [개수]: 웹 화면 없이 명령창에서 실행 ----------
:cli
if not "%~2"=="" set TOP=--top %~2
if not exist ".douyin_profile" goto :login
goto :run

:login
echo.
echo [로그인] Edge 창이 열리면 도우인 앱으로 QR 코드를 스캔하세요.
%PY% -m douyin_collector --channel %BROWSER% login || goto :fail
if /i "%~1"=="login" goto :end
if /i not "%~1"=="cli" goto :end

:run
echo.
echo [수집] 검색 + 선별 + 다운로드를 시작합니다.
%PY% -m douyin_collector --channel %BROWSER% run %TOP% || goto :fail
echo.
echo [완료] 후보 목록: data\candidates.csv   영상: downloads\
start "" "downloads" 2>nul
goto :end

:update
echo [업데이트] GitHub 에서 최신 코드를 받는 중...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop';[Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12;$t=Join-Path $env:TEMP 'douyin-collector-update';if(Test-Path $t){Remove-Item $t -Recurse -Force};New-Item -ItemType Directory -Path $t | Out-Null;$z=Join-Path $t 'main.zip';Invoke-WebRequest -UseBasicParsing -TimeoutSec 30 -Uri $env:REPO_ZIP -OutFile $z;Expand-Archive -Path $z -DestinationPath $t -Force;$s=Get-ChildItem $t -Directory | ForEach-Object { Join-Path $_.FullName 'collector' } | Where-Object { Test-Path (Join-Path $_ 'douyin_collector') } | Select-Object -First 1;if(-not $s){throw 'collector folder not found in zip'};$d=$env:COLLECTOR_DIR.TrimEnd([char]92);foreach($sub in 'douyin_collector','tests'){ $dst=Join-Path $d $sub; New-Item -ItemType Directory -Force -Path $dst | Out-Null; Copy-Item (Join-Path (Join-Path $s $sub) '*') $dst -Recurse -Force };foreach($f in 'requirements.txt','config.example.json','README.md','pyproject.toml','.gitignore','.gitattributes'){ $p=Join-Path $s $f; if(Test-Path $p){Copy-Item $p $d -Force} };Copy-Item (Join-Path $s 'run.bat') (Join-Path $d 'run.bat.new') -Force;Remove-Item $t -Recurse -Force" >nul 2>&1
if errorlevel 1 (
  echo [업데이트] 최신 코드를 받지 못했습니다. 지금 있는 코드로 계속합니다.
) else (
  echo [업데이트] 최신 코드로 맞췄습니다.
)
exit /b 0

:fail
echo.
echo [실패] 위 오류 메시지를 캡처해서 보내 주세요.

:end
echo.
pause
