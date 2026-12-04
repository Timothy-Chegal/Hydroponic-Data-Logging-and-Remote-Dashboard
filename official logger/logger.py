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

DB_FILE = "hydroponics.db"
POLL_INTERVAL_SEC = 5.0

# Adafruit IO credentials
AIO_USERNAME = "Timmy_Chegal"
AIO_KEY = "aio_wAaT65OWBdIpn11a6ox4nXBUdacG"
CLOUD_INTERVAL_SEC = 15.0 # pushes every 15s (adafruit IO free plan limit)

# ADS7830 Channel Assignments
CH_THERMISTOR = 0  # thermistor
CH_LIGHT = 1 # LDR
CH_POWER = 2 # simulated water pump power

VCC = 3.3
R_FIXED = 10000.0 
R0 = 10000.0  
T0 = 298.15 
BETA = 3950.0 

POWER_FAIL_V = 0.9
POWER_RESTORE_V = 1.2
WATER_TEMP_MAX_C = 26.0
WATER_TEMP_MIN_C = 16.0
AIR_TEMP_MAX_C = 30.0
HUMIDITY_MIN_PCT = 40.0

i2c = busio.I2C(board.SCL, board.SDA)
adc = ADC.ADS7830(i2c)

chan_therm = AnalogIn(adc, CH_THERMISTOR)
chan_light = AnalogIn(adc, CH_LIGHT)
chan_power = AnalogIn(adc, CH_POWER)

dht = adafruit_dht.DHT11(board.D4)

# SENSOR FUNCTIONS
def read_voltage(channel):
    return (channel.value / 65535.0) * VCC

def read_light_pct():
    v = read_voltage(chan_light)
    pct = (v / VCC) * 100.0
    return round(max(0.0, min(100.0, pct)), 1)

def read_water_temp_c():
    v = read_voltage(chan_therm)
    r_therm = R_FIXED * (VCC - v) / v
    temp_k = 1.0 / ((1.0 / T0) + (1.0 / BETA) * math.log(r_therm / R0))
    return round(temp_k - 273.15, 2)

def read_dht11():
    for _ in range(3):
        try:
            temp = dht.temperature
            hum = dht.humidity
            if temp is not None and hum is not None:
                return round(float(temp), 1), round(float(hum), 1)
        except RuntimeError:
            time.sleep(0.5)
    return None, None

# cloud sync for adafruit IO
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

# DATABASE & EVENT LOGGING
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

# MAIN LOOP
def main():
    power_ok = True
    temp_alert_active = False
    last_cloud_push = 0.0

    print("Starting hydroponic data logger... Press Ctrl+C to stop.")
    while True:
        ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        immediate_push = False

        # reading values from sensors
        air_temp, humidity = read_dht11()
        water_temp = read_water_temp_c()
        light_pct = read_light_pct()
        power_v = round(read_voltage(chan_power), 2)

        # checking water pump power status
        if power_ok and power_v < POWER_FAIL_V:
            power_ok = False
            immediate_push = True
            log_event(ts, "POWER_LOSS", "CRITICAL", f"Mains power dropped to {power_v} V")
        elif not power_ok and power_v > POWER_RESTORE_V:
            power_ok = True
            immediate_push = True
            log_event(ts, "POWER_RESTORED", "INFO", f"Mains power restored ({power_v} V)")

        # checking water temperature range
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

        # logging data to .db file using sqlite
        log_reading(ts, air_temp, humidity, water_temp, light_pct, power_v, power_ok)

        # sending data to adafruit IO to display on remote dashboard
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
        print("\nStopping logger")
    finally:
        dht.exit()
