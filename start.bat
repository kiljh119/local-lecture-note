@echo off
chcp 65001 >nul
cd /d "%~dp0"
title 로컬 강의노트
set "VENV=%USERPROFILE%\.lecturenote\venv"
if not exist "%VENV%\Scripts\python.exe" (
  echo 아직 설치하지 않았어요. install.bat을 먼저 실행하세요.
  pause & exit /b 1
)

rem LM Studio가 있으면 서버를 켜요 (Ollama는 설치하면 자동으로 켜져 있어요)
set "LMS=%USERPROFILE%\.lmstudio\bin\lms.exe"
if exist "%LMS%" (
  echo LM Studio 서버 켜는 중...
  "%LMS%" server start >nul 2>nul
  rem data\lms-autoload.txt 에 lms load 인자를 적어두면 시작할 때 모델을 불러와요
  rem 예: google/gemma-4-e4b --context-length 16384 --gpu max --identifier lecture-llm -y
  if exist "data\lms-autoload.txt" (
    for /f "usebackq delims=" %%a in ("data\lms-autoload.txt") do (
      "%LMS%" ps | findstr /C:"lecture-llm" >nul || "%LMS%" load %%a
    )
  )
)

echo 강의노트 서버 시작: http://localhost:8765  (이 창을 닫으면 꺼져요)
start "" http://localhost:8765
"%VENV%\Scripts\python" -m uvicorn app.main:app --port 8765
pause
