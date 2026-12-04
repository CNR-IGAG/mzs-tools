@echo off
REM Run the test suite in the Windows VM of docker/dockur-win11.yml, called through SSH by `just test-windows`.
REM QGIS_PACKAGE selects the OSGeo4W QGIS package: qgis-ltr (default) or qgis.
REM The testing dependencies (requirements-windows.txt, exported from uv.lock by `just test-windows`) are installed
REM when they change in the Python user site of C:\mzs-tools-deps\<package> (the OSGeo4W environment scripts clear
REM PYTHONPATH, not PYTHONUSERBASE). Arguments are passed to pytest.
setlocal
if "%QGIS_PACKAGE%"=="" set "QGIS_PACKAGE=qgis-ltr"
set "LAUNCHER=C:\OSGeo4W\bin\python-%QGIS_PACKAGE%.bat"
if not exist "%LAUNCHER%" (
    echo %LAUNCHER% not found: is %QGIS_PACKAGE% installed? See C:\OEM\install.log
    exit /b 2
)
for %%I in ("%~dp0..") do set "REPO_DIR=%%~fI"
set "PYTHONUSERBASE=C:\mzs-tools-deps\%QGIS_PACKAGE%"
set "REQUIREMENTS=%REPO_DIR%\requirements-windows.txt"

fc /b "%REQUIREMENTS%" "%PYTHONUSERBASE%\requirements-windows.txt" > nul 2>&1
if errorlevel 1 (
    echo Installing the testing dependencies in %PYTHONUSERBASE%
    if exist "%PYTHONUSERBASE%" rmdir /s /q "%PYTHONUSERBASE%"
    call "%LAUNCHER%" -m pip install --quiet --disable-pip-version-check --no-input --no-deps --no-warn-script-location --user -r "%REQUIREMENTS%"
    if errorlevel 1 exit /b 1
    copy /y "%REQUIREMENTS%" "%PYTHONUSERBASE%\requirements-windows.txt" > nul
)

REM same environment as the Tester workflow; "python -m pytest" puts the repository directory in sys.path.
REM Short temporary directory (paths of the test projects); pytest creates only its last component.
if not exist C:\t mkdir C:\t
set "QT_QPA_PLATFORM=offscreen"
set "CI=true"
set "NO_MODALS=1"
set "PYTHONDONTWRITEBYTECODE=1"
cd /d "%REPO_DIR%"
call "%LAUNCHER%" -m pytest -v -rs --qgis_disable_gui -p no:cacheprovider --basetemp="C:\t\%QGIS_PACKAGE%" %*
exit /b %ERRORLEVEL%
