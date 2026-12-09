#Made by: Juan Ocasio
#Date: 11/24/2026

import sqlite3

with open("db_schema.sql", encoding="utf-8") as f:
    schema = f.read()

conn = sqlite3.connect("pasameeso.db")   # creates the file if it doesn't exist
conn.executescript(schema)               # runs every statement in the file
conn.close()
print("Created pasameeso.db")