# ⚡ MSEDCL Chatbot - Quick Start Guide

Get your MSEDCL Chatbot running in **5 minutes**!

## Prerequisites Check ✅

Before starting, verify you have:

```bash
# Check Python version (3.8+)
python --version

# Check PostgreSQL is installed
psql --version

# Check pip is installed
pip --version
```

## Step 1: Navigate to Project Folder

```bash
cd /home/tusharautade/Projects/MSEDCL\ CHATBOT_2
```

## Step 2: Configure Database

Edit `.env` file with your PostgreSQL credentials:

```bash
# Create .env from template
cp .env.example .env

# Edit .env (use your favorite editor)
nano .env
```

Example `.env`:
```
DB_HOST=localhost
DB_PORT=5432
DB_NAME=msedcl_poles
DB_USER=postgres
DB_PASSWORD=your_password
```

## Step 3: Setup Database (First Time Only)

```bash
# Create virtual environment
python -m venv venv

# Activate it
source venv/bin/activate  # Linux/Mac
# OR
venv\Scripts\activate  # Windows

# Install dependencies
pip install -r requirements.txt

# Setup and import database
python setup_db.py
```

## Step 4: Run the Chatbot

### Option A: Linux/Mac (Recommended)

```bash
chmod +x run.sh
./run.sh
```

### Option B: Windows

```bash
run.bat
```

### Option C: Manual

```bash
# Terminal 1 - Backend
python app.py

# Terminal 2 - Frontend (optional, for easy access)
python -m http.server 8000
```

## Step 5: Access the Chatbot

### If using run.sh/run.bat:
- Backend: http://localhost:5000
- Frontend: Open `index.html` in your browser

### If using http.server:
- Open: http://localhost:8000/index.html

## Step 6: Start Chatting!

Try these sample queries:

```
1. "How many assets do we have?"
2. "Show asset types"
3. "What are active connections?"
4. "Total poles"
5. "Asset distribution"
```

## 🎉 Success!

You should see:
- ✓ Backend running on http://localhost:5000
- ✓ Chatbot UI responding to queries
- ✓ Database statistics displayed

## Troubleshooting

### "psycopg2 not installed"
```bash
pip install -r requirements.txt
```

### "Database connection failed"
```bash
# Check PostgreSQL is running
# Edit .env with correct credentials
# Run: python setup_db.py
```

### "Port 5000 already in use"
Edit `app.py`:
```python
app.run(debug=True, host='0.0.0.0', port=5001)  # Change 5000 to 5001
```

### "Frontend shows error"
1. Check backend is running (`http://localhost:5000/api/health`)
2. Open browser console (F12) to see errors
3. Verify CORS is enabled (it is by default)

## What's Included 📦

✅ Flask backend API  
✅ Modern responsive UI  
✅ Database query processing  
✅ Real-time chat interface  
✅ Asset search functionality  
✅ Network statistics  
✅ Connection monitoring  

## Next Steps 🚀

1. **Customize**: Edit queries in `app.py` → `process_query()` function
2. **Enhance UI**: Modify `index.html` for custom styling
3. **Add Features**: Use `query_processor.py` for advanced queries
4. **Deploy**: Follow deployment guide in README.md

## Support 📞

If you encounter issues:

1. Check README.md for detailed documentation
2. Verify database connection: `python setup_db.py`
3. Check backend logs in terminal
4. Review browser console (F12)

## Performance Tips ⚡

- Use Chrome/Firefox for best performance
- Keep backend terminal running
- Close unused browser tabs
- First query may take 1-2 seconds

---

**Ready to chat with your database!** 🎉

For more info, see `README.md`
