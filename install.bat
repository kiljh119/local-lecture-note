@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
title 로컬 강의노트 설치
echo.
echo  ===== 로컬 강의노트 설치 =====
echo.

rem --- 1. 파이썬 확인 (3.10 이상) ---
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY ( where python >nul 2>nul && set "PY=python" )
if not defined PY (
  echo [!] 파이썬이 없어요. https://www.python.org/downloads/ 에서 3.11 이상을 설치하세요.
  echo     설치할 때 "Add python.exe to PATH"를 꼭 체크하세요.
  pause & exit /b 1
)
%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)" || (
  echo [!] 파이썬 3.10 이상이 필요해요. 새 버전을 설치하세요.
  pause & exit /b 1
)

rem --- 2. 가상환경 (Windows 경로 길이 제한을 피하려고 짧은 경로에 만들어요) ---
set "VENV=%USERPROFILE%\.lecturenote\venv"
if not exist "%VENV%\Scripts\python.exe" (
  echo [1/4] 파이썬 가상환경 만드는 중...
  %PY% -m venv "%VENV%" || ( echo [!] 가상환경을 만들지 못했어요. & pause & exit /b 1 )
)
echo [2/4] 필요한 패키지 설치 중... (몇 분 걸려요)
"%VENV%\Scripts\python" -m pip install --upgrade pip -q
"%VENV%\Scripts\pip" install -r requirements.txt -q || ( echo [!] 패키지 설치에 실패했어요. & pause & exit /b 1 )

rem --- 3. NVIDIA GPU가 있으면 받아쓰기용 CUDA 라이브러리 ---
where nvidia-smi >nul 2>nul
if %errorlevel%==0 (
  echo [3/4] NVIDIA GPU를 찾았어요. GPU 받아쓰기 라이브러리 설치 중... (약 1GB)
  "%VENV%\Scripts\pip" install -q nvidia-cublas-cu12 "nvidia-cudnn-cu12>=9,<10"
) else (
  echo [3/4] NVIDIA GPU가 없어요. CPU로 받아써요. 설정에서 Whisper 모델을 small로 바꾸면 빨라요.
)

rem --- 4. 바탕화면 바로가기 ---
echo [4/4] 바탕화면에 바로가기 만드는 중...
powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\로컬 강의노트.lnk'); $s.TargetPath='%~dp0start.bat'; $s.WorkingDirectory='%~dp0'; $s.IconLocation='%SystemRoot%\System32\imageres.dll,111'; $s.Save()"

echo.
echo  ===== 설치 끝! =====
echo  다음 순서로 시작하세요:
echo   1) LM Studio(https://lmstudio.ai) 또는 Ollama(https://ollama.com)를 설치하고 모델을 받아요.
echo   2) 바탕화면의 "로컬 강의노트"를 실행해요. 처음엔 설정 화면이 열려요.
echo   3) 설정에서 LLM을 연결하고 "연결 테스트"를 눌러요.
echo   4) (선택) 크롬 확장: chrome://extensions → 개발자 모드 → 압축해제된 확장 프로그램 로드 → extension 폴더
echo.
pause
