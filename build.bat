@echo off
cd /d "%~dp0"
python -m pip install -r requirements.txt
python -m PyInstaller --noconsole --onefile --name Mcsv --icon assets\app.ico --add-data "assets;assets" main.py
echo.
echo Done: dist\Mcsv.exe
pause
