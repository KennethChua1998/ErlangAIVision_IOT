# Device Transport Protocol

The ESP32 initiates Wi-Fi connections. LaptopEdge owns authentication, authorization, action limits, auditing, and cloud communication.

## Wi-Fi WebSocket

Each binary message is one-byte type, four-byte unsigned big-endian payload length, then payload.

| Type | Payload |
|---|---|
| `0x01` | JPEG video |
| `0x02` | raw microphone PCM |
| `0x03` | UTF-8 health JSON |
| `0x04` | JPEG requested snapshot |

Health includes `rssi`, `fps`, `uptime`, `pan`, `tilt`, `heap`, `psram`, `cam`, and `mic`; provisioned Wi-Fi may include `edge_token`.

Commands are WebSocket text JSON:

~~~json
{"cmd":"pan","angle":120}
{"cmd":"pan_delta","delta":-10}
{"cmd":"tilt","angle":95}
{"cmd":"tilt_delta","delta":5}
{"cmd":"snapshot"}
~~~

## USB-CDC

Newline-delimited device records:

~~~text
V <base64-jpeg>
S <base64-jpeg>
H {"fps":12,"uptime":42,"pan":90,"tilt":90}
~~~

USB currently has no audio record. Host commands use the same JSON objects, one per line.

Firmware ignores invalid commands, clamps positions, and slews rather than jumping. Consumers must tolerate dropped media, partial/reconnected USB streams, and extra health fields. Do not expose the receiver publicly.