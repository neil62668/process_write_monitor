@echo off
setlocal EnableDelayedExpansion
chcp 65001 >nul
title Building Process Write Monitor EXE (Reusable VENV - Python 3.12)

cd /d "%~dp0"

:: 0. 定義目標主程式與輸出 EXE 名稱
set "TARGET_SCRIPT=ssd_monitor.py"
set "TARGET_NAME=Process Write Monitor"
set "EXE_NAME=ProcessWriteMonitor.exe"

echo ===================================================
echo   Target Script: !TARGET_SCRIPT! (!TARGET_NAME!)
echo ===================================================

:: 1. 定義 Windows 系統中 Python 3.12 的實體安裝路徑
set "USER_PYTHON=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"

:: 2. 定義專屬 Python 3.12 虛擬環境中的執行檔路徑
set "VENV_DIR=venv_build"
set "VENV_PYTHON=%VENV_DIR%\Scripts\python.exe"
set "VENV_PYINSTALLER=%VENV_DIR%\Scripts\pyinstaller.exe"

:: 3. 清理舊的建置產物與快取 (.mypy_cache, build, dist)
echo ===================================================
echo   Cleaning old build/, dist/ and .mypy_cache...
echo ===================================================
if exist "build" rd /s /q "build"
if exist "dist" rd /s /q "dist"
if exist ".mypy_cache" rd /s /q ".mypy_cache"

:: 4. 檢查並建立/啟用獨立的 venv 環境
if not exist "%VENV_DIR%" (
    echo ===================================================
    echo   [VENV] Creating clean Python 3.12 virtual environment...
    echo ===================================================
    "%USER_PYTHON%" -m venv "%VENV_DIR%"
    if !ERRORLEVEL! NEQ 0 (
        echo   ERROR: Failed to create virtual environment using "%USER_PYTHON%".
        pause
        exit /b 1
    )

    echo ===================================================
    echo   [VENV] Installing required packages for the first time...
    echo ===================================================
    "%VENV_PYTHON%" -m pip install --upgrade pip >nul
    "%VENV_PYTHON%" -m pip install wxPython types-psutil psutil pyinstaller
    if !ERRORLEVEL! NEQ 0 (
        echo   ERROR: Failed to install required packages.
        pause
        exit /b 1
    )
) else (
    echo ===================================================
    echo   [VENV] Using existing %VENV_DIR% environment...
    echo ===================================================
)

:: 印出內部 Python 版本確保建置環境正確
echo   [VENV Version Check]
"%VENV_PYTHON%" --version
echo.

:: 5. 檢查內嵌 Icon 檔案是否存在
set "ICON_ARGS="
if exist "disk-green.ico" (
    set "ICON_ARGS=!ICON_ARGS! --icon=disk-green.ico --add-data "disk-green.ico;.""
) else (
    echo   [WARN] disk-green.ico not found in current folder. Will use fallback icon if needed.
)

if exist "disk-red.ico" (
    set "ICON_ARGS=!ICON_ARGS! --add-data "disk-red.ico;.""
) else (
    echo   [WARN] disk-red.ico not found in current folder. Will use fallback icon if needed.
)

:: 6. 設定 PyInstaller 分類排除 (Excludes) 參數
set "EXCLUDES="

:: [類別 1] GUI 與繪圖框架 (已使用 wxPython，排除其他 UI)
set "EXCLUDES=!EXCLUDES! --exclude-module tkinter"

:: [類別 2] 網路通訊、郵件與遠端服務
set "EXCLUDES=!EXCLUDES! --exclude-module ftplib --exclude-module http --exclude-module imaplib --exclude-module poplib --exclude-module smtplib --exclude-module socketserver --exclude-module xmlrpc"

:: [類別 3] 加密與安全 (若無 HTTPS 請求或 Hash 計算需求可排除)
set "EXCLUDES=!EXCLUDES! --exclude-module _hashlib --exclude-module ssl"

:: [類別 4] 多程序與進階併發 (已使用標準 threading，排除其他併發庫)
set "EXCLUDES=!EXCLUDES! --exclude-module asyncio --exclude-module multiprocessing --exclude-module concurrent"

:: [類別 5] 資料庫、壓縮與資料格式 (無 SQLite、特殊壓縮或 XML 需求即可排除)
set "EXCLUDES=!EXCLUDES! --exclude-module dbm --exclude-module sqlite3 --exclude-module xml --exclude-module bz2 --exclude-module lzma --exclude-module zoneinfo"

:: [類別 6] 開發輔助、測試與除錯工具 (生產環境 EXE 無需打包)
set "EXCLUDES=!EXCLUDES! --exclude-module doctest --exclude-module email --exclude-module pdb --exclude-module pstats --exclude-module profile --exclude-module pydoc --exclude-module test --exclude-module unittest"

:: [類別 7] wxPython 未使用的高級介面元件
set "EXCLUDES=!EXCLUDES! --exclude-module wx.activex --exclude-module wx.aui --exclude-module wx.dataview --exclude-module wx.glcanvas --exclude-module wx.grid --exclude-module wx.html2 --exclude-module wx.media --exclude-module wx.propgrid --exclude-module wx.py --exclude-module wx.ribbon --exclude-module wx.stc --exclude-module wx.xrc"

:: 7. 執行 venv 內部的 PyInstaller 打包
echo ===================================================
echo   Starting PyInstaller Build Process (Python 3.12)...
echo ===================================================
"%VENV_PYINSTALLER%" --noconfirm --onefile --windowed ^
  --name "!EXE_NAME:.exe=!" ^
  !ICON_ARGS! ^
  !EXCLUDES! ^
  !TARGET_SCRIPT!

echo.
if %ERRORLEVEL% EQU 0 (
    echo ===================================================
    echo   Build Completed Successfully!

    set "EXE_PATH=dist\!EXE_NAME!"
    if exist "!EXE_PATH!" (
        for %%A in ("!EXE_PATH!") do set "FILE_SIZE_BYTES=%%~zA"

        :: 計算 MB 檔案大小
        set /a "SIZE_MB_INT=!FILE_SIZE_BYTES! / 1048576"
        set /a "SIZE_MB_DEC=(!FILE_SIZE_BYTES! %% 1048576) * 100 / 1048576"
        if !SIZE_MB_DEC! LSS 10 set "SIZE_MB_DEC=0!SIZE_MB_DEC!"

        echo   EXE Location: !EXE_PATH!
        echo   EXE File Size: !SIZE_MB_INT!.!SIZE_MB_DEC! MB ^(!FILE_SIZE_BYTES! bytes^)
    )
    echo ===================================================
) else (
    echo ===================================================
    echo   Build Failed with Error Code: %ERRORLEVEL%
    echo ===================================================
)

echo.