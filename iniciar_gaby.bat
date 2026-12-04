@echo off
echo ===============================================================================
echo          GABY ARQUITECTA - COPILOTO DE INGENIERIA (Modo Consola + Web)
echo ===============================================================================

set HF_HUB_DISABLE_SYMLINKS_WARNING=1
set PYTHONWARNINGS=ignore
set COQUI_TOS_AGREED=1
set PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
set PYTHONIOENCODING=utf-8
set GABY_UI_PORT=5050

echo Activando entorno virtual...
call .\.venv\Scripts\activate.bat

echo Iniciando modulos de Gaby Arquitecta en http://127.0.0.1:5050 ...
python cerebro.py

pause
