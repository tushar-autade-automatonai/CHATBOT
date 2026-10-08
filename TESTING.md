# 🧪 MSEDCL Chatbot - Testing Guide

Complete guide to test and validate your chatbot installation.

## Pre-Flight Checks ✅

Run these checks before starting the chatbot:

### 1. Python Installation
```bash
python --version
# Expected: Python 3.8 or higher
```

### 2. PostgreSQL Installation
```bash
psql --version
# Expected: psql (PostgreSQL) 12 or higher
```

### 3. Project Files
```bash
cd /home/tusharautade/Projects/MSEDCL\ CHATBOT_2
ls -la
# Should show all project files
```

### 4. Virtual Environment
```bash
python -m venv test_venv
source test_venv/bin/activate
pip --version
deactivate
rm -rf test_venv
```

---

## Installation Validation Tests

### Test 1: Database Connection

```bash
# Create .env file
cp .env.example .env

# Edit with your credentials
nano .env

# Run setup
python setup_db.py
```

**Expected Output**:
```
✓ Database 'msedcl_poles' already exists
✓ Database connection successful!
✓ Found XX tables in the database
✓ Total assets: X,XXX
✓ Total sites: X,XXX
```

### Test 2: Virtual Environment & Dependencies

```bash
python -m venv venv
source venv/bin/activate  # Linux/Mac
# OR
venv\Scripts\activate  # Windows

pip install -r requirements.txt
pip list | grep Flask
pip list | grep SQLAlchemy
pip list | grep psycopg2

deactivate
```

**Expected**:
- Flask 3.0.0
- SQLAlchemy 2.0.23
- psycopg2-binary 2.9.9
- All dependencies installed successfully

### Test 3: Backend Server Start

```bash
source venv/bin/activate
python app.py
```

**Expected Output**:
```
🚀 Starting MSEDCL Chatbot Backend...
Database URL: postgresql://...
 * Running on http://0.0.0.0:5000
 * WARNING in app.run()
```

---

## API Endpoint Tests

### Test 4: Health Check

```bash
# While server is running in another terminal
curl http://localhost:5000/api/health
```

**Expected Response**:
```json
{
  "status": "healthy",
  "timestamp": "2024-01-15T10:30:00.000Z",
  "database": "connected"
}
```

### Test 5: Stats Endpoint

```bash
curl http://localhost:5000/api/stats
```

**Expected Response**:
```json
{
  "success": true,
  "stats": {
    "assets": 5234,
    "sites": 1245,
    "poles": 2456,
    ...
  },
  "timestamp": "..."
}
```

### Test 6: Chat Endpoint

```bash
curl -X POST http://localhost:5000/api/chat \
  -H "Content-Type: application/json" \
  -d '{"message": "How many assets do we have?"}'
```

**Expected Response**:
```json
{
  "success": true,
  "message": "How many assets do we have?",
  "response": "📊 **MSEDCL Database Statistics:**\n• **Total Assets:** 5,234\n...",
  "timestamp": "..."
}
```

### Test 7: Search Endpoint

```bash
curl -X POST http://localhost:5000/api/search \
  -H "Content-Type: application/json" \
  -d '{"term": "POLE"}'
```

**Expected Response**:
```json
{
  "success": true,
  "results": [...],
  "count": 20
}
```

### Test 8: Assets Endpoint

```bash
curl http://localhost:5000/api/assets
```

**Expected Response**:
```json
{
  "total": 50,
  "assets": [...]
}
```

---

## Frontend Testing

### Test 9: HTML File Opening

```bash
# Using file protocol
open index.html  # macOS
xdg-open index.html  # Linux
start index.html  # Windows

# OR using Python server
python -m http.server 8000
# Visit http://localhost:8000/index.html
```

**Expected**:
- Page loads without errors
- Chatbot UI is visible
- Status indicator shows green/active

### Test 10: Chat Functionality

1. Open `index.html` in browser
2. Type in message box: "How many assets?"
3. Click Send button

**Expected**:
- Message appears as user message
- Typing indicator appears
- Bot response appears with data
- No console errors (F12)

### Test 11: UI Responsiveness

```javascript
// Open browser console (F12)
// Test mobile view
// In Chrome DevTools: Ctrl+Shift+M or Cmd+Shift+M

// Check mobile layout works
```

**Expected**:
- Responsive design adjusts to mobile
- Chat remains readable
- Buttons are clickable
- No overflow issues

---

## Database Tests

### Test 12: SQL Query Execution

```bash
psql -h localhost -U postgres -d msedcl_poles
```

Then in psql:

```sql
-- Count assets
SELECT COUNT(*) FROM assets;

-- Get asset types
SELECT asset_type_code, COUNT(*) FROM assets GROUP BY asset_type_code;

-- Check connections
SELECT COUNT(*) FROM asset_connections WHERE connection_status = 'ACTIVE';

-- Verify spatial data
SELECT COUNT(*) FROM assets WHERE geom IS NOT NULL;

-- Exit
\q
```

**Expected**:
- Queries execute successfully
- Results contain data
- Spatial data is populated

### Test 13: Performance Test

```bash
# Time database query
psql -h localhost -U postgres -d msedcl_poles -c \
  "SELECT COUNT(*) FROM asset_connections;"
```

**Expected**:
- Query completes in < 100ms
- No timeout errors

---

## Chatbot Functionality Tests

### Test 14: Query Types

Test each query type with sample questions:

```
1. Count Query
   "How many assets do we have?"
   "Total count of poles"
   
2. Asset Query
   "Show asset types"
   "Transformer distribution"
   
3. Connection Query
   "What are the active connections?"
   "Connection status"
   
4. Status Query
   "System status"
   "Health check"
   
5. Help Query
   "Help"
   "What can you do?"
```

**Expected**:
- Each query returns relevant data
- Responses are formatted properly
- No errors in console

### Test 15: Error Handling

Test error scenarios:

```
1. Empty message
   - Just click Send with empty input
   - Expected: Error message

2. Invalid input
   - Type special characters
   - Expected: Graceful handling

3. Server down
   - Stop backend server
   - Try to chat
   - Expected: Connection error message
```

---

## Performance Tests

### Test 16: Response Time

Measure response time for various queries:

```bash
# Use curl with timing
curl -w "@curl-format.txt" -o /dev/null -s \
  -X POST http://localhost:5000/api/chat \
  -H "Content-Type: application/json" \
  -d '{"message": "How many assets?"}'
```

**Expected**:
- Total time < 500ms
- Database query < 100ms
- API response < 50ms

### Test 17: Concurrent Requests

```bash
# Test with multiple simultaneous requests
for i in {1..10}; do
  curl -X POST http://localhost:5000/api/chat \
    -H "Content-Type: application/json" \
    -d '{"message": "How many assets?"}' &
done
wait
```

**Expected**:
- All requests complete successfully
- No dropped connections
- Responses are consistent

### Test 18: Memory Usage

Monitor while running:

```bash
# Linux
top -p $(pgrep -f "python app.py")

# macOS
top -pid $(pgrep -f "python app.py")

# Windows (Task Manager)
# Look for python.exe
```

**Expected**:
- Memory usage < 200MB
- Stable over time
- No memory leaks

---

## Integration Tests

### Test 19: Full Workflow

Complete end-to-end test:

1. Start PostgreSQL
2. Run `python setup_db.py`
3. Start backend: `python app.py`
4. Open `index.html` in browser
5. Ask multiple questions
6. Verify responses

**Expected**:
- Entire workflow works smoothly
- No errors at any stage
- Responses are accurate

### Test 20: Cross-Browser Testing

Test on different browsers:

```
- Chrome/Chromium
- Firefox
- Safari
- Edge
- Mobile browsers (Chrome, Safari)
```

**Expected**:
- Works on all modern browsers
- Consistent styling
- Responsive design works

---

## Advanced Tests

### Test 21: SQL Injection Prevention

```bash
# Try to inject SQL
curl -X POST http://localhost:5000/api/search \
  -H "Content-Type: application/json" \
  -d '{"term": "'; DROP TABLE assets; --"}'
```

**Expected**:
- No SQL injection
- Query executed safely
- Returns normal error if needed

### Test 22: CORS Testing

```javascript
// From different domain
fetch('http://localhost:5000/api/stats', {
  method: 'GET',
  headers: {
    'Content-Type': 'application/json'
  }
})
.then(r => r.json())
.then(d => console.log(d));
```

**Expected**:
- CORS headers present
- Cross-origin request works

### Test 23: Load Testing

```bash
# Using Apache Bench (if installed)
ab -n 100 -c 10 http://localhost:5000/api/health

# OR using siege
siege -u http://localhost:5000/api/health -r 10 -c 10
```

**Expected**:
- Handles load without crashing
- Response times stay acceptable
- No dropped requests

---

## Troubleshooting Tests

### Test 24: Verify File Integrity

```bash
# Check all files exist
ls -la /home/tusharautade/Projects/MSEDCL\ CHATBOT_2/

# Required files:
# ✓ app.py
# ✓ index.html
# ✓ requirements.txt
# ✓ .env.example
# ✓ setup_db.py
# ✓ README.md
# ✓ DB-5_1.sql
```

### Test 25: Port Availability

```bash
# Check if port 5000 is available
lsof -i :5000  # Linux/macOS
netstat -ano | findstr :5000  # Windows

# If occupied, kill process or use different port
kill -9 <PID>  # Linux/macOS
taskkill /PID <PID> /F  # Windows
```

---

## Test Report Template

Create a file `TEST_RESULTS.txt`:

```
MSEDCL Chatbot - Test Results
Date: [DATE]
Tester: [NAME]

✓ Test 1: Python Installation - PASS
✓ Test 2: PostgreSQL Installation - PASS
✓ Test 3: Project Files - PASS
✓ Test 4: Virtual Environment - PASS
✓ Test 5: Database Connection - PASS
✓ Test 6: Backend Server Start - PASS
✓ Test 7: Health Check - PASS
✓ Test 8: Chat Endpoint - PASS
✓ Test 9: Frontend Loading - PASS
✓ Test 10: Chat Functionality - PASS

Summary:
- Total Tests: 25
- Passed: 25
- Failed: 0
- Status: ✅ READY FOR PRODUCTION

Notes:
[Any observations or issues]
```

---

## Automated Testing Script

Create `run_tests.sh`:

```bash
#!/bin/bash

echo "Running MSEDCL Chatbot Tests..."

# Run Python tests
python -m pytest tests/ -v

# Run API tests
python -m pytest tests/test_api.py -v

# Run database tests
python -m pytest tests/test_db.py -v

echo "Tests Complete!"
```

---

## Performance Benchmarks

**Target Metrics**:

| Metric | Target | Current |
|--------|--------|---------|
| API Response Time | < 500ms | _______ |
| Database Query | < 100ms | _______ |
| Page Load | < 2s | _______ |
| Concurrent Users | 50+ | _______ |
| Uptime | 99.9% | _______ |
| Memory Usage | < 200MB | _______ |

---

## Sign-Off

Testing checklist for production deployment:

- [ ] All 25 tests passed
- [ ] No console errors
- [ ] Database backup verified
- [ ] Security review completed
- [ ] Documentation reviewed
- [ ] Performance acceptable
- [ ] Scalability plan ready
- [ ] Support procedures documented
- [ ] Monitoring setup complete
- [ ] Ready for production

---

## Support

If tests fail:
1. Check error messages carefully
2. Review troubleshooting guide
3. Check application logs
4. Verify configuration
5. Consult documentation

For issues, refer to:
- README.md - Detailed troubleshooting
- DATABASE_SCHEMA.md - Database questions
- QUICKSTART.md - Setup help

---

**Testing Complete!** ✅

Your MSEDCL Chatbot is ready for deployment.
