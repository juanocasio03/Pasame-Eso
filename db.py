#Made by: Juan Ocasio
#Date: 11/24/2026
#Creates the database tables. Safe to run more than once (CREATE TABLE IF NOT EXISTS).

import os
import sqlite3

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("DATA_DIR", BASE_DIR)          # Docker sets DATA_DIR=/app/data
DATABASE = os.path.join(DATA_DIR, "pasameeso.db")
os.makedirs(DATA_DIR, exist_ok=True)

with open(os.path.join(BASE_DIR, "db_schema.sql"), encoding="utf-8") as f:
    schema = f.read()

conn = sqlite3.connect(DATABASE)   # creates the file if it doesn't exist
conn.executescript(schema)         # runs every statement in the file
conn.close()
print(f"Database ready: {DATABASE}")
