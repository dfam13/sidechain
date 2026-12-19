@echo off
setlocal
set "PYTHONPATH=%~dp0..\src"
set SIDECHAIN_PLUGIN=1
python -m sidechain %*
