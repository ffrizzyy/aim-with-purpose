@echo off
cd /d "%~dp0"
echo Installing build dependencies...
python -m pip install -r requirements.txt -r requirements-build.txt || goto :error
echo Building dist\Aim with Purpose.exe ...
python -m PyInstaller --noconfirm --clean --onefile --noconsole ^
  --name "Aim with Purpose" ^
  --icon "packaging\awp.ico" ^
  --version-file "packaging\version_info.txt" ^
  --collect-all yt_dlp ^
  app.py || goto :error
echo.
echo Done: dist\Aim with Purpose.exe
pause
exit /b 0

:error
echo.
echo Build failed.
pause
exit /b 1
