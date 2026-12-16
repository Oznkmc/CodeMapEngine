@echo off
rem CodeMap: backend ve frontend tek tikla baslar (baslat.ps1 calistirir)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0baslat.ps1" %*
if errorlevel 1 pause
