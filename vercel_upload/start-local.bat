@echo off
rem Starts the slide tool on this PC together with the image helper (needed for image links in "Sheet to MCQ").
rem Requires Python 3 (https://www.python.org). Leave this window open while you work.
cd /d "%~dp0"
where py >nul 2>nul && (py -3 serve.py) || (python serve.py)
pause
