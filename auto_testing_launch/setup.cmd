@echo off
chcp 65001 >nul
cd /d "%~dp0"
py -3.14 -V >nul 2>&1 || (echo Немає Python 3.14: https://www.python.org/downloads/ & pause & exit /b 2)
node -v >nul 2>&1 || (echo Немає Node.js: https://nodejs.org/ & pause & exit /b 2)
py -3.14 -X utf8 "%~dp0..\tools\launch\setup_check.py"
pause
