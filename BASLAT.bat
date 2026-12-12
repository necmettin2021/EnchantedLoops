@echo off
cd /d "%~dp0"
set PYTHONDONTWRITEBYTECODE=1
py -3 -c "import numpy, PIL, googleapiclient, google_auth_oauthlib" 2>nul || py -3 -m pip install -q numpy pillow google-api-python-client google-auth-oauthlib
echo Enchanted Patron Paneli aciliyor... Bu pencereyi KAPATMA.
py -3 panel.py
pause
