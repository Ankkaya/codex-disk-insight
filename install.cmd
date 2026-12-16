@echo off
setlocal EnableExtensions DisableDelayedExpansion
if not defined CODEX_HOME set "CODEX_HOME=%USERPROFILE%\.codex"
set "DEST=%CODEX_HOME%\skills\codex-disk-insight"
if exist "%DEST%" (
 echo Skill already exists. No files overwritten.
 pause
 exit /b 1
)
"%SystemRoot%\System32\robocopy.exe" "%~dp0skills\codex-disk-insight" "%DEST%" /E /XJ /R:1 /W:1 /NFL /NDL /NJH /NJS
if errorlevel 8 (
 echo Install failed. Check destination permissions.
 pause
 exit /b 1
)
echo Installed. Restart Codex and type $codex-disk-insight
pause
