@echo off
title Activitate 20 - Start
cls

echo ===============================================
echo  Activitate 20 - Actualizarea aplicatiilor
echo ===============================================

if not exist download_history.json (
    echo {} > download_history.json
)

echo [1/4] Pornesc serverul in Docker...
docker compose up -d --build

timeout /t 3 /nobreak > nul

echo [2/4] Pornesc client-1...
start "Client-1" cmd /k "python client.py client-1"

timeout /t 1 /nobreak > nul

echo [3/4] Pornesc client-2...
start "Client-2" cmd /k "python client.py client-2"

echo [4/4] Pornesc Streamlit...
start "Streamlit" cmd /k "streamlit run streamlit_app.py --server.port 8501"

echo.
echo Toate componentele au fost lansate.
echo   Server:    localhost:5000  (Docker)
echo   Streamlit: http://localhost:8501
echo.
exit /b
