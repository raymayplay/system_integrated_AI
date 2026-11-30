@echo off
cd /d "%~dp0"
rem 1) The Python that last ran Ray (saved by pew.py), so voice and agent packages are there.
set "RAYPY="
if exist "%USERPROFILE%\.ray\pythonw.txt" set /p RAYPY=<"%USERPROFILE%\.ray\pythonw.txt"
if defined RAYPY if exist "%RAYPY%" (
  start "" "%RAYPY%" "%~dp0pew.py"
  exit /b
)
rem 2) A project venv or a conda env named "ray" in the usual places.
for %%P in (
  ".venv\Scripts\pythonw.exe"
  "%USERPROFILE%\anaconda3\envs\ray\pythonw.exe"
  "%USERPROFILE%\miniconda3\envs\ray\pythonw.exe"
  "%LOCALAPPDATA%\anaconda3\envs\ray\pythonw.exe"
  "%LOCALAPPDATA%\miniconda3\envs\ray\pythonw.exe"
  "%PROGRAMDATA%\anaconda3\envs\ray\pythonw.exe"
  "%PROGRAMDATA%\miniconda3\envs\ray\pythonw.exe"
) do (
  if exist %%P (
    start "" %%P "%~dp0pew.py"
    exit /b
  )
)
echo Could not find Ray's Python environment.
echo Open Anaconda Prompt and run:  conda activate ray  then  python pew.py  once, and this launcher will work.
pause
