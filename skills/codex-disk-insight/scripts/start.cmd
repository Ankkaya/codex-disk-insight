@echo off
setlocal EnableExtensions DisableDelayedExpansion
if not defined LOCALAPPDATA exit /b 1
if /i "%PROCESSOR_ARCHITECTURE%"=="AMD64" goto archok
if /i "%PROCESSOR_ARCHITEW6432%"=="AMD64" goto archok
echo Windows x64 required.
exit /b 1
:archok
set "ROOT=%LOCALAPPDATA%\CodexDiskInsight"
set "VERSION=python-3.14.4-psutil-7.2.2-x64"
set "RUNTIME=%ROOT%\%VERSION%"
set "TOOLS=%SystemRoot%\System32"
if exist "%RUNTIME%\python.exe" goto ready
if /i "%~1"=="stop" goto stopped
if /i "%~1"=="status" goto stopped
set "STAGE=%ROOT%\setup-%RANDOM%-%RANDOM%-%RANDOM%"
mkdir "%STAGE%" || goto fail

call :install embed "https://www.python.org/ftp/python/3.14.4/python-3.14.4-embed-amd64.zip" cda80a9b1e75c0f1b4f9872ca1b417f0d19bce32facc811aea9180e70fad5fb9 || goto fail
call :install wheel "https://files.pythonhosted.org/packages/b4/90/e2159492b5426be0c1fef7acba807a03511f97c5f86b3caeda6ad92351a7/psutil-7.2.2-cp37-abi3-win_amd64.whl" eb7e81434c8d223ec4a219b5fc1c47d0417b12be7ea866e24fb5ad6e84b3d988 || goto fail
 "%STAGE%\python.exe" -I -B -c "import sqlite3,psutil;assert psutil.__version__=='7.2.2'" || goto fail
ren "%STAGE%" "%VERSION%" 
if not exist "%RUNTIME%\python.exe" goto fail
:ready
"%RUNTIME%\python.exe" -I -B -X utf8 "%~dp0launch.py" %*
exit /b %errorlevel%
:stopped
echo Stopped
exit /b 0
:install
set "PACKAGE=%~dp0packages\%~1.zip"
if exist "%PACKAGE%" goto verify
set "PACKAGE=%STAGE%\%~1.zip"
"%TOOLS%\curl.exe" --fail --location --proto "=https" --proto-redir "=https" --retry 2 --max-time 600 "%~2" -o "%PACKAGE%" || exit /b 1
:verify
"%TOOLS%\certutil.exe" -hashfile "%PACKAGE%" SHA256 >"%STAGE%\hash.txt" || exit /b 1
"%TOOLS%\findstr.exe" /I /X "%~3" <"%STAGE%\hash.txt" >nul || exit /b 1
pushd "%STAGE%" || exit /b 1
"%TOOLS%\tar.exe" -xf - <"%PACKAGE%"
set "TAR_STATUS=%errorlevel%"
popd
if not "%TAR_STATUS%"=="0" exit /b 1
del "%STAGE%\hash.txt"
if exist "%STAGE%\%~1.zip" del "%STAGE%\%~1.zip"
exit /b 0
:fail
echo Runtime setup failed. Check disk space, download access and SHA256. 1>&2
exit /b 1



