@echo off
schtasks /Create /TN QATestRunner /SC ONSTART /RU SYSTEM /F /TR "powershell.exe -NoProfile -ExecutionPolicy Bypass -File C:\OEM\boot-task.ps1" || exit /b 1
shutdown.exe /s /t 0
