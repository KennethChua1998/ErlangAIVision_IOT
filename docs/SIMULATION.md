# Simulation and No-Hardware Testing

## Wokwi

The `wokwi` environment runs real C++ boot, networking, commands, health, reconnect, LED, and virtual-servo paths. Wokwi does not emulate camera/audio peripherals.

~~~powershell
cd firmware
pio run -e wokwi
~~~

Use the Wokwi VS Code extension and LaptopEdge's current Wi-Fi receiver instructions. Send movement commands, observe health/servo movement, and restart the receiver to test reconnect. `firmware/src/boards.h` remains authoritative for physical pins.

## LaptopEdge software camera

~~~powershell
python src/transport/simulate_device.py --synthetic
~~~

Run this from the companion LaptopEdge repository. It generates protocol-compatible media/health and responds visibly to pan commands. Use `--help` for options. It does not prove physical power, camera/mic initialization, servo direction, or USB enumeration.

For rehearsal: validate fullstack with the software camera, firmware behavior with Wokwi, then repeat on physical hardware and capture README visuals.