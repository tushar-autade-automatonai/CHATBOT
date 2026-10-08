#!/bin/bash

# MSEDCL Chatbot Startup Script

echo "🚀 Starting MSEDCL Chatbot..."

# Check if virtual environment exists
if [ ! -d "venv" ]; then
    echo "📦 Creating virtual environment..."
    python3 -m venv venv
fi

# Activate virtual environment
echo "✓ Activating virtual environment..."
source venv/bin/activate

# Install/update dependencies
echo "📚 Checking dependencies..."
pip install -q -r requirements.txt

# Check if .env exists
if [ ! -f ".env" ]; then
    echo "⚠️  .env file not found. Creating from template..."
    cp .env.example .env
    echo "⚠️  Please edit .env with your database credentials"
    read -p "Press Enter to continue..."
fi

# Check database
echo "🗄️  Checking database connection..."
python3 -c "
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
    exit(1)
"

if [ $? -ne 0 ]; then
    read -p "Press Enter to exit..."
    exit 1
fi

# Start the backend
echo ""
echo "🎯 Starting MSEDCL Chatbot Backend..."
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo ""
echo "✓ Backend running on: http://localhost:5000"
echo "✓ Open http://localhost:8000/index.html in your browser"
echo ""
echo "To stop the server: Press Ctrl+C"
echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo ""

python app.py
