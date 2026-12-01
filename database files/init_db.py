import sqlite3

DB_FILE = "hydroponics.db"

def init_db():
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()

    # Enable Write-Ahead Logging for concurrent reads (Flask) + writes (logger.py)
    cursor.execute("PRAGMA journal_mode=WAL;")

    # Table 1: Periodic telemetry readings
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS sensor_readings (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        timestamp TEXT NOT NULL,
        air_temp_c REAL,
        humidity_pct REAL,
        water_temp_c REAL,
        light_pct REAL,
        power_voltage REAL,
        power_ok INTEGER
    );
    """)

    # Table 2: Asynchronous threshold and power-loss events
    cursor.execute("""
    CREATE TABLE IF NOT EXISTS event_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        timestamp TEXT NOT NULL,
        event_type TEXT NOT NULL,
        severity TEXT NOT NULL,
        message TEXT NOT NULL
    );
    """)

    conn.commit()
    conn.close()
    print(f"Database '{DB_FILE}' initialized successfully.")

if __name__ == "__main__":
    init_db()
