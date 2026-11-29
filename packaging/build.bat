@echo off
chcp 65001 >nul
rem 설치 프로그램 빌드: PyInstaller로 exe 폴더를 만들고 Inno Setup으로 설치 파일을 만들어요
rem 준비물: install.bat으로 만든 가상환경 + pip install pyinstaller pystray pillow + Inno Setup 6
cd /d "%~dp0.."
set "VENV=%USERPROFILE%\.lecturenote\venv"
set "BUILD=%USERPROFILE%\.lecturenote\build"
"%VENV%\Scripts\pip" install -q pyinstaller pystray pillow
"%VENV%\Scripts\pyinstaller" packaging\LocalLectureNote.spec --noconfirm --workpath "%BUILD%\work" --distpath "%BUILD%\dist" --log-level WARN || exit /b 1
set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" set "ISCC=C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
"%ISCC%" /Q "packaging\installer.iss" || exit /b 1
echo.
echo 완료: packaging\Output\
dir /b packaging\Output
