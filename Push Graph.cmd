@echo off
setlocal EnableExtensions DisableDelayedExpansion

set "GRAPH_REPOSITORY=https://github.com/AmrNabil12/GraduationProjectGraph.git"
set "GRAPH_BRANCH=project-graph"
set "GRAPH_EXIT_CODE=1"
set "GRAPH_PAGE_CHANGED=0"
if not defined GRAPH_SOURCE_ROOT set "GRAPH_SOURCE_ROOT=D:\GraduationProject"

pushd "%~dp0" >nul 2>&1
if errorlevel 1 goto folder_error

where git >nul 2>&1
if errorlevel 1 goto missing_git
if not exist "index.html" goto missing_page
if not exist "refresh_graph.py" goto missing_refresher

git rev-parse --is-inside-work-tree >nul 2>&1
if errorlevel 1 goto missing_repository

set "GRAPH_REMOTE="
for /f "delims=" %%R in ('git remote get-url origin 2^>nul') do set "GRAPH_REMOTE=%%R"
if /i not "%GRAPH_REMOTE%"=="%GRAPH_REPOSITORY%" goto wrong_repository

set "GRAPH_CURRENT_BRANCH="
for /f "delims=" %%B in ('git symbolic-ref --quiet --short HEAD 2^>nul') do set "GRAPH_CURRENT_BRANCH=%%B"
if not "%GRAPH_CURRENT_BRANCH%"=="%GRAPH_BRANCH%" goto wrong_branch

set "GRAPH_PYTHON=%GRAPH_SOURCE_ROOT%\venv\Scripts\python.exe"
if exist "%GRAPH_PYTHON%" goto refresh_page
where python >nul 2>&1
if errorlevel 1 goto missing_python
set "GRAPH_PYTHON=python"

:refresh_page
echo Saving the latest codebase-memory watcher data into index.html...
"%GRAPH_PYTHON%" "%~dp0refresh_graph.py" --source-root "%GRAPH_SOURCE_ROOT%"
if errorlevel 1 goto refresh_error

git diff --quiet HEAD -- index.html
set "GRAPH_DIFF_EXIT=%errorlevel%"
if "%GRAPH_DIFF_EXIT%"=="0" goto unchanged_page
if not "%GRAPH_DIFF_EXIT%"=="1" goto git_error

echo Committing index.html...
git commit --only -m "Update graph viewer index.html" -- index.html
if errorlevel 1 goto git_error
set "GRAPH_PAGE_CHANGED=1"
goto push_page

:unchanged_page
echo No new graph snapshot to commit. Checking for unpushed commits...

:push_page
echo Pushing to %GRAPH_REPOSITORY% branch %GRAPH_BRANCH%...
git push origin HEAD:refs/heads/%GRAPH_BRANCH%
if errorlevel 1 goto push_error
echo.
if "%GRAPH_PAGE_CHANGED%"=="1" echo Published the updated index.html successfully.
if "%GRAPH_PAGE_CHANGED%"=="0" echo The remote branch is synchronized. No new snapshot commit was needed.
git log -1 --format="Latest commit: %%h %%s"
echo Repository: https://github.com/AmrNabil12/GraduationProjectGraph/tree/%GRAPH_BRANCH%
set "GRAPH_EXIT_CODE=0"
goto finish

:missing_git
echo ERROR: Git is unavailable. Install Git for Windows and run this file again.
goto finish

:missing_python
echo ERROR: Python is unavailable. Restore the project's venv or install Python.
goto finish

:missing_page
echo ERROR: index.html is missing from this folder.
goto finish

:missing_refresher
echo ERROR: refresh_graph.py is missing. Restore it from the graph repository.
goto finish

:missing_repository
echo ERROR: This folder must be a Git checkout of GraduationProjectGraph.
goto finish

:wrong_repository
echo ERROR: The origin remote must be %GRAPH_REPOSITORY%
goto finish

:wrong_branch
echo ERROR: Open the project-graph branch before publishing index.html.
goto finish

:refresh_error
echo ERROR: The current graph could not be saved. Keep the codebase-memory watcher running and retry.
goto finish

:git_error
echo ERROR: Git could not prepare the index.html commit. Review its message above.
goto finish

:push_error
echo ERROR: The push failed. Review the Git message above, then run this file again.
goto finish

:folder_error
echo ERROR: The graph folder could not be opened.
goto pause_and_exit

:finish
popd

:pause_and_exit
if /i not "%~1"=="--no-pause" pause
exit /b %GRAPH_EXIT_CODE%
