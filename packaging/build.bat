@echo off
rem Builds MusicSync.exe and its installer on this PC. See packaging\README.md.
rem Needs Python 3.11+ (3.13 recommended) and, for the installer, Inno Setup 6.
setlocal
cd /d "%~dp0"

set "PY="
for %%C in ("py -3.13" "py -3" "python") do (
    if not defined PY (
        %%~C -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>nul && set "PY=%%~C"
    )
)
if not defined PY (
    echo Couldn't find Python 3.11 or newer.
    goto :fail
)

echo [1/5] Build environment (packaging\.venv-build)...
if not exist ".venv-build\Scripts\python.exe" %PY% -m venv .venv-build || goto :fail
set "VPY=.venv-build\Scripts\python.exe"
"%VPY%" -m pip install --disable-pip-version-check -q --require-hashes -r requirements-lock.txt || goto :fail

echo [2/5] Icon, version details and FFmpeg (checked download, internet needed)...
"%VPY%" prepare.py || goto :fail
"%VPY%" get_ffmpeg.py windows || goto :fail

echo [3/5] Building MusicSync.exe (PyInstaller)...
"%VPY%" -m PyInstaller --noconfirm --clean --distpath dist --workpath build\pyinstaller musicsync.spec || goto :fail

echo [4/5] Checking the build...
"dist\MusicSync\MusicSync-console.exe" --self-test || goto :fail

echo [5/5] Building the installer (Inno Setup)...
set "ISCC="
for %%P in ("%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" "%ProgramFiles%\Inno Setup 6\ISCC.exe" "%LocalAppData%\Programs\Inno Setup 6\ISCC.exe") do (
    if not defined ISCC if exist "%%~P" set "ISCC=%%~P"
)
if not defined ISCC (
    echo Inno Setup 6 isn't installed, so only the program folder was built:
    echo   %~dp0dist\MusicSync
    echo Install Inno Setup from https://jrsoftware.org/isdl.php and run this again for the installer.
    goto :done
)
set /p VER=<build\version.txt
"%ISCC%" /Q /DAppVersion=%VER% MusicSync.iss || goto :fail
echo.
echo Done: %~dp0Output\MusicSync-Setup-%VER%.exe

:done
pause
goto :eof

:fail
echo.
echo The build stopped because of the error above.
pause
exit /b 1
