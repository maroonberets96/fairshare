@echo off
cd /d "%~dp0"
echo Building FairShare.exe ...
python -m PyInstaller --noconfirm --clean --onefile --windowed ^
  --name "FairShare" ^
  --icon "ui\icon.ico" ^
  --add-data "ui;ui" ^
  --hidden-import pypdf ^
  --distpath ".." ^
  --workpath "%TEMP%\fairshare_build" --specpath "%TEMP%\fairshare_build" ^
  fairshare.py
echo.
echo Done. Output: ..\FairShare.exe
pause
