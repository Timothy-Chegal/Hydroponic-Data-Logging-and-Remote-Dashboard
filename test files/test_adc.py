import time, board, busio
import adafruit_ads7830.ads7830 as ADC
from adafruit_ads7830.analog_in import AnalogIn

i2c = busio.I2C(board.SCL, board.SDA)
adc = ADC.ADS7830(i2c)
chan_light = AnalogIn(adc, 0)
chan_temp = AnalogIn(adc, 1)

while True:
    print(f"Light raw: {chan_light.value} | Thermistor raw: {chan_temp.value}")
    time.sleep(1)
