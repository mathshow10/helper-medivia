@echo off
cd /d "%~dp0"
python painel.py --verificar
echo.
python painel.py --teste
pause
