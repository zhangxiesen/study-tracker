@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Installing dependencies...
pip install -r requirements.txt -q
echo.
echo Starting server at http://localhost:5000
echo Press Ctrl+C to stop
python app.py
pause
