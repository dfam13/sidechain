@echo off
setlocal
set NoDefaultCurrentDirectoryInExePath=1
set SIDECHAIN_PLUGIN=1
python -I -S -c "import sys; sys.path.append(sys.argv.pop(1)); from sidechain.cli import main; sys.exit(main())" "%~dp0..\src" %*
