@echo off
chcp 65001 >nul
title 精灵图切割工具
echo ==================================================
echo   精灵图切割工具 - Web 版
echo ==================================================
echo.
set /p port="请输入端口号（默认 8080，直接回车用默认值）: "
if "%port%"=="" set port=8080
echo.
echo 正在启动服务，请稍候...
echo 启动后浏览器会自动打开 http://localhost:%port%
echo.
start http://localhost:%port%
python "%~dp0server.py" --port %port%
pause
