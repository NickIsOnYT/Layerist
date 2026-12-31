@echo off
REM Build Layerist (Flutter) release binaries into .\builds\
setlocal
cd /d "%~dp0"

if not exist builds mkdir builds

echo === Building Windows release ===
pushd layerist_app
call flutter build windows --release
if errorlevel 1 (
    echo Windows build failed.
    popd
    exit /b 1
)

REM Copy the full release folder (exe + dlls + data)
if exist "..\builds\windows" rmdir /s /q "..\builds\windows"
robocopy "build\windows\x64\runner\Release" "..\builds\windows" /E /NFL /NDL /NJH /NJS >nul
popd

echo === Building Android APK ===
pushd layerist_app
call flutter build apk --release
if not errorlevel 1 (
    if not exist "..\builds\android" mkdir "..\builds\android"
    copy /y "build\app\outputs\flutter-apk\app-release.apk" "..\builds\android\layerist.apk" >nul
    echo APK copied to builds\android\layerist.apk
) else (
    echo Android build skipped or failed - no device or sdk.
)
popd

echo.
echo Done. Outputs:
echo   builds\windows\layerist_app.exe
echo   builds\android\layerist.apk
endlocal
