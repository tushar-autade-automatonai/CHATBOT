"""
MSEDCL Chatbot Backend - Flask API
Main application file for handling database queries and AI-powered responses
"""

from flask import Flask, request, jsonify
from flask_cors import CORS
import logging
from datetime import datetime
from sqlalchemy import create_engine, text, inspect
from sqlalchemy.orm import sessionmaker
from dotenv import load_dotenv
import os
import json
from nl2sql import NL2SQL, SUGGESTIONS

# Load environment variables
load_dotenv()

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Flask App Setup
app = Flask(__name__)
CORS(app)

# Database Configuration
DB_HOST = os.getenv('DB_HOST', 'localhost')
DB_PORT = os.getenv('DB_PORT', '5432')
DB_NAME = os.getenv('DB_NAME', 'msedcl_poles')
DB_USER = os.getenv('DB_USER', 'postgres')
DB_PASSWORD = os.getenv('DB_PASSWORD', 'password')

DATABASE_URL = f"postgresql://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}"

try:
    engine = create_engine(DATABASE_URL)
    SessionLocal = sessionmaker(bind=engine)
    logger.info("Database connection successful!")
except Exception as e:
    logger.error(f"Database connection failed: {e}")
    engine = None

nl_engine = NL2SQL(engine) if engine else None

# ==================== API ENDPOINTS ====================

@app.route('/api/health', methods=['GET'])
def health_check():
    """Health check endpoint"""
    return jsonify({
        'status': 'healthy',
        'timestamp': datetime.now().isoformat(),
        'database': 'connected' if engine else 'disconnected'
    })


@app.route('/api/chat', methods=['POST'])
def chat():
    """Main chatbot endpoint"""
    try:
        data = request.json
        user_message = data.get('message', '').strip()
        
        if not user_message:
            return jsonify({'error': 'Empty message'}), 400
        
        # Process user query
        sql = None
        response = None
        if nl_engine and user_message.lower().strip(' ?!.') not in ('help', 'hi', 'hello'):
            try:
                result = nl_engine.answer(user_message)
            except Exception as e:
                logger.error(f"NL2SQL error: {e}")
                result = None
            if result:
                response, sql = result['text'], result['sql']
            elif any(w in user_message.lower() for w in ('status', 'health')):
                response = process_query(user_message)
            else:
                response = SUGGESTIONS
        if response is None:
            response = process_query(user_message)
        
        return jsonify({
            'success': True,
            'message': user_message,
            'response': response,
            'sql': sql,
            'timestamp': datetime.now().isoformat()
        })
    
    except Exception as e:
        logger.error(f"Chat error: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/assets', methods=['GET'])
def get_assets():
    """Get assets from database"""
    try:
        if not engine:
            return jsonify({'error': 'Database not connected'}), 500
        
        with engine.connect() as connection:
            query = text("SELECT id, nin, asset_type, asset_type_code, latitude, longitude FROM assets LIMIT 50")
            result = connection.execute(query)
            columns = list(result.keys())
            rows = [dict(zip(columns, row)) for row in result.fetchall()]
            
            return jsonify({
                'total': len(rows),
                'assets': rows
            })
    
    except Exception as e:
        logger.error(f"Assets error: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/stats', methods=['GET'])
def get_stats():
    """Get database statistics"""
    try:
        if not engine:
            return jsonify({'error': 'Database not connected'}), 500
        
        with engine.connect() as connection:
            stats = {}
            
            tables_to_count = ['assets', 'sites', 'pole_asset', 'asset_connections', 'distribution_transformer_master', 'sub_stations']
            
            for table in tables_to_count:
                try:
                    query = text(f"SELECT COUNT(*) as count FROM {table}")
                    result = connection.execute(query)
                    count = result.fetchone()[0]
                    stats[table] = count
                except Exception:
                    connection.rollback()
                    stats[table] = 0
            
            return jsonify({
                'success': True,
                'stats': stats,
                'timestamp': datetime.now().isoformat()
            })
    
    except Exception as e:
        logger.error(f"Stats error: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/search', methods=['POST'])
def search():
    """Search across database"""
    try:
        data = request.json
        search_term = data.get('term', '').strip()
        
        if not search_term or len(search_term) < 2:
            return jsonify({'error': 'Search term too short'}), 400
        
        if not engine:
            return jsonify({'error': 'Database not connected'}), 500
        
        with engine.connect() as connection:
            # Search in assets
            query = text("""
                SELECT id, nin, asset_type, asset_type_code 
                FROM assets 
                WHERE nin ILIKE :term OR asset_type_code ILIKE :term
                LIMIT 20
            """)
            results = connection.execute(query, {'term': f'%{search_term}%'})
            columns = list(results.keys())
            rows = [dict(zip(columns, row)) for row in results.fetchall()]
            
            return jsonify({
                'success': True,
                'results': rows,
                'count': len(rows)
            })
    
    except Exception as e:
        logger.error(f"Search error: {e}")
        return jsonify({'error': str(e)}), 500


# ==================== QUERY PROCESSING ====================

def process_query(user_message):
    """
    Process user query and generate response
    Uses keyword matching to formulate appropriate SQL queries
    """
    
    message_lower = user_message.lower()
    
    # Intent recognition
    if any(word in message_lower for word in ['total', 'count', 'how many']):
        return handle_count_query(user_message)
    
    elif any(word in message_lower for word in ['asset', 'pole', 'transformer', 'substation']):
        return handle_asset_query(user_message)
    
    elif any(word in message_lower for word in ['location', 'coordinate', 'latitude', 'longitude']):
        return handle_location_query(user_message)
    
    elif any(word in message_lower for word in ['connection', 'connected']):
        return handle_connection_query(user_message)
    
    elif any(word in message_lower for word in ['status', 'condition', 'health']):
        return handle_status_query(user_message)
    
    elif any(word in message_lower for word in ['help', 'info', 'about', 'what']):
        return handle_help_query(user_message)
    
    else:
        return get_general_response(user_message)


def handle_count_query(message):
    """Handle count queries"""
    try:
        if not engine:
            return "Database connection unavailable"
        
        with engine.connect() as connection:
            # Count assets
            query = text("SELECT COUNT(*) as count FROM assets")
            result = connection.execute(query)
            asset_count = result.fetchone()[0]
            
            # Count sites
            query = text("SELECT COUNT(*) as count FROM sites")
            result = connection.execute(query)
            site_count = result.fetchone()[0]
            
            return f"""
📊 **MSEDCL Database Statistics:**

• **Total Assets:** {asset_count:,}
• **Total Sites:** {site_count:,}

The system contains comprehensive data about electrical infrastructure including poles, transformers, substations, and connections across the MSEDCL network.
            """
    except Exception as e:
        logger.error(f"Count query error: {e}")
        return f"Error retrieving statistics: {str(e)}"


def handle_asset_query(message):
    """Handle asset-related queries"""
    try:
        if not engine:
            return "Database connection unavailable"
        
        with engine.connect() as connection:
            # Get asset types distribution
            query = text("""
                SELECT asset_type_code, COUNT(*) as count 
                FROM assets 
                WHERE asset_type_code IS NOT NULL
                GROUP BY asset_type_code 
                LIMIT 10
            """)
            result = connection.execute(query)
            
            response = "📦 **Asset Types Distribution:**\n\n"
            for row in result:
                asset_type = row[0]
                count = row[1]
                response += f"• **{asset_type}:** {count:,} units\n"
            
            return response if response != "📦 **Asset Types Distribution:**\n\n" else "No asset data available"
    
    except Exception as e:
        logger.error(f"Asset query error: {e}")
        return f"Error retrieving asset data: {str(e)}"


def handle_location_query(message):
    """Handle location-based queries"""
    return """
📍 **Location Query Options:**

You can ask about:
- Asset locations by coordinate
- Geographic distribution of infrastructure
- Nearest assets to a location
- Assets in a specific area

Please provide specific location details or coordinates for more targeted results.
    """


def handle_connection_query(message):
    """Handle connection-related queries"""
    try:
        if not engine:
            return "Database connection unavailable"
        
        with engine.connect() as connection:
            query = text("""
                SELECT COUNT(*) as total_connections 
                FROM asset_connections 
                WHERE connection_status = 'ACTIVE'
            """)
            result = connection.execute(query)
            active_connections = result.fetchone()[0]
            
            return f"""
🔗 **Connection Information:**

• **Active Connections:** {active_connections:,}
• **Status:** System operational

Connections represent the relationships between different assets in the electrical network.
            """
    
    except Exception as e:
        logger.error(f"Connection query error: {e}")
        return "Unable to retrieve connection data"


def handle_status_query(message):
    """Handle status queries"""
    return """
✅ **System Status:**

The MSEDCL Chatbot is operational and connected to the distribution network database.

Available information:
- Asset inventory and status
- Network topology and connections
- Infrastructure statistics
- Location data

Ask me specific questions about assets, connections, or network details!
    """


def handle_help_query(message):
    """Handle help queries"""
    return """
🤖 **MSEDCL Chatbot - Help Guide**

I can help you with:

1. **Statistics**: "How many assets do we have?"
2. **Assets**: "Show me asset types"
3. **Connections**: "What are the active connections?"
4. **Locations**: "Assets near coordinates..."
5. **Status**: "System status"

Ask me questions about the electrical distribution network, and I'll query the database for you!

Example queries:
- "Total count of poles"
- "Asset distribution"
- "Connection status"
- "Search for transformer data"
    """


def get_general_response(message):
    """Generate general response"""
    return f"""
👋 I received your message: "*{message}*"

To better assist you, please ask about:
- **Asset Information**: Poles, transformers, substations
- **Network Status**: Connections, infrastructure
- **Statistics**: Totals, distribution data
- **Locations**: Geographic information

Type "help" for more options!
    """


# ==================== ERROR HANDLERS ====================

@app.errorhandler(404)
def not_found(error):
    return jsonify({'error': 'Endpoint not found'}), 404


@app.errorhandler(500)
def server_error(error):
    return jsonify({'error': 'Internal server error'}), 500


# ==================== MAIN ====================

if __name__ == '__main__':
    print("🚀 Starting MSEDCL Chatbot Backend...")
    print(f"Database URL: {DATABASE_URL}")
    print("API running on http://localhost:5000")
    app.run(debug=True, host='0.0.0.0', port=5000)
