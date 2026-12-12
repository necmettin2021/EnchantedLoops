@echo off
cd /d "%~dp0"
set PYTHONDONTWRITEBYTECODE=1
schtasks /Create /SC DAILY /TN "Enchanted Panel" /TR "\"%~dp0BASLAT.bat\"" /ST 08:50 /F
echo.
echo Tamam: Windows her gun 08:50 de paneli kendiliginden acar. Otomatik modu panelden ac.
pause
