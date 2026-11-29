@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

set "FINDSTR=%SystemRoot%\System32\findstr.exe"
set "NETSTAT=%SystemRoot%\System32\netstat.exe"
set "PING=%SystemRoot%\System32\ping.exe"
set "CLIP=%SystemRoot%\System32\clip.exe"
set "CURL=%SystemRoot%\System32\curl.exe"
set "TASKLIST=%SystemRoot%\System32\tasklist.exe"

echo ============================================
echo Abroad - start the site
echo ============================================
echo.

rem ------------------------------------------- opened inside the .zip file?
set "HERE=%~dp0"
if not "!HERE:AppData\Local\Temp=!"=="!HERE!" (
    echo ERROR: these files are running from a temporary folder.
    echo.
    echo That happens when start-abroad.cmd is double-clicked inside the .zip.
    echo Right-click the downloaded zip, choose "Extract All", open the folder
    echo that appears, and run start-abroad.cmd there.
    echo.
    rem pause
    exit /b 1
)

if not exist "instance" mkdir "instance"

rem --------------------------------------------------------------- Python
rem Never run a bare "python": on Windows that is often the Microsoft Store
rem alias, which refuses to start with "This app can't run on your PC".
set "PY="

rem A .venv copied from another PC starts and dies straight away.
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -c "import sys" >nul 2>&1
    if errorlevel 1 (
        echo The local .venv does not run on this PC. Rebuilding it ...
        rmdir /s /q ".venv"
    )
)
if exist ".venv\Scripts\python.exe" set "PY=%CD%\.venv\Scripts\python.exe"

if not defined PY for /f "delims=" %%P in ('py -3 -c "import sys;print(sys.executable)" 2^>nul') do if exist "%%P" set "PY=%%P"
if not defined PY for %%V in (313 312 311 310) do if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\Python%%V\python.exe"
if not defined PY for %%V in (313 312 311 310) do if not defined PY if exist "%ProgramFiles%\Python%%V\python.exe" set "PY=%ProgramFiles%\Python%%V\python.exe"
if not defined PY for /f "delims=" %%P in ('where python 2^>nul ^| "%FINDSTR%" /i /v "WindowsApps"') do if not defined PY set "PY=%%P"

if not defined PY (
    echo Python 3 was not found on this computer, and the site is written in Python.
    echo.
    echo   1. Install Python from https://www.python.org/downloads/windows/
    echo      In the installer, tick "Add python.exe to PATH".
    echo   2. Run start-abroad.cmd again - it finishes the setup by itself.
    echo.
    echo WOULD-START "" "https://www.python.org/downloads/windows/"
    rem pause
    exit /b 1
)

echo Using Python: %PY%
echo.

rem ----------------------------------------------------------------- .venv
if not exist ".venv\Scripts\python.exe" (
    echo [1/4] Creating the local Python environment ^(first run only^) ...
    "%PY%" -m venv .venv
    if not exist ".venv\Scripts\python.exe" (
        echo ERROR: could not create .venv. Install Python 3.10 or newer from
        echo        https://www.python.org/downloads/windows/ and try again.
        echo.
        rem pause
        exit /b 1
    )
)
set "PY=%CD%\.venv\Scripts\python.exe"

if not exist ".venv\abroad-installed.txt" (
    echo [2/4] Installing Flask ^(first run only, needs internet^) ...
    "%PY%" -m pip install --disable-pip-version-check --quiet -r requirements.txt
    if errorlevel 1 (
        echo ERROR: the packages could not be installed. Check the internet
        echo        connection and run start-abroad.cmd again.
        echo.
        rem pause
        exit /b 1
    )
    echo installed > ".venv\abroad-installed.txt"
)

rem ----------------------------------------------------------------- Flask
set "UP="
"%NETSTAT%" -ano | "%FINDSTR%" /c:":5000" | "%FINDSTR%" /i "LISTENING" >nul 2>&1
if not errorlevel 1 set "UP=1"

if defined UP (
    echo [3/4] The site is already running on http://127.0.0.1:5000 .
) else (
    echo [3/4] Starting the site on http://127.0.0.1:5000 ...
    echo. > "instance\flask.log"
    echo WOULD-START "Abroad Flask" /min cmd /c ""%PY%" app.py > instance\flask.log 2>&1"
    for /l %%I in (1,1,40) do (
        if not defined UP (
            "%PING%" -n 2 127.0.0.1 >nul
            "%NETSTAT%" -ano | "%FINDSTR%" /c:":5000" | "%FINDSTR%" /i "LISTENING" >nul 2>&1
            if not errorlevel 1 set "UP=1"
        )
    )
)

if defined UP (
    echo       Flask is listening.
    echo WOULD-START "" "http://127.0.0.1:5000"
) else (
    echo       ERROR: the site did not start. Last lines of instance\flask.log:
    echo.
    type "instance\flask.log"
    echo.
    echo If the message above mentions a missing module, delete the .venv
    echo folder and run start-abroad.cmd again.
    echo.
    rem pause
    exit /b 1
)
echo.

rem ---------------------------------------------------------------- tunnel
if not exist "instance\cloudflared.exe" (
    if exist "%CURL%" (
        echo [4/4] Downloading cloudflared to share the site ^(about 55 MB, first run only^) ...
        "%CURL%" -fL --retry 2 --max-time 180 -o "instance\cloudflared.exe" "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe" >nul 2>&1
        if exist "instance\cloudflared.exe" for %%A in ("instance\cloudflared.exe") do if %%~zA LSS 1000000 del "instance\cloudflared.exe"
        if exist "instance\cloudflared.exe" (
            "instance\cloudflared.exe" --version >nul 2>&1
            if errorlevel 1 del "instance\cloudflared.exe" >nul 2>&1
        )
    )
    echo.
)

set "TUNNEL=instance\cloudflared.exe"
rem A truncated or wrong-architecture cloudflared.exe makes Windows refuse to
rem start it, so test it before it is used.
if exist "%TUNNEL%" (
    "%TUNNEL%" --version >nul 2>&1
    if errorlevel 1 (
        echo WARNING: instance\cloudflared.exe cannot run on this PC. Removing it.
        del "%TUNNEL%" >nul 2>&1
    )
)
if not exist "%TUNNEL%" (
    echo [4/4] No cloudflared.exe, so the site only opens on this computer and
    echo       the phone app cannot reach it. To share it, put
    echo       cloudflared-windows-amd64.exe in the instance folder.
    echo.
)

if exist "%TUNNEL%" (
    "%TASKLIST%" /fi "imagename eq cloudflared.exe" 2>nul | "%FINDSTR%" /i "cloudflared.exe" >nul
    if not errorlevel 1 (
        echo [4/4] A tunnel is already running. Its link is the one printed last
        echo       time, or the line with trycloudflare.com in instance\tunnel.log.
        echo.
    ) else (
        echo       Getting the public Cloudflare link ...
        echo. > "instance\tunnel.log"
        echo WOULD-START "Abroad Tunnel" /min cmd /c "%TUNNEL% tunnel --url http://127.0.0.1:5000 > instance\tunnel.log 2>&1"

        set "URL="
        set "LINE="
        for /l %%I in (1,1,90) do (
            if not defined URL (
                "%PING%" -n 2 127.0.0.1 >nul
                set "LINE="
                for /f "delims=" %%L in ('%FINDSTR% /i /c:"trycloudflare.com" "instance\tunnel.log" 2^>nul') do set "LINE=%%L"
                if defined LINE if not "!LINE:https://=!"=="!LINE!" (
                    set "URL=!LINE:*https://=https://!"
                    for /f "tokens=1 delims= " %%A in ("!URL!") do set "URL=%%A"
                )
            )
        )
        if defined URL (
            echo ============================================
            echo   PUBLIC LINK to use in the phone app:
            echo.
            echo     !URL!
            echo ============================================
            echo.
            if exist "%CLIP%" (
                echo !URL!| "%CLIP%"
                echo The link is on your clipboard.
            )
            echo It is public and changes every time the tunnel restarts.
            echo.
        ) else (
            echo       The public link is not ready yet. Open instance\tunnel.log
            echo       in a few seconds: the line with trycloudflare.com is it.
            echo.
        )
    )
)

echo Demo accounts ^(password demo1234^):
echo   sarra@abroad.tn   store@abroad.tn   ahmed@abroad.tn
echo   pro@abroad.tn     admin@abroad.tn
echo.
echo Logs: instance\flask.log   instance\tunnel.log
echo Stop: stop-abroad.cmd
echo.
rem pause