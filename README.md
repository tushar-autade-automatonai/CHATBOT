> **Current app:** the MSEDCL GIS Network Assistant (`./startup.sh`, http://127.0.0.1:8000). See [NETWORK_ASSISTANT.md](NETWORK_ASSISTANT.md). The rest of this README describes the older Flask app.

# 🤖 MSEDCL Chatbot - Electrical Distribution Network Assistant

A modern, intelligent chatbot system for querying and analyzing MSEDCL (Maharashtra State Electricity Distribution Company Limited) electrical infrastructure data.

## Features ✨

- **Natural Language Processing**: Ask questions in plain English
- **Real-time Database Queries**: Direct access to MSEDCL infrastructure database
- **Asset Management**: Query poles, transformers, substations, and connections
- **Statistics & Analytics**: Get network statistics and asset distribution
- **Location-based Queries**: Find assets by geographic coordinates
- **Modern UI**: Beautiful, responsive web interface
- **Real-time Chat**: Instant responses with typing indicators

## Project Structure 📁

```
MSEDCL CHATBOT_2/
├── app.py                 # Flask backend API
├── index.html            # Web interface
├── requirements.txt      # Python dependencies
├── .env.example         # Environment template
├── setup_db.py          # Database setup script
├── DB-5_1.sql           # Database dump (provided)
└── README.md            # This file
```

## Prerequisites 📋

- **Python 3.8+**
- **PostgreSQL 12+** (with PostGIS extension)
- **pip** (Python package manager)
- **psql** command-line tool

## Installation 🚀

### Step 1: Setup Environment

1. Clone or navigate to the project folder:
```bash
cd /home/tusharautade/Projects/MSEDCL\ CHATBOT_2
```

2. Create a Python virtual environment:
```bash
python3 -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
```

3. Create `.env` file from template:
```bash
cp .env.example .env
```

4. Edit `.env` with your PostgreSQL credentials:
```env
DB_HOST=localhost
DB_PORT=5432
DB_NAME=msedcl_poles
DB_USER=postgres
DB_PASSWORD=your_password_here
```

### Step 2: Install Dependencies

```bash
pip install -r requirements.txt
```

### Step 3: Setup Database

1. Copy your database dump to the project folder:
```bash
# Make sure DB-5_1.sql is in the project root
ls DB-5_1.sql
```

2. Run the setup script:
```bash
python setup_db.py
```

This will:
- Create the database
- Import the SQL dump
- Test the connection
- Display database statistics

### Step 4: Start the Backend

```bash
python app.py
```

You should see:
```
🚀 Starting MSEDCL Chatbot Backend...
Database URL: postgresql://postgres:***@localhost:5432/msedcl_poles
API running on http://localhost:5000
WARNING in app.run()
```

### Step 5: Open the Chatbot

Open your web browser and navigate to:
```
file:///home/tusharautade/Projects/MSEDCL%20CHATBOT_2/index.html
```

Or start a simple HTTP server:
```bash
# In another terminal
python -m http.server 8000
```

Then visit: `http://localhost:8000`

## Usage 💬

### Available Commands

1. **Get Statistics**
   - "How many assets do we have?"
   - "Total count of poles"
   - "Database statistics"

2. **Asset Information**
   - "Show asset types"
   - "Transformer distribution"
   - "List all poles"

3. **Connections**
   - "What are the active connections?"
   - "Connection status"
   - "Network topology"

4. **Location Queries**
   - "Assets near coordinates..."
   - "Geographic distribution"

5. **Help**
   - "Help"
   - "What can you do?"

### Example Conversation

```
User: How many assets do we have?
Bot: 📊 **MSEDCL Database Statistics:**
     • **Total Assets:** 5,234
     • **Total Sites:** 1,245
     ...

User: Show asset types
Bot: 📦 **Asset Types Distribution:**
     • **POLE:** 2,456 units
     • **TRANSFORMER:** 1,234 units
     • **SUBSTATION:** 98 units
     ...

User: What are the active connections?
Bot: 🔗 **Connection Information:**
     • **Active Connections:** 3,456
     ...
```

## API Documentation 📡

### Base URL
```
http://localhost:5000
```

### Endpoints

#### Health Check
```
GET /api/health
```
Response:
```json
{
  "status": "healthy",
  "timestamp": "2024-01-15T10:30:00.000Z",
  "database": "connected"
}
```

#### Chat
```
POST /api/chat
Content-Type: application/json

{
  "message": "How many assets do we have?"
}
```

Response:
```json
{
  "success": true,
  "message": "How many assets do we have?",
  "response": "📊 **MSEDCL Database Statistics:**\n...",
  "timestamp": "2024-01-15T10:30:00.000Z"
}
```

#### Get Assets
```
GET /api/assets
```

#### Get Statistics
```
GET /api/stats
```

#### Search
```
POST /api/search
Content-Type: application/json

{
  "term": "POLE"
}
```

## Database Schema 🗄️

Main tables in the MSEDCL database:

- **assets**: All physical assets (poles, transformers, etc.)
- **sites**: Physical locations
- **poles**: Pole-specific information
- **asset_connections**: Relationships between assets
- **distribution_transformer_master**: Transformer master data
- **sub_stations**: Substation information
- **asset_type**: Asset type definitions
- **asset_type_geometry**: Geometric data for assets

Key fields:
- `id`: Unique identifier
- `nin`: National Infrastructure Number
- `asset_type`: Type of asset
- `latitude/longitude`: Geographic coordinates
- `geom`: PostGIS geometry data

## Troubleshooting 🔧

### Connection Error: "Database not connected"

1. Check PostgreSQL is running:
```bash
# Linux/Mac
psql -h localhost -U postgres -c "SELECT 1"

# Windows
psql -U postgres -c "SELECT 1"
```

2. Verify `.env` file has correct credentials:
```bash
cat .env
```

3. Check database exists:
```bash
psql -U postgres -l | grep msedcl_poles
```

### "Module not found" errors

Ensure virtual environment is activated and dependencies installed:
```bash
source venv/bin/activate
pip install -r requirements.txt
```

### Port 5000 already in use

Change the port in `app.py`:
```python
if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5001)  # Use 5001 instead
```

And update the frontend API URL in `index.html`:
```javascript
const API_URL = 'http://localhost:5001';
```

### Frontend won't connect to backend

1. Ensure backend is running:
```bash
python app.py
```

2. Check CORS is enabled (it should be in app.py)

3. Verify URL in browser console (F12)

## Deployment 🌐

### Using Gunicorn

```bash
pip install gunicorn
gunicorn -w 4 -b 0.0.0.0:5000 app:app
```

### Using Docker (Optional)

Create `Dockerfile`:
```dockerfile
FROM python:3.11
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY . .
CMD ["python", "app.py"]
```

Build and run:
```bash
docker build -t msedcl-chatbot .
docker run -p 5000:5000 --env-file .env msedcl-chatbot
```

## Performance Tips ⚡

1. **Database Indexing**: Add indexes to frequently queried columns:
```sql
CREATE INDEX idx_assets_nin ON assets(nin);
CREATE INDEX idx_assets_type ON assets(asset_type);
CREATE INDEX idx_connections_status ON asset_connections(connection_status);
```

2. **Query Caching**: Implement Redis for caching common queries

3. **Connection Pooling**: Already configured in SQLAlchemy

## Future Enhancements 🚀

- [ ] Advanced NLP using OpenAI API
- [ ] Map visualization integration
- [ ] User authentication
- [ ] Query history
- [ ] Export functionality (CSV, PDF)
- [ ] Mobile app
- [ ] Real-time notifications
- [ ] Data visualization dashboards
- [ ] Advanced filtering
- [ ] Batch operations

## Security Notes 🔒

1. Never commit `.env` file with real credentials
2. Use environment variables for sensitive data
3. Implement authentication for production
4. Use HTTPS in production
5. Add rate limiting
6. Validate all user inputs
7. Use SQL parameterized queries (already implemented)

## Support & Contributing 👥

For issues or questions:
1. Check the troubleshooting section
2. Review database connectivity
3. Check application logs
4. Verify SQL dump was imported correctly

## License 📄

This project is for MSEDCL internal use.

## Contact

For support or questions about the MSEDCL Chatbot, please contact your system administrator.

---

**Version**: 1.0.0  
**Last Updated**: January 2024  
**Status**: Production Ready ✅
# msedcl_chatbot
