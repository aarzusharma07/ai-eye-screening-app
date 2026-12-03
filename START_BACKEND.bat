@echo off
echo ============================================
echo  Glaucoma Eye Screening - Backend Startup
echo ============================================
echo.
echo Starting PostgreSQL + FastAPI via Docker Compose...
echo.
cd /d "%~dp0backend"
docker compose up --build -d
echo.
echo Waiting for services to start...
timeout /t 10 /nobreak >nul
echo.
echo Backend is now running at: http://localhost:8000
echo API Docs:                  http://localhost:8000/docs
echo Health check:              http://localhost:8000/
echo.
echo Default login credentials:
echo   Username: doctor   Password: password
echo   Username: nurse    Password: password
echo   Username: admin    Password: password
echo.
echo Press any key to view running containers...
pause >nul
docker compose ps
