import os
import psycopg
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")

try:
    conn = psycopg.connect(DATABASE_URL)

    print("✅ Supabase Database Connected Successfully!")

    with conn.cursor() as cur:
        cur.execute("SELECT version(), current_database();")
        result = cur.fetchone()

        print("Database:", result[1])
        print("PostgreSQL:", result[0].split(",")[0])

    conn.close()
    print("✅ Connection Closed Successfully!")

except Exception as e:
    print("❌ Database Connection Failed!")
    print("Error:", e)
