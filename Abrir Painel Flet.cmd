@echo off
setlocal
set "PROJECT_DIR=%~dp0"
set "PYTHON_EXE=%PROJECT_DIR%.venv\Scripts\python.exe"

if not exist "%PYTHON_EXE%" set "PYTHON_EXE=%PROJECT_DIR%server\.venv\Scripts\python.exe"
if not exist "%PYTHON_EXE%" (
    echo Ambiente virtual nao encontrado em .venv ou server\.venv.
    echo Consulte server\README.md para instalar as dependencias.
    pause
    exit /b 1
)

if not exist "%PROJECT_DIR%server\flet_console.py" (
    echo Painel nao encontrado em server\flet_console.py.
    pause
    exit /b 1
)

if /I "%~1"=="--check" goto check

pushd "%PROJECT_DIR%server"
"%PYTHON_EXE%" flet_console.py
set "PANEL_EXIT_CODE=%ERRORLEVEL%"
popd

if not "%PANEL_EXIT_CODE%"=="0" (
    echo.
    echo O painel encerrou com erro %PANEL_EXIT_CODE%.
    pause
)
exit /b %PANEL_EXIT_CODE%

:check
pushd "%PROJECT_DIR%server"
"%PYTHON_EXE%" -c "import flet_console; print('Painel Flet pronto para abrir.')"
set "PANEL_EXIT_CODE=%ERRORLEVEL%"
popd
exit /b %PANEL_EXIT_CODE%
