@echo off
chcp 65001 >nul
rem Переключаем консоль в UTF-8, чтобы русский текст не превращался в кракозябры.
rem ---------------------------------------------------------------------------
rem  Запуск бота «в один клик» (Windows).
rem
rem  Использование (двойной клик по файлу или из cmd):
rem      start.bat            — подготовить окружение и запустить бота
rem      start.bat --check    — только самодиагностика
rem      start.bat --reinstall — переустановить зависимости
rem ---------------------------------------------------------------------------
setlocal EnableDelayedExpansion
cd /d "%~dp0"

set "VENV_DIR=.venv"
set "MODE=run"

if /I "%~1"=="--check" set "MODE=check"
if /I "%~1"=="--reinstall" if exist "%VENV_DIR%" rmdir /s /q "%VENV_DIR%"
if /I "%~1"=="--help" (
    echo start.bat            - подготовить окружение и запустить бота
    echo start.bat --check    - только самодиагностика
    echo start.bat --reinstall - переустановить зависимости
    exit /b 0
)

rem --- 1. Python -------------------------------------------------------------
where py >nul 2>&1
if %ERRORLEVEL%==0 (
    set "PYTHON_BIN=py -3"
) else (
    where python >nul 2>&1
    if !ERRORLEVEL!==0 (
        set "PYTHON_BIN=python"
    ) else (
        echo [ОШИБКА] Python не найден. Установите Python 3.11+ с python.org
        echo           и обязательно включите галочку "Add python.exe to PATH".
        pause
        exit /b 1
    )
)

%PYTHON_BIN% -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>&1
if not %ERRORLEVEL%==0 (
    echo [ОШИБКА] Нужен Python 3.11 или новее. Текущая версия:
    %PYTHON_BIN% --version
    pause
    exit /b 1
)
echo [OK] Python найден.

rem --- 2. Виртуальное окружение ---------------------------------------------
if not exist "%VENV_DIR%\Scripts\python.exe" (
    echo [..] Создаю виртуальное окружение .venv (один раз)
    %PYTHON_BIN% -m venv "%VENV_DIR%"
    if not exist "%VENV_DIR%\Scripts\python.exe" (
        echo [ОШИБКА] Не удалось создать venv.
        pause
        exit /b 1
    )
)

set "VPY=%VENV_DIR%\Scripts\python.exe"

"%VPY%" -c "import aiogram" >nul 2>&1
if not %ERRORLEVEL%==0 (
    echo [..] Устанавливаю зависимости (1-3 минуты)
    "%VPY%" -m pip install --quiet --upgrade pip
    "%VPY%" -m pip install --quiet -r requirements.txt
    if not %ERRORLEVEL%==0 (
        echo [ОШИБКА] Не удалось установить зависимости.
        pause
        exit /b 1
    )
)
echo [OK] Зависимости на месте.

rem --- 3. Файл .env ----------------------------------------------------------
if not exist ".env" (
    if exist ".env.example" (
        copy /y ".env.example" ".env" >nul
        echo.
        echo [ВАЖНО] Создан файл .env.
        echo          Откройте его в Блокноте и впишите BOT_TOKEN и ADMIN_IDS:
        echo              notepad .env
        echo          Затем снова запустите start.bat
        echo.
        pause
        exit /b 0
    )
    echo [ОШИБКА] Нет .env — скопируйте .env.example в .env и заполните BOT_TOKEN.
    pause
    exit /b 1
)

rem --- 4. Диагностика --------------------------------------------------------
echo.
echo [..] Проверяю конфигурацию и базу (без сети)
"%VPY%" -m app.doctor
if not %ERRORLEVEL%==0 (
    echo.
    echo [ОШИБКА] Диагностика нашла проблемы (см. отметки [X] выше).
    pause
    exit /b 1
)

if /I "%MODE%"=="check" (
    echo.
    echo [OK] Проверка пройдена. Запуск бота: start.bat
    pause
    exit /b 0
)

rem --- 5. Запуск -------------------------------------------------------------
echo.
echo [..] Запускаю бота. Остановить: Ctrl+C
echo.
"%VPY%" -m app.main

echo.
echo Бот остановлен.
pause
