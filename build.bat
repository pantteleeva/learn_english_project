@echo off
setlocal
cd /d "%~dp0"

echo === 1. Dependencies ===
python -m pip install -r requirements.txt pyinstaller || goto :error

echo === 2. Build PyInstaller ===
pyinstaller app.spec --noconfirm || goto :error

echo === 3. Portable version ===
if exist dist\portable rmdir /s /q dist\portable
xcopy /e /i /q dist\EnglishSpelling dist\portable\EnglishSpelling >nul
type nul > dist\portable\EnglishSpelling\portable.flag
powershell -NoProfile -Command "Compress-Archive -Path dist\portable\EnglishSpelling -DestinationPath dist\EnglishSpelling-portable.zip -Force"

echo === 4. Installer Inno Setup ===
set ISCC="%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not exist %ISCC% goto :no_inno
%ISCC% installer.iss || goto :error
goto :done

:no_inno
echo Inno Setup not found. Only portable archive created.

:done
echo Done!
exit /b 0

:error
echo Build failed!
exit /b 1
