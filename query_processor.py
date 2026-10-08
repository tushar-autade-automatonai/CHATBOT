"""
Advanced Query Processor
Handles sophisticated natural language to SQL query conversion
"""

import re
from typing import Dict, List, Tuple
from sqlalchemy import text, create_engine
import logging

logger = logging.getLogger(__name__)

class QueryProcessor:
    """Process natural language queries and convert to SQL"""
    
    def __init__(self, engine):
        self.engine = engine
        self.keywords = {
            'count': ['count', 'total', 'how many', 'number of'],
            'asset': ['asset', 'pole', 'transformer', 'substation', 'infrastructure'],
            'connection': ['connection', 'connected', 'link', 'relationship'],
            'status': ['status', 'active', 'inactive', 'condition', 'health'],
            'location': ['location', 'coordinate', 'latitude', 'longitude', 'position'],
            'distribution': ['distribution', 'breakdown', 'percentage', 'split'],
            'search': ['find', 'search', 'look for', 'list', 'show']
        }
    
    def process_query(self, user_query: str) -> Dict:
        """
        Process a user query and return results
        
        Args:
            user_query: Natural language query from user
            
        Returns:
            Dictionary with response data
        """
        query_lower = user_query.lower()
        
        # Detect intent
        intent = self._detect_intent(query_lower)
        
        # Extract entities
        entities = self._extract_entities(query_lower)
        
        # Generate SQL query
        sql_query, description = self._generate_sql(intent, entities)
        
        # Execute query
        results = self._execute_query(sql_query) if sql_query else None
        
        return {
            'intent': intent,
            'entities': entities,
            'sql_query': sql_query,
            'description': description,
            'results': results
        }
    
    def _detect_intent(self, query_lower: str) -> str:
        """Detect user's intent from query"""
        
        for intent, keywords in self.keywords.items():
            if any(kw in query_lower for kw in keywords):
                return intent
        
        return 'general'
    
    def _extract_entities(self, query_lower: str) -> Dict[str, List[str]]:
        """Extract named entities from query"""
        
        entities = {
            'asset_types': [],
            'statuses': [],
            'metrics': []
        }
        
        # Asset type extraction
        asset_types = ['pole', 'transformer', 'substation', 'converter', 'capacitor']
        for asset_type in asset_types:
            if asset_type in query_lower:
                entities['asset_types'].append(asset_type)
        
        # Status extraction
        statuses = ['active', 'inactive', 'operational', 'failed', 'under maintenance']
        for status in statuses:
            if status in query_lower:
                entities['statuses'].append(status)
        
        # Metric extraction
        if 'average' in query_lower:
            entities['metrics'].append('average')
        if 'maximum' in query_lower or 'max' in query_lower:
            entities['metrics'].append('max')
        if 'minimum' in query_lower or 'min' in query_lower:
            entities['metrics'].append('min')
        
        return entities
    
    def _generate_sql(self, intent: str, entities: Dict) -> Tuple[str, str]:
        """Generate SQL query based on intent and entities"""
        
        if intent == 'count':
            return self._generate_count_query(entities)
        elif intent == 'asset':
            return self._generate_asset_query(entities)
        elif intent == 'connection':
            return self._generate_connection_query(entities)
        elif intent == 'status':
            return self._generate_status_query(entities)
        elif intent == 'location':
            return self._generate_location_query(entities)
        elif intent == 'distribution':
            return self._generate_distribution_query(entities)
        elif intent == 'search':
            return self._generate_search_query(entities)
        else:
            return None, "General inquiry"
    
    def _generate_count_query(self, entities: Dict) -> Tuple[str, str]:
        """Generate count query"""
        
        if not entities['asset_types']:
            sql = "SELECT COUNT(*) as total FROM assets"
            desc = "Total asset count"
        else:
            asset_type = entities['asset_types'][0].upper()
            sql = f"""
            SELECT COUNT(*) as total 
            FROM assets 
            WHERE asset_type ILIKE '%{asset_type}%'
            """
            desc = f"Total {asset_type} count"
        
        return sql, desc
    
    def _generate_asset_query(self, entities: Dict) -> Tuple[str, str]:
        """Generate asset query"""
        
        if not entities['asset_types']:
            sql = """
            SELECT asset_type_code, COUNT(*) as count
            FROM assets
            GROUP BY asset_type_code
            ORDER BY count DESC
            LIMIT 10
            """
            desc = "Asset type distribution"
        else:
            asset_type = entities['asset_types'][0].upper()
            sql = f"""
            SELECT id, nin, asset_type_code, latitude, longitude
            FROM assets
            WHERE asset_type ILIKE '%{asset_type}%'
            LIMIT 20
            """
            desc = f"Assets of type {asset_type}"
        
        return sql, desc
    
    def _generate_connection_query(self, entities: Dict) -> Tuple[str, str]:
        """Generate connection query"""
        
        if entities['statuses']:
            status = entities['statuses'][0].upper()
            sql = f"""
            SELECT connection_type, connection_status, COUNT(*) as count
            FROM asset_connections
            WHERE connection_status = '{status}'
            GROUP BY connection_type, connection_status
            LIMIT 15
            """
            desc = f"Connections with status {status}"
        else:
            sql = """
            SELECT connection_status, COUNT(*) as count
            FROM asset_connections
            GROUP BY connection_status
            """
            desc = "Connection status summary"
        
        return sql, desc
    
    def _generate_status_query(self, entities: Dict) -> Tuple[str, str]:
        """Generate status query"""
        
        sql = """
        SELECT 
            SUM(CASE WHEN connection_status = 'ACTIVE' THEN 1 ELSE 0 END) as active,
            SUM(CASE WHEN connection_status = 'INACTIVE' THEN 1 ELSE 0 END) as inactive,
            COUNT(*) as total
        FROM asset_connections
        """
        desc = "Network status summary"
        
        return sql, desc
    
    def _generate_location_query(self, entities: Dict) -> Tuple[str, str]:
        """Generate location query"""
        
        sql = """
        SELECT id, nin, latitude, longitude
        FROM assets
        WHERE latitude IS NOT NULL AND longitude IS NOT NULL
        LIMIT 30
        """
        desc = "Assets with geographic coordinates"
        
        return sql, desc
    
    def _generate_distribution_query(self, entities: Dict) -> Tuple[str, str]:
        """Generate distribution query"""
        
        sql = """
        SELECT 
            asset_type_code,
            COUNT(*) as count,
            ROUND(100.0 * COUNT(*) / (SELECT COUNT(*) FROM assets), 2) as percentage
        FROM assets
        WHERE asset_type_code IS NOT NULL
        GROUP BY asset_type_code
        ORDER BY count DESC
        """
        desc = "Asset distribution percentage"
        
        return sql, desc
    
    def _generate_search_query(self, entities: Dict) -> Tuple[str, str]:
        """Generate search query"""
        
        sql = """
        SELECT id, nin, asset_type_code, latitude, longitude
        FROM assets
        LIMIT 25
        """
        desc = "Asset search results"
        
        return sql, desc
    
    def _execute_query(self, sql_query: str) -> List[Dict]:
        """Execute SQL query and return results"""
        
        if not sql_query:
            return []
        
        try:
            with self.engine.connect() as connection:
                result = connection.execute(text(sql_query))
                columns = [col[0] for col in result.description] if result.description else []
                rows = [dict(zip(columns, row)) for row in result.fetchall()]
                return rows
        
        except Exception as e:
            logger.error(f"Query execution error: {e}")
            return []
    
    @staticmethod
    def format_results(results: List[Dict], description: str) -> str:
        """Format query results for display"""
        
        if not results:
            return f"No results found for: {description}"
        
        output = f"**{description}**\n\n"
        
        if len(results) == 1 and 'count' in results[0]:
            # Single count result
            for key, value in results[0].items():
                output += f"• **{key.replace('_', ' ').title()}**: {value:,}\n"
        else:
            # Multiple results - create table-like output
            for i, row in enumerate(results[:10], 1):
                output += f"\n{i}. "
                for key, value in row.items():
                    output += f"{key.replace('_', ' ')}: {value} | "
                output = output.rstrip(" |")
            
            if len(results) > 10:
                output += f"\n\n... and {len(results) - 10} more results"
        
        return output


# Example usage
if __name__ == '__main__':
    from dotenv import load_dotenv
    import os
    
    load_dotenv()
    
    DB_HOST = os.getenv('DB_HOST', 'localhost')
    DB_PORT = os.getenv('DB_PORT', '5432')
    DB_NAME = os.getenv('DB_NAME', 'msedcl_poles')
    DB_USER = os.getenv('DB_USER', 'postgres')
    DB_PASSWORD = os.getenv('DB_PASSWORD', 'password')
    
    DATABASE_URL = f"postgresql://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}"
    
    engine = create_engine(DATABASE_URL)
    processor = QueryProcessor(engine)
    
    # Test queries
    test_queries = [
        "How many poles do we have?",
        "Show me transformers",
        "What's the asset distribution?",
        "Connection status summary"
    ]
    
    for query in test_queries:
        print(f"\n📝 Query: {query}")
        result = processor.process_query(query)
        print(f"Intent: {result['intent']}")
        print(f"Description: {result['description']}")
        print(f"Results: {len(result['results'])} rows")
