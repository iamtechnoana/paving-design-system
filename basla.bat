@echo off
echo Tas Kaplama Tasarim Sistemi baslatiliyor...
cd /d "%~dp0"
"C:\Users\90531\anaconda3\envs\paving\Scripts\streamlit.exe" run app.py --server.port 8501 --server.address localhost
pause
