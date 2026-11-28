@echo off
setlocal EnableExtensions DisableDelayedExpansion

set "GRAPH_REPOSITORY=https://github.com/AmrNabil12/GraduationProjectGraph.git"
set "GRAPH_BRANCH=project-graph"
set "GRAPH_EXIT_CODE=1"

pushd "%~dp0" >nul 2>&1
if errorlevel 1 goto folder_error

where git >nul 2>&1
if errorlevel 1 goto missing_git
if not exist "index.html" goto missing_page

git rev-parse --is-inside-work-tree >nul 2>&1
if errorlevel 1 goto missing_repository

set "GRAPH_REMOTE="
for /f "delims=" %%R in ('git remote get-url origin 2^>nul') do set "GRAPH_REMOTE=%%R"
if /i not "%GRAPH_REMOTE%"=="%GRAPH_REPOSITORY%" goto wrong_repository

set "GRAPH_CURRENT_BRANCH="
for /f "delims=" %%B in ('git symbolic-ref --quiet --short HEAD 2^>nul') do set "GRAPH_CURRENT_BRANCH=%%B"
if not "%GRAPH_CURRENT_BRANCH%"=="%GRAPH_BRANCH%" goto wrong_branch

git diff --quiet HEAD -- index.html
set "GRAPH_DIFF_EXIT=%errorlevel%"
if "%GRAPH_DIFF_EXIT%"=="0" goto push_page
if not "%GRAPH_DIFF_EXIT%"=="1" goto git_error

echo Committing index.html...
git commit --only -m "Update graph viewer index.html" -- index.html
if errorlevel 1 goto git_error

:push_page
echo Pushing index.html to %GRAPH_BRANCH%...
git push "%GRAPH_REPOSITORY%" HEAD:refs/heads/%GRAPH_BRANCH%
if errorlevel 1 goto push_error
echo.
echo Published index.html successfully.
set "GRAPH_EXIT_CODE=0"
goto finish

:missing_git
echo ERROR: Git is unavailable. Install Git for Windows and run this file again.
goto finish

:missing_page
echo ERROR: index.html is missing from this folder.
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
