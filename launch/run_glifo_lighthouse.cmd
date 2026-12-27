@echo off
chcp 65001 >nul
cd /d "%~dp0"
py -3.14 -I -X utf8 "%~dp0..\tools\launch\run_game.py" slot_glifo_lighthouse --out "%~dp0..\results"
echo Код завершення: %errorlevel% (0 добре, 1 розбіжності, 2 не запустилось, 3 секрет, 5 сервер відмовив)
pause
