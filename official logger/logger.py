import time
import math
import sqlite3
from datetime import datetime
import requests
import board
import busio
import adafruit_dht
import adafruit_ads7830.ads7830 as ADC
from adafruit_ads7830.analog_in import AnalogIn

# ==========================================
# CONFIGURATION & PIN MAPPING
# ==========================================
DB_FILE = "hydroponics.db"
POLL_INTERVAL_SEC = 5.0

# Adafruit IO Credentials & Sync Interval
AIO_USERNAME = "Timmy_Chegal"
AIO_KEY = "aio_ocAr68YqklDzW50U6VTDMyGMkTpz"
CLOUD_INTERVAL_SEC = 15.0  # Pushes every 15s (stays under 30 writes/min free limit)

# ADS7830 Channel Assignments
CH_THERMISTOR = 0  # A0: NTC Thermistor divider
CH_LIGHT = 1       # A1: Photoresistor (LDR) divider
CH_POWER = 2       # A2: Simulated mains power sense divider

# Electrical & Thermistor Constants
VCC = 3.3
R_FIXED = 10000.0  # 10k ohm divider resistor
R0 = 10000.0       # 10k ohm thermistor resistance at 25°C
T0 = 298.15        # 25°C in Kelvin
BETA = 3950.0      # NTC Beta constant

# Alert Thresholds (with hysteresis for power rail)
POWER_FAIL_V = 0.9
POWER_RESTORE_V = 1.2
WATER_TEMP_MAX_C = 26.0
WATER_TEMP_MIN_C = 16.0
AIR_TEMP_MAX_C = 30.0
HUMIDITY_MIN_PCT = 40.0

# ==========================================
# HARDWARE INITIALIZATION
# ==========================================
i2c = busio.I2C(board.SCL, board.SDA)
adc = ADC.ADS7830(i2c)

chan_therm = AnalogIn(adc, CH_THERMISTOR)
chan_light = AnalogIn(adc, CH_LIGHT)
chan_power = AnalogIn(adc, CH_POWER)

dht = adafruit_dht.DHT11(board.D4)

# ==========================================
# SENSOR HELPER FUNCTIONS
# ==========================================
def read_voltage(channel):
    return (channel.value / 65535.0) * VCC

def read_light_pct():
    v = read_voltage(chan_light)
    # Assumes 3.3V -> LDR -> A1 -> 10k -> GND (brighter light = higher voltage)
    pct = (v / VCC) * 100.0
    return round(max(0.0, min(100.0, pct)), 1)

def read_water_temp_c():
    v = read_voltage(chan_therm)
    if v <= 0.05 or v >= (VCC - 0.05):
        return None  # Open or shorted sensor protection
    # Assumes 3.3V -> Thermistor -> A0 -> 10k -> GND
    # (If warming the thermistor makes temp go DOWN, swap to: r_therm = R_FIXED * v / (VCC - v))
    r_therm = R_FIXED * (VCC - v) / v
    temp_k = 1.0 / ((1.0 / T0) + (1.0 / BETA) * math.log(r_therm / R0))
    return round(temp_k - 273.15, 2)

def read_dht11():
    # Retry up to 3 times if DHT-11 throws a checksum error
    for _ in range(3):
        try:
            temp = dht.temperature
            hum = dht.humidity
            if temp is not None and hum is not None:
                return round(float(temp), 1), round(float(hum), 1)
        except RuntimeError:
            time.sleep(0.5)
    return None, None

# ==========================================
# CLOUD SYNC (ADAFRUIT IO)
# ==========================================
def publish_feed(feed_key, value):
    if value is None:
        return
    url = f"https://io.adafruit.com/api/v2/{AIO_USERNAME}/feeds/{feed_key}/data"
    headers = {"X-AIO-Key": AIO_KEY, "Content-Type": "application/json"}
    try:
        resp = requests.post(url, json={"value": value}, headers=headers, timeout=3.0)
        if resp.status_code not in (200, 201):
            print(f"  [CLOUD WARN] {feed_key} returned HTTP {resp.status_code}")
    except requests.RequestException as e:
        print(f"  [CLOUD WARN] Failed to push {feed_key}: {e}")

def publish_to_cloud(air_temp, humidity, water_temp, light_pct, power_ok):
    publish_feed("water-temp", water_temp)
    publish_feed("air-temp", air_temp)
    publish_feed("humidity", humidity)
    publish_feed("light", light_pct)
    publish_feed("power-ok", int(power_ok))

# ==========================================
# DATABASE & EVENT LOGGING
# ==========================================

def is_logging_enabled():
    conn = sqlite3.connect(DB_FILE, timeout=10.0)
    cursor = conn.cursor()
    cursor.execute("SELECT value FROM settings WHERE key = 'logging_enabled'")
    row = cursor.fetchone()
    conn.close()
    return bool(row[0]) if row else True

def log_reading(ts, air_temp, humidity, water_temp, light_pct, power_v, power_ok):
    conn = sqlite3.connect(DB_FILE, timeout=10.0)
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO sensor_readings
        (timestamp, air_temp_c, humidity_pct, water_temp_c, light_pct, power_voltage, power_ok)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    """, (ts, air_temp, humidity, water_temp, light_pct, power_v, int(power_ok)))
    conn.commit()
    conn.close()

def log_event(ts, event_type, severity, message):
    conn = sqlite3.connect(DB_FILE, timeout=10.0)
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO event_log (timestamp, event_type, severity, message)
        VALUES (?, ?, ?, ?)
    """, (ts, event_type, severity, message))
    conn.commit()
    conn.close()
    print(f"  [EVENT - {severity}] {event_type}: {message}")

# ==========================================
# MAIN LOGGING LOOP
# ==========================================
def main():
    power_ok = True
    temp_alert_active = False
    last_cloud_push = 0.0

    print("Starting hydroponic data logger... Press Ctrl+C to stop.")
    while True:
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        immediate_push = False

        # 1. Sample all sensors
        air_temp, humidity = read_dht11()
        water_temp = read_water_temp_c()
        light_pct = read_light_pct()
        power_v = round(read_voltage(chan_power), 2)

        # 2. Evaluate power rail state with hysteresis
        if power_ok and power_v < POWER_FAIL_V:
            power_ok = False
            immediate_push = True
            log_event(ts, "POWER_LOSS", "CRITICAL", f"Mains power dropped to {power_v} V")
        elif not power_ok and power_v > POWER_RESTORE_V:
            power_ok = True
            immediate_push = True
            log_event(ts, "POWER_RESTORED", "INFO", f"Mains power restored ({power_v} V)")

        # 3. Evaluate water temperature range (edge-triggered)
        if water_temp is not None:
            out_of_range = (water_temp > WATER_TEMP_MAX_C) or (water_temp < WATER_TEMP_MIN_C)
            if out_of_range and not temp_alert_active:
                temp_alert_active = True
                immediate_push = True
                log_event(ts, "WATER_TEMP_ALERT", "WARNING", f"Water temp out of range: {water_temp} °C")
            elif not out_of_range and temp_alert_active:
                temp_alert_active = False
                immediate_push = True
                log_event(ts, "WATER_TEMP_NORMAL", "INFO", f"Water temp returned to safe range: {water_temp} °C")

        # 4. Commit telemetry row to SQLite
        log_reading(ts, air_temp, humidity, water_temp, light_pct, power_v, power_ok)

        # 5. Push to Adafruit IO on schedule or immediately on state change
        now = time.time()
        if immediate_push or (now - last_cloud_push >= CLOUD_INTERVAL_SEC):
            publish_to_cloud(air_temp, humidity, water_temp, light_pct, power_ok)
            last_cloud_push = now

        print(
            f"[{ts}] Air: {air_temp}°C | Hum: {humidity}% | "
            f"Water: {water_temp}°C | Light: {light_pct}% | "
            f"Power: {power_v}V ({'OK' if power_ok else 'LOSS'})"
        )

        time.sleep(POLL_INTERVAL_SEC)

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nLogger stopped by user.")
    finally:
        dht.exit()
