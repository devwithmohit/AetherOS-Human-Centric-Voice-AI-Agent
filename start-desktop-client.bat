@echo off
REM 🚀 Start Aether Desktop Client on Windows
REM Run this in PowerShell or CMD, NOT in WSL!

echo 🚀 Starting Aether Desktop Client...
echo.

cd /d D:\Jarvis-voice-agent\desktop-client

REM Check if node_modules exists
if not exist node_modules (
    echo 📦 Installing dependencies...
    bun install
    if %errorlevel% neq 0 (
        echo ❌ Bun not found, trying npm...
        npm install
    )
    echo.
)

echo 🎯 Starting Electron app...
echo.
echo ✅ When Electron window opens:
echo    1. Press F12 to open DevTools
echo    2. Check console for: window.electron
echo    3. Try: "play ninja hattori on youtube"
echo.

bun run dev

pause
