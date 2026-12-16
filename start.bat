@echo off
setlocal EnableDelayedExpansion
title Factor Terminal - launcher

rem ---------------------------------------------------------------------------
rem Starts the API and the web app, waits until both answer, then opens the
rem browser. Safe to run twice: anything already serving is left alone rather
rem than started a second time.
rem
rem   start.bat             start, and say how old the data is
rem   start.bat --refresh   run the nightly chain first, then start
rem
rem The age line is always printed and the refresh never happens on its own.
rem Checking that both services answer is a statement about the servers, not
rem about what they serve: a panel four months stale opens looking exactly like
rem a current one. Saying so costs a second. Refreshing costs minutes, and a
rem launcher that spends them without being asked is one nobody uses to look
rem something up quickly.
rem
rem After a git pull it runs the code that was pulled. "Already serving" used to
rem mean "fine": an API started before the pull kept the old Python in memory,
rem and an existing frontend build was started as it was, so a pulled change
rem never showed. Each part now records the git tree it was built or started
rem from - frontend\.next\BUILT_FROM, frontend\node_modules\.installed_from,
rem .venv\.api_source - and a part whose tree has moved since is reinstalled,
rem rebuilt or restarted. Only committed code counts: uncommitted edits are what
rem `npm run dev` and `uvicorn --reload` are for. Without git, or outside a
rem checkout, nothing is compared and the script behaves as it did before.
rem
rem The same goes for what the code needs around it. A pull that adds a Python
rem package (xlrd and openpyxl came with the Return Forecasts page) left an API
rem that failed on import, and one that adds a migration (019) left a page whose
rem tables did not exist. So requirements.txt and sql\ are tracked the same way -
rem .venv\.requirements_from, .venv\.schema_from - and a change installs the
rem packages or applies the migrations before anything starts.
rem
rem And for what the code stores. The Relative Value page opens on the latest
rem stored run, and nothing in the nightly chain re-scores it, so a pulled change
rem to the scoring opened on a run the old code had written - the histograms
rem missing, the regime still in the old words. The scoring modules are tracked
rem in .venv\.rv_scored_from, and a change re-scores once, with the last run's
rem assumptions. That takes seconds, not the minutes a refresh does. The
rem DeepSeek summary is not rewritten: it is a paid call, made from the page.
rem
rem And for what the code reads. A pull that names a new input series in
rem backend\pipeline\seed.py (the ICE BofA effective yields came with the credit
rem anchor) left it unregistered until the next refresh, and the re-score above
rem ran without it. seed.py is tracked in .venv\.seed_from; a change writes the
rem registries and fetches the FRED series - registered ones already fetched
rem today are skipped - before the re-score, so it sees the new series. A
rem --refresh does both itself.
rem ---------------------------------------------------------------------------

cd /d "%~dp0"

set "API_PORT=8100"
set "WEB_PORT=3100"
set "PY=.venv\Scripts\python.exe"
set "API_URL=http://127.0.0.1:%API_PORT%/api/health"
set "WEB_URL=http://127.0.0.1:%WEB_PORT%/"
set "OPEN_URL=http://localhost:%WEB_PORT%"

set "API_MARK=.venv\.api_source"
set "WEB_MARK=frontend\.next\BUILT_FROM"
set "DEPS_MARK=frontend\node_modules\.installed_from"
set "REQ_MARK=.venv\.requirements_from"
set "SQL_MARK=.venv\.schema_from"
set "RV_MARK=.venv\.rv_scored_from"
set "SEED_MARK=.venv\.seed_from"

set "REFRESH=0"
if /i "%~1"=="--refresh" set "REFRESH=1"
if /i "%~1"=="-r"        set "REFRESH=1"
if /i "%~1"=="/refresh"  set "REFRESH=1"

echo.
echo   FACTOR TERMINAL
echo   ---------------
echo.

rem --- prerequisites ---------------------------------------------------------

if not exist "%PY%" (
    echo   [X] No virtual environment found at %PY%
    echo.
    echo       Create it first:
    echo         python -m venv .venv
    echo         .venv\Scripts\pip install -r requirements.txt
    echo.
    pause
    exit /b 1
)

where npm >nul 2>&1
if errorlevel 1 (
    echo   [X] npm is not on PATH. Install Node.js, then run this again.
    echo.
    pause
    exit /b 1
)

where curl.exe >nul 2>&1
if errorlevel 1 (
    echo   [X] curl.exe not found. It ships with Windows 10 1803 and later.
    echo.
    pause
    exit /b 1
)

rem --- which code is on disk ------------------------------------------------
rem
rem Git tree hashes: one per part, so a commit that touches only the docs
rem restarts nothing, and a pull that changes only the frontend leaves the API
rem running. Empty when git is missing or this is not a checkout.

set "API_SRC="
set "WEB_SRC="
set "DEPS_SRC="
set "REQ_SRC="
set "SQL_SRC="
set "RV_SRC="
set "RV_CORE="
set "RV_PIPE="
set "RV_MCORE="
set "RV_MPIPE="
where git >nul 2>&1
if not errorlevel 1 (
    for /f "usebackq delims=" %%h in (`git rev-parse HEAD:backend 2^>nul`) do set "API_SRC=%%h"
    for /f "usebackq delims=" %%h in (`git rev-parse HEAD:frontend 2^>nul`) do set "WEB_SRC=%%h"
    for /f "usebackq delims=" %%h in (`git rev-parse HEAD:frontend/package-lock.json 2^>nul`) do set "DEPS_SRC=%%h"
    for /f "usebackq delims=" %%h in (`git rev-parse HEAD:requirements.txt 2^>nul`) do set "REQ_SRC=%%h"
    for /f "usebackq delims=" %%h in (`git rev-parse HEAD:sql 2^>nul`) do set "SQL_SRC=%%h"
    rem The files that decide what a relative-value run contains: the
    rem arithmetic, the views, and the macro history stored with them for the
    rem Macro page. Not the whole backend, or every API change would re-score.
    for /f "usebackq delims=" %%h in (`git rev-parse HEAD:backend/core/relative_value.py 2^>nul`) do set "RV_CORE=%%h"
    for /f "usebackq delims=" %%h in (`git rev-parse HEAD:backend/pipeline/relative_value.py 2^>nul`) do set "RV_PIPE=%%h"
    for /f "usebackq delims=" %%h in (`git rev-parse HEAD:backend/core/macro.py 2^>nul`) do set "RV_MCORE=%%h"
    for /f "usebackq delims=" %%h in (`git rev-parse HEAD:backend/pipeline/macro.py 2^>nul`) do set "RV_MPIPE=%%h"
    rem Which series exist and how each is transformed.
    for /f "usebackq delims=" %%h in (`git rev-parse HEAD:backend/pipeline/seed.py 2^>nul`) do set "SEED_SRC=%%h"
)
if defined RV_CORE if defined RV_PIPE set "RV_SRC=!RV_CORE!-!RV_PIPE!-!RV_MCORE!-!RV_MPIPE!"

rem --- python packages and the schema ---------------------------------------
rem
rem Before the data and the services: the refresh and the API both import what
rem requirements.txt lists, and both read tables the migrations create.
rem
rem A failed install stops the launch, because an API that cannot import does
rem not start. A failed migration does not: the existing pages still work on
rem the existing schema. Then the run is retried without 009/010, which need
rem the warehouse, so a warehouse that is down does not hold back a migration
rem that does not touch it; the marker is left unwritten either way, so the next
rem start tries again in full.

if defined REQ_SRC (
    set "HAVE="
    if exist "%REQ_MARK%" set /p HAVE=<"%REQ_MARK%"
    if not "!HAVE!"=="!REQ_SRC!" (
        echo   [^>] requirements.txt has changed - installing Python packages ...
        "%PY%" -m pip install --disable-pip-version-check -q -r requirements.txt
        if errorlevel 1 (
            echo   [X] pip install failed. Run ".venv\Scripts\pip install -r requirements.txt"
            echo       to see why.
            pause
            exit /b 1
        )
        >"%REQ_MARK%" echo !REQ_SRC!
    )
)

if defined SQL_SRC (
    set "HAVE="
    if exist "%SQL_MARK%" set /p HAVE=<"%SQL_MARK%"
    if not "!HAVE!"=="!SQL_SRC!" (
        echo   [^>] sql\ has changed - applying the migrations ...
        "%PY%" -m backend.pipeline.apply_schema >"%TEMP%\factor_terminal_schema.log" 2>&1
        if errorlevel 1 (
            "%PY%" -m backend.pipeline.apply_schema --skip-fdw >>"%TEMP%\factor_terminal_schema.log" 2>&1
            if errorlevel 1 (
                echo   [*] The migrations failed; starting on the existing schema.
            ) else (
                echo   [*] Applied without 009/010 - the warehouse link failed; retried next start.
            )
            echo       Log: %TEMP%\factor_terminal_schema.log
        ) else (
            >"%SQL_MARK%" echo !SQL_SRC!
        )
    )
)

rem --- data ------------------------------------------------------------------
rem
rem Before the services, because the chain writes what they will serve and the
rem browser should not open on a panel that is about to change under it.

if "!REFRESH!"=="1" (
    echo   [^>] Refreshing the data. This takes a few minutes.
    echo.
    "%PY%" -m backend.pipeline.scheduler --once
    if errorlevel 1 (
        echo.
        echo   [X] The refresh stopped at a failed stage. The chain stops at the
        echo       first fatal failure rather than build factors on half-refreshed
        echo       inputs, so nothing downstream ran.
        echo.
        pause
        exit /b 1
    )
    echo.
)

rem --- input series the code has added ---------------------------------------
rem
rem After the refresh, which registers and fetches every series itself. Without
rem one, a changed seed.py writes the registries and runs the FRED ingest, which
rem skips every series already fetched today, so it takes seconds. Before the
rem re-score below, so a run that needs a new series finds it. A failure does
rem not stop the launch; the marker is left unwritten and the next start tries
rem again.

if defined SEED_SRC (
    set "HAVE="
    if exist "%SEED_MARK%" set /p HAVE=<"%SEED_MARK%"
    if not "!HAVE!"=="!SEED_SRC!" (
        if "!REFRESH!"=="1" (
            >"%SEED_MARK%" echo !SEED_SRC!
        ) else (
            echo   [^>] The input series have changed - registering and fetching them ...
            "%PY%" -m backend.pipeline.sync --seed-only >"%TEMP%\factor_terminal_seed.log" 2>&1
            if errorlevel 1 (
                echo   [*] Registering the series failed; the next refresh does it.
                echo       Log: %TEMP%\factor_terminal_seed.log
            ) else (
                "%PY%" -m backend.pipeline.ingest_fred >>"%TEMP%\factor_terminal_seed.log" 2>&1
                if errorlevel 1 (
                    echo   [*] Fetching the FRED series failed; the next refresh does it.
                    echo       Log: %TEMP%\factor_terminal_seed.log
                ) else (
                    >"%SEED_MARK%" echo !SEED_SRC!
                )
                rem The Macro page's series from the Dallas Fed, the ECB, DBnomics
                rem and the Cabinet Office. Descriptive only: a publisher that is
                rem down is reported, and the next refresh fetches it again.
                "%PY%" -m backend.pipeline.ingest_macro >>"%TEMP%\factor_terminal_seed.log" 2>&1
                if errorlevel 1 (
                    echo   [*] Fetching some Macro page series failed; the next refresh does it.
                    echo       Log: %TEMP%\factor_terminal_seed.log
                )
            )
            echo.
        )
    )
)

rem --- stored results the code has changed under ----------------------------
rem
rem After the refresh, so a refreshed run scores the new data too. A failure does
rem not stop the launch - the page still opens on the last stored run - and the
rem marker is left unwritten, so the next start tries again.

if defined RV_SRC (
    set "HAVE="
    if exist "%RV_MARK%" set /p HAVE=<"%RV_MARK%"
    if not "!HAVE!"=="!RV_SRC!" (
        echo   [^>] The relative-value scoring has changed - re-scoring with the last run's assumptions ...
        "%PY%" -m backend.pipeline.relative_value --keep-assumptions >"%TEMP%\factor_terminal_rv.log" 2>&1
        if errorlevel 1 (
            echo   [*] Re-scoring failed; the page opens on the last stored run.
            echo       Log: %TEMP%\factor_terminal_rv.log
        ) else (
            >"%RV_MARK%" echo !RV_SRC!
            echo       Stored a new run. Its DeepSeek summary is written from the page, not here.
        )
        echo.
    )
)

"%PY%" -m scripts.data_age
"%PY%" -m scripts.data_age --valuation
echo.

rem --- backend ---------------------------------------------------------------

call :is_up "%API_URL%"
if "!UP!"=="1" if defined API_SRC (
    set "RAN="
    if exist "%API_MARK%" set /p RAN=<"%API_MARK%"
    if not "!RAN!"=="!API_SRC!" (
        echo   [*] API is running older code than is on disk - restarting it.
        call :kill_port %API_PORT%
        call :sleep 2
        set "UP=0"
    )
)
if "!UP!"=="1" (
    echo   [=] API already serving on port %API_PORT%
) else (
    echo   [^>] Starting API on port %API_PORT% ...
    start "Factor Terminal - API" /min cmd /c ^
        ""%PY%" -m uvicorn backend.app.main:app --host 127.0.0.1 --port %API_PORT%"
    if defined API_SRC (>"%API_MARK%" echo !API_SRC!)
)

rem --- frontend --------------------------------------------------------------

set "REBUILD=0"
if not exist "frontend\.next\BUILD_ID" set "REBUILD=1"
if defined WEB_SRC (
    set "BUILT="
    if exist "%WEB_MARK%" set /p BUILT=<"%WEB_MARK%"
    if not "!BUILT!"=="!WEB_SRC!" set "REBUILD=1"
)
set "REINSTALL=0"
if not exist "frontend\node_modules" set "REINSTALL=1"
if defined DEPS_SRC (
    set "INSTALLED="
    if exist "%DEPS_MARK%" set /p INSTALLED=<"%DEPS_MARK%"
    if not "!INSTALLED!"=="!DEPS_SRC!" set "REINSTALL=1"
)

call :is_up "%WEB_URL%"
if "!UP!"=="1" (
    if "!REBUILD!"=="1" (
        echo   [*] The web app's code has changed since it was built - rebuilding it.
        call :kill_port %WEB_PORT%
        call :sleep 2
    ) else (
        call :web_is_stale
        if "!STALE!"=="1" (
            rem Not [!]: delayed expansion eats a bare ! in an echo, printing "[]".
            echo   [*] Web app is serving a build that is no longer on disk - restarting it.
            call :kill_port %WEB_PORT%
            call :sleep 2
        ) else (
            echo   [=] Web app already serving on port %WEB_PORT%
            goto :wait_for_both
        )
    )
)

if "!REINSTALL!"=="1" (
    echo   [^>] Installing web dependencies, this takes a minute ...
    pushd frontend
    call npm install --no-audit --no-fund
    if errorlevel 1 (
        popd
        echo   [X] npm install failed.
        pause
        exit /b 1
    )
    popd
    if defined DEPS_SRC (>"%DEPS_MARK%" echo !DEPS_SRC!)
)

if "!REBUILD!"=="1" (
    echo   [^>] Building the web app, this takes a minute ...
    pushd frontend
    call npm run build
    if errorlevel 1 (
        popd
        echo   [X] Build failed. Run "npm run build" in the frontend folder to see why.
        pause
        exit /b 1
    )
    popd
    if defined WEB_SRC (>"%WEB_MARK%" echo !WEB_SRC!)
)

echo   [^>] Starting web app on port %WEB_PORT% ...
start "Factor Terminal - Web" /min cmd /c "cd /d "%~dp0frontend" && npm run start"

rem --- wait for both to answer -----------------------------------------------

:wait_for_both
echo.
echo   Waiting for the app to come up ...

set /a TRIES=0
:poll
set /a TRIES+=1

call :is_up "%API_URL%"
set "API_UP=!UP!"
call :is_up "%WEB_URL%"
set "WEB_UP=!UP!"

if "!API_UP!"=="1" if "!WEB_UP!"=="1" goto :ready

if !TRIES! GEQ 60 (
    echo.
    echo   [X] Timed out after about 60 seconds.
    if not "!API_UP!"=="1" echo       The API never answered - check the "Factor Terminal - API" window.
    if not "!WEB_UP!"=="1" echo       The web app never answered - check the "Factor Terminal - Web" window.
    echo.
    pause
    exit /b 1
)

call :sleep 1
goto :poll

rem --- open the browser ------------------------------------------------------

:ready
echo   [OK] Both services are up.
echo.
start "" "%OPEN_URL%"

echo   Opened %OPEN_URL%
echo.
rem The landing page and the four sections of the top navigation, each at the
rem page it opens on.
echo   Sections   Overview                 %OPEN_URL%/
echo              Data                     %OPEN_URL%/health
echo              Factor Risk              %OPEN_URL%/factor-risk
echo              Return Forecasts         %OPEN_URL%/forecasts
echo              Portfolio Optimization   %OPEN_URL%/portfolio   (in development)
echo.
echo   API docs   http://127.0.0.1:%API_PORT%/docs
echo   Logs       the two minimised "Factor Terminal" windows
echo   To stop    close those two windows
echo   Refresh    start.bat --refresh  (runs the nightly chain first)
echo.
call :sleep 6
exit /b 0

rem ---------------------------------------------------------------------------
rem :sleep <seconds>
rem
rem ping rather than timeout: timeout aborts with "input redirection is not
rem supported" whenever stdin is redirected, which would turn the poll loop into a
rem busy spin that exhausts its retries in well under a second.
rem ---------------------------------------------------------------------------
:sleep
set /a _PINGS=%~1+1
ping -n !_PINGS! 127.0.0.1 >nul 2>&1
exit /b 0

rem ---------------------------------------------------------------------------
rem :web_is_stale  ->  STALE=1 when the running server serves a build whose files
rem                    are no longer on disk, else STALE=0
rem
rem `next start` reads the build manifest once, at boot. Rebuild the frontend while
rem it is running and it carries on serving HTML that points at the previous
rem build's hashed chunks - which are gone. Those assets 404: a missing stylesheet
rem renders the page as unstyled HTML, a missing script throws ChunkLoadError and
rem renders nothing at all. Neither reports an error the user can see.
rem
rem Probing the port cannot see this: the server answers 200 perfectly well. So the
rem check asks every route for its HTML and follows every asset each one references.
rem
rem Every route, because the staleness is per page: a build that only touched the
rem Loadings Lab leaves the home page's chunks byte-identical, and a probe that
rem looked only there reported fresh while /loadings threw ChunkLoadError. And
rem every asset rather than the stylesheet alone, because most edits are to code,
rem which rehashes the scripts and leaves the CSS untouched.
rem
rem The routes come from the prerendered pages on disk rather than a list written
rem here, so adding a page cannot quietly leave it unchecked. There is no build id
rem to compare instead: the app router does not put one in the HTML, and the
rem manifest under .next/static is read from disk, so it answers for the build on
rem disk rather than the one the server booted from.
rem
rem Without this the script made the situation permanent: it treated "already
rem serving" as "fine" and left the broken server running however many times it was
rem run. If PowerShell is unavailable the probe yields nothing, STALE stays 0, and
rem the script behaves exactly as it did before.
rem ---------------------------------------------------------------------------
:web_is_stale
set "STALE=0"
set "PROBE="
rem No pipe anywhere in the PowerShell: cmd swallows the whole command when a `^|`
rem appears inside a backquoted for /f, and the probe then returns nothing at all -
rem which reads as "fresh" and is silent about it. Hence the hashtable rather than
rem Select-Object -Unique.
for /f "usebackq delims=" %%s in (`powershell -NoProfile -ExecutionPolicy Bypass -Command "try { $d = '%~dp0frontend\.next\server\app'; if (-not (Test-Path $d)) { 'fresh'; exit }; $seen = @{}; foreach ($f in @([System.IO.Directory]::GetFiles($d, '*.html'))) { $n = [System.IO.Path]::GetFileNameWithoutExtension($f); if ($n -eq '_not-found') { continue }; $route = $n; if ($n -eq 'index') { $route = '' }; $h = (Invoke-WebRequest -UseBasicParsing ('%WEB_URL%' + $route) -TimeoutSec 5).Content; foreach ($m in @([regex]::Matches($h, '_next/static/[A-Za-z0-9/_.-]+\.(?:css|js)'))) { if (-not $seen.ContainsKey($m.Value)) { $seen[$m.Value] = 1; $null = Invoke-WebRequest -UseBasicParsing ('%WEB_URL%' + $m.Value) -TimeoutSec 5 } } }; 'fresh' } catch { 'stale' }"`) do set "PROBE=%%s"
if /i "!PROBE!"=="stale" set "STALE=1"
exit /b 0

rem ---------------------------------------------------------------------------
rem :kill_port <port>
rem
rem Get-NetTCPConnection rather than netstat, for the same reason :is_up uses curl:
rem netstat prints its state column in the system language - "ABHOEREN" on a German
rem Windows, not "LISTENING" - so parsing it for the listener silently matches
rem nothing. /T as well as /F because npm start owns a node child that keeps the
rem port if only the wrapper is killed.
rem ---------------------------------------------------------------------------
:kill_port
rem No pipe in the PowerShell: cmd swallows the whole command when a `^|` appears
rem inside a backquoted for /f, silently yielding no PID and no kill. @() forces an
rem array so .Count is safe whether the query matches nothing, one socket, or the
rem IPv4 and IPv6 pair.
for /f "usebackq delims=" %%p in (`powershell -NoProfile -ExecutionPolicy Bypass -Command "$c = @(Get-NetTCPConnection -LocalPort %~1 -State Listen -ErrorAction SilentlyContinue); if ($c.Count -gt 0) { $c[0].OwningProcess }"`) do (
    taskkill /PID %%p /T /F >nul 2>&1
)
exit /b 0

rem ---------------------------------------------------------------------------
rem :is_up <url>  ->  UP=1 when the URL answers, else UP=0
rem
rem An HTTP probe rather than netstat, for two reasons. netstat prints its state
rem column in the system language - "ABHOEREN" on a German Windows, not
rem "LISTENING" - so matching on that word silently never fires. And a socket can
rem be bound while the server is still booting and not yet serving, which is
rem exactly the window this loop is waiting through.
rem ---------------------------------------------------------------------------
:is_up
set "UP=0"
curl.exe -s -o nul --max-time 3 %~1 >nul 2>&1
if not errorlevel 1 set "UP=1"
exit /b 0
