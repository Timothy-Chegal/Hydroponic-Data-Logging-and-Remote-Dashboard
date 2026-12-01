import time, board, adafruit_dht

dht = adafruit_dht.DHT11(board.D4)
while True:
    try:
        print(f"Temp: {dht.temperature} C | Humidity: {dht.humidity}%")
    except RuntimeError as e:
        print(f"Retrying read: {e}")
    time.sleep(2.5)
