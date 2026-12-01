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

"%PYTHON_EXE%" "%PROJECT_DIR%painel_web.py" %*
set "PANEL_EXIT_CODE=%ERRORLEVEL%"
if not "%PANEL_EXIT_CODE%"=="0" (
    echo.
    echo O painel web encerrou com erro %PANEL_EXIT_CODE%.
    pause
)
exit /b %PANEL_EXIT_CODE%
