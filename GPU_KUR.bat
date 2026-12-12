@echo off
cd /d "%~dp0"
echo Ekran karti ile gorsel uretimi kuruluyor (bir kez, yaklasik 3 GB + ilk gorselde 7 GB model indirilir).
py -3 -m pip install torch --index-url https://download.pytorch.org/whl/cu124 || py -3 -m pip install torch --index-url https://download.pytorch.org/whl/cu121 || py -3 -m pip install torch
py -3 -m pip install diffusers transformers accelerate safetensors
echo.
echo Bitti. Paneli yeniden ac: "Ekran karti" kutusu yesil olmali.
pause
