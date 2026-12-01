import time, board, busio
import adafruit_ads7830.ads7830 as ADC
from adafruit_ads7830.analog_in import AnalogIn

i2c = busio.I2C(board.SCL, board.SDA)
adc = ADC.ADS7830(i2c)
chan_power = AnalogIn(adc, 2)  # CH1 = Power Sense

THRESHOLD_V = 1.0

while True:
    v_pwr = (chan_power.value / 65535) * 3.3
    state = "MAINS OK" if v_pwr >= THRESHOLD_V else "POWER LOSS"
    print(f"A2 Voltage: {v_pwr:.2f} V  |  Status: {state}")
    time.sleep(0.5)
