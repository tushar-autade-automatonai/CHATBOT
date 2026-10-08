#!/usr/bin/env python3
"""
Database Setup Script for MSEDCL Chatbot
Initializes database connection and imports the SQL dump
"""

import subprocess
import os
from dotenv import load_dotenv
import psycopg2
from psycopg2.extensions import ISOLATION_LEVEL_AUTOCOMMIT

load_dotenv()

# Database credentials
DB_HOST = os.getenv('DB_HOST', 'localhost')
DB_PORT = os.getenv('DB_PORT', '5432')
DB_NAME = os.getenv('DB_NAME', 'msedcl_poles')
DB_USER = os.getenv('DB_USER', 'postgres')
DB_PASSWORD = os.getenv('DB_PASSWORD', 'password')

SQL_FILE = 'DB-5_1.sql'

def check_database_exists():
    """Check if database already exists"""
    try:
        conn = psycopg2.connect(
            host=DB_HOST,
            port=DB_PORT,
            user=DB_USER,
            password=DB_PASSWORD,
            database=DB_NAME
        )
        conn.close()
        return True
    except psycopg2.OperationalError:
        return False

def create_database():
    """Create database if it doesn't exist"""
    try:
        # Connect to default postgres database
        conn = psycopg2.connect(
            host=DB_HOST,
            port=DB_PORT,
            user=DB_USER,
            password=DB_PASSWORD,
            database='postgres'
        )
        conn.set_isolation_level(ISOLATION_LEVEL_AUTOCOMMIT)
        cursor = conn.cursor()
        
        # Check if database exists
        cursor.execute(f"SELECT 1 FROM pg_database WHERE datname = '{DB_NAME}'")
        if cursor.fetchone():
            print(f"✓ Database '{DB_NAME}' already exists")
            cursor.close()
            conn.close()
            return True
        
        # Create database
        print(f"Creating database '{DB_NAME}'...")
        cursor.execute(f"CREATE DATABASE {DB_NAME}")
        print(f"✓ Database '{DB_NAME}' created successfully")
        
        cursor.close()
        conn.close()
        return True
    
    except Exception as e:
        print(f"✗ Error creating database: {e}")
        return False

def import_sql_dump():
    """Import SQL dump file"""
    try:
        if not os.path.exists(SQL_FILE):
            print(f"✗ SQL file '{SQL_FILE}' not found")
            return False
        
        print(f"Importing SQL dump from '{SQL_FILE}'...")
        
        # Use psql to import the dump
        subprocess.run([
            'psql',
            '-h', DB_HOST,
            '-p', DB_PORT,
            '-U', DB_USER,
            '-d', DB_NAME,
            '-f', SQL_FILE
        ], check=True)
        
        print("✓ SQL dump imported successfully")
        return True
    
    except FileNotFoundError:
        print("✗ psql command not found. Make sure PostgreSQL is installed.")
        return False
    except subprocess.CalledProcessError as e:
        print(f"✗ Error importing SQL dump: {e}")
        return False
    except Exception as e:
        print(f"✗ Unexpected error: {e}")
        return False

def test_connection():
    """Test database connection"""
    try:
        conn = psycopg2.connect(
            host=DB_HOST,
            port=DB_PORT,
            user=DB_USER,
            password=DB_PASSWORD,
            database=DB_NAME
        )
        cursor = conn.cursor()
        
        # Get table count
        cursor.execute("""
            SELECT COUNT(*) 
            FROM information_schema.tables 
            WHERE table_schema = 'public'
        """)
        table_count = cursor.fetchone()[0]
        
        print(f"\n✓ Database connection successful!")
        print(f"✓ Found {table_count} tables in the database")
        
        # Get some basic stats
        cursor.execute("SELECT COUNT(*) FROM assets")
        asset_count = cursor.fetchone()[0]
        print(f"✓ Total assets: {asset_count:,}")
        
        cursor.execute("SELECT COUNT(*) FROM sites")
        site_count = cursor.fetchone()[0]
        print(f"✓ Total sites: {site_count:,}")
        
        cursor.close()
        conn.close()
        return True
    
    except Exception as e:
        print(f"\n✗ Database connection test failed: {e}")
        return False

def main():
    """Main setup function"""
    print("=" * 60)
    print("MSEDCL Chatbot - Database Setup")
    print("=" * 60)
    
    print(f"\nDatabase Configuration:")
    print(f"  Host: {DB_HOST}")
    print(f"  Port: {DB_PORT}")
    print(f"  Database: {DB_NAME}")
    print(f"  User: {DB_USER}")
    
    # Step 1: Create database
    print("\n[Step 1] Creating database...")
    if not create_database():
        print("Setup failed!")
        return False
    
    # Step 2: Import SQL dump
    print("\n[Step 2] Importing SQL dump...")
    if not import_sql_dump():
        print("Note: You may need to import manually using:")
        print(f"  psql -h {DB_HOST} -U {DB_USER} -d {DB_NAME} -f {SQL_FILE}")
    
    # Step 3: Test connection
    print("\n[Step 3] Testing database connection...")
    test_connection()
    
    print("\n" + "=" * 60)
    print("Setup Complete! You can now start the chatbot:")
    print("  python app.py")
    print("=" * 60)

if __name__ == '__main__':
    main()
