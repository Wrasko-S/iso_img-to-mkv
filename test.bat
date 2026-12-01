@echo off
pushd "%~dp0"
python "%~dp0iso_to_mkv.py" --test %*
popd
pause
