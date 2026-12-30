@echo off
REM NOTE: this starts the OLD chat-only page. The current app is started with ./run.sh (Linux) at http://127.0.0.1:8000
REM MSEDCL Chatbot Startup Script for Windows

echo.
echo 🚀 Starting MSEDCL Chatbot...
echo.

REM Check if virtual environment exists
if not exist "venv" (
    echo 📦 Creating virtual environment...
    python -m venv venv
)

REM Activate virtual environment
echo ✓ Activating virtual environment...
call venv\Scripts\activate.bat

REM Install/update dependencies
echo 📚 Checking dependencies...
pip install -q -r requirements.txt

REM Check if .env exists
if not exist ".env" (
    echo ⚠️  .env file not found. Creating from template...
    copy .env.example .env
    echo ⚠️  Please edit .env with your database credentials
    pause
)

REM Check database connection
echo 🗄️  Checking database connection...
python -c "
import os
from dotenv import load_dotenv
import psycopg2

load_dotenv()
try:
    conn = psycopg2.connect(
        host=os.getenv('DB_HOST', 'localhost'),
        port=os.getenv('DB_PORT', '5432'),
        user=os.getenv('DB_USER', 'postgres'),
        password=os.getenv('DB_PASSWORD', 'password'),
        database=os.getenv('DB_NAME', 'msedcl_poles')
    )
    print('✓ Database connection successful!')
    conn.close()
except Exception as e:
    print(f'✗ Database connection failed: {e}')
    print('Please run: python setup_db.py')
    pause
    exit(1)
"

if errorlevel 1 (
    pause
    exit /b 1
)

REM Start the backend
echo.
echo 🎯 Starting MSEDCL Chatbot Backend...
echo ════════════════════════════════════════════════════════════════════
echo.
echo ✓ Backend running on: http://localhost:5000
echo ✓ Open http://localhost:8000/index.html in your browser
echo.
echo To stop the server: Press Ctrl+C
echo.
echo ════════════════════════════════════════════════════════════════════
echo.

python app.py

pause
