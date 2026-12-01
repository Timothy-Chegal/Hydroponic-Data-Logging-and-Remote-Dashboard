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

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/api/data")
def api_data():
    # Fetch last 40 readings for historical charts
    rows = query_db("""
        SELECT timestamp, air_temp_c, humidity_pct, water_temp_c, light_pct, power_voltage, power_ok
        FROM sensor_readings
        ORDER BY id DESC LIMIT 40
    """)
    history = [dict(r) for r in reversed(rows)]
    latest = history[-1] if history else None

    # Fetch last 10 events/alerts
    event_rows = query_db("""
        SELECT timestamp, event_type, severity, message
        FROM event_log
        ORDER BY id DESC LIMIT 10
    """)
    events = [dict(e) for e in event_rows]

    return jsonify({
        "latest": latest,
        "history": history,
        "events": events
    })

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
