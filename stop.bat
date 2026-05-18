@echo off
echo Opresc serverul Docker...
docker compose down

echo Inchid ferestrele de client si Streamlit...
taskkill /FI "WINDOWTITLE eq Client-1*" /T /F > nul 2>&1
taskkill /FI "WINDOWTITLE eq Client-2*" /T /F > nul 2>&1
taskkill /FI "WINDOWTITLE eq Streamlit*" /T /F > nul 2>&1

echo Toate componentele oprite.
exit /b
