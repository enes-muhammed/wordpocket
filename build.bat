@echo off
REM ---------------------------------------------------------------------------
REM Wordpocket - Windows build script (PyInstaller)
REM
REM Produces a single bundled application in  dist\Wordpocket\Wordpocket.exe
REM User data is always stored in  %LOCALAPPDATA%\Wordpocket  (never inside the
REM bundle), so it survives upgrades of the executable.
REM ---------------------------------------------------------------------------
setlocal

echo [1/4] Checking PyInstaller...
python -m PyInstaller --version >nul 2>&1
if errorlevel 1 (
    echo PyInstaller not found. Installing...
    python -m pip install --upgrade pyinstaller
    if errorlevel 1 (
        echo Failed to install PyInstaller. Aborting.
        exit /b 1
    )
)

echo [2/4] Cleaning previous build...
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist

echo [3/4] Building Wordpocket.exe...
python -m PyInstaller ^
    --noconfirm ^
    --clean ^
    --name Wordpocket ^
    --windowed ^
    --add-data "assets;assets" ^
    --collect-all langid ^
    --collect-submodules pynput ^
    --hidden-import pynput.keyboard._win32 ^
    --hidden-import pynput.mouse._win32 ^
    --hidden-import requests ^
    main.py
if errorlevel 1 (
    echo Build failed.
    exit /b 1
)

echo [4/4] Done.
echo Executable:  dist\Wordpocket\Wordpocket.exe
endlocal
