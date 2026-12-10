@echo off
setlocal
if exist "%~dp0StarwardWithBGM.exe" (
    start "" /b "%~dp0StarwardWithBGM.exe" %*
) else if exist "%~dp0StarwardPlayer.exe" (
    start "" /b "%~dp0StarwardPlayer.exe" --launch-game %*
) else (
    start "" /b "%~dp0NEW_SWplayer.exe" --launch-game %*
)
exit /b %errorlevel%
