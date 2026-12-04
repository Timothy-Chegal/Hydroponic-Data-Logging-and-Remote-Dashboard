import sqlite3
from flask import Flask, render_template, jsonify

app = Flask(__name__)
DB_FILE = "hydroponics.db"

def query_db(query, args=(), one=False):
    conn = sqlite3.connect(DB_FILE, timeout=10.0)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    cur.execute(query, args)
    rv = cur.fetchall()
    conn.close()
    return (rv[0] if rv else None) if one else rv

# index.html is the html code for the local flask dashboard
@app.route("/")
def index():
    return render_template("index.html")

# data being displayed
@app.route("/api/data")
def api_data():
    rows = query_db("""
        SELECT timestamp, air_temp_c, humidity_pct, water_temp_c, light_pct, power_voltage, power_ok
        FROM sensor_readings
        ORDER BY id DESC LIMIT 40
    """)
    history = [dict(r) for r in reversed(rows)]
    latest = history[-1] if history else None

    event_rows = query_db("""
        SELECT timestamp, event_type, severity, message
        FROM event_log
        ORDER BY id DESC LIMIT 10
    """)
    events = [dict(e) for e in event_rows]

    setting = query_db("SELECT value FROM settings WHERE key = 'logging_enabled'", one=True)
    logging_enabled = bool(setting["value"]) if setting else True

    count_row = query_db("SELECT COUNT(*) AS cnt FROM sensor_readings", one=True)
    total_rows = count_row["cnt"] if count_row else 0

    return jsonify({
        "latest": latest,
        "history": history,
        "events": events,
        "logging_enabled": logging_enabled,
        "total_rows": total_rows
    })

# toggle data logging
@app.route("/api/toggle_logging", methods=["POST"])
def toggle_logging():
    conn = sqlite3.connect(DB_FILE, timeout=10.0)
    cur = conn.cursor()
    cur.execute("UPDATE settings SET value = 1 - value WHERE key = 'logging_enabled'")
    conn.commit()
    cur.execute("SELECT value FROM settings WHERE key = 'logging_enabled'")
    new_val = bool(cur.fetchone()[0])
    conn.close()
    return jsonify({"logging_enabled": new_val})

# clear dashboard and database
@app.route("/api/clear_db", methods=["POST"])
def clear_db():
    conn = sqlite3.connect(DB_FILE, timeout=10.0)
    cur = conn.cursor()
    cur.execute("DELETE FROM sensor_readings")
    cur.execute("DELETE FROM event_log")
    conn.commit()
    conn.close()
    return jsonify({"status": "cleared"})

# go to http://localhost:5000 to access local flask dashboard
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
