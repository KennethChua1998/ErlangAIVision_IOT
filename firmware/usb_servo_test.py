"""USB serial servo calibration helper.

Requires firmware built with USB_SERVO_DEBUG=1.
Install dependency if needed:
    python -m pip install pyserial
"""

import argparse
import sys
import time

try:
    import serial
    from serial.tools import list_ports
except ImportError:
    print("Missing dependency: pyserial")
    print("Install it with: python -m pip install pyserial")
    sys.exit(2)


def list_serial_ports() -> None:
    ports = list(list_ports.comports())
    if not ports:
        print("No serial ports found.")
        return
    for port in ports:
        print(f"{port.device}: {port.description} [{port.hwid}]")


def send_line(ser: serial.Serial, line: str, delay: float) -> None:
    print(f"> {line}")
    ser.write((line + "\n").encode("ascii"))
    ser.flush()
    time.sleep(delay)
    while ser.in_waiting:
        text = ser.read(ser.in_waiting).decode("utf-8", errors="replace")
        print(text, end="" if text.endswith("\n") else "\n")


def run_sequence(ser: serial.Serial, axis: str, values: list[int], delay: float) -> None:
    send_line(ser, "center", delay)
    for value in values:
        send_line(ser, f"{axis} {value}", delay)
    send_line(ser, "status", delay)


def main() -> int:
    parser = argparse.ArgumentParser(description="Send USB servo debug commands to the ESP32.")
    parser.add_argument("--port", "-p", help="Serial port, for example COM5")
    parser.add_argument("--baud", "-b", type=int, default=115200)
    parser.add_argument("--delay", "-d", type=float, default=0.7, help="Seconds between commands")
    parser.add_argument("--list", action="store_true", help="List serial ports and exit")
    parser.add_argument("--cmd", action="append", help="Command to send. Can be repeated.")
    parser.add_argument("--tilt-sweep", action="store_true", help="Safe tilt sweep: 90,85,95,80,100,90")
    parser.add_argument("--pan-sweep", action="store_true", help="Pan sweep: 90,60,120,90")
    args = parser.parse_args()

    if args.list:
        list_serial_ports()
        return 0

    if not args.port:
        print("Provide --port COMx, or use --list to find the board.")
        return 2

    commands = args.cmd or []
    if not commands and not args.tilt_sweep and not args.pan_sweep:
        commands = ["help", "center", "status"]

    with serial.Serial(args.port, args.baud, timeout=0.2, write_timeout=2) as ser:
        time.sleep(1.5)
        if ser.in_waiting:
            print(ser.read(ser.in_waiting).decode("utf-8", errors="replace"), end="")

        for command in commands:
            send_line(ser, command, args.delay)
        if args.tilt_sweep:
            run_sequence(ser, "tilt", [90, 85, 95, 80, 100, 90], args.delay)
        if args.pan_sweep:
            run_sequence(ser, "pan", [90, 60, 120, 90], args.delay)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
