"""Bridge the local ESP32 device socket to the SentinelEdge backend.

The ESP32 keeps dialing into this laptop over the existing LAN WebSocket
protocol. This bridge separately dials out to the FastAPI backend with the
device-bound edge token, forwards health, and relays backend commands back to
the firmware.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

import websockets

from device_hub import DeviceHub


DEFAULT_API_BASE_URL = "http://localhost:8000"
DEFAULT_DEVICE_PORT = 8765
DEFAULT_HEARTBEAT_INTERVAL_S = 2.0
DEFAULT_CONFIG_POLL_INTERVAL_S = 30.0
DEFAULT_RECONNECT_MAX_S = 30.0
DEFAULT_SNAPSHOT_TIMEOUT_S = 3.0
DEFAULT_STREAM_HOST = "0.0.0.0"
DEFAULT_STREAM_PORT = 8766
MJPEG_BOUNDARY = "sentineledgeframe"


log = logging.getLogger("sentineledge.edge_bridge")


@dataclass
class BridgeConfig:
    api_base_url: str
    edge_token: str = ""
    device_port: int = DEFAULT_DEVICE_PORT
    heartbeat_interval_s: float = DEFAULT_HEARTBEAT_INTERVAL_S
    config_poll_interval_s: float = DEFAULT_CONFIG_POLL_INTERVAL_S
    reconnect_max_s: float = DEFAULT_RECONNECT_MAX_S
    snapshot_timeout_s: float = DEFAULT_SNAPSHOT_TIMEOUT_S
    stream_host: str = DEFAULT_STREAM_HOST
    stream_port: int = DEFAULT_STREAM_PORT

    @property
    def edge_ws_url(self) -> str:
        return self._edge_ws_url("/api/v1/edge/ws")

    @property
    def edge_stream_ws_url(self) -> str:
        return self._edge_ws_url("/api/v1/edge/stream")

    def _edge_ws_url(self, path: str) -> str:
        parsed = urllib.parse.urlparse(self.api_base_url)
        scheme = "wss" if parsed.scheme == "https" else "ws"
        base_path = parsed.path.rstrip("/")
        return urllib.parse.urlunparse(
            (
                scheme,
                parsed.netloc,
                f"{base_path}{path}",
                "",
                "",
                "",
            )
        )


class BackendClient:
    def __init__(self, config: BridgeConfig):
        self.config = config

    async def post_heartbeat(self, payload: dict[str, Any]) -> dict[str, Any]:
        return await asyncio.to_thread(
            self._request_json,
            "POST",
            "/api/v1/edge/heartbeat",
            payload,
        )

    async def active_configs(self) -> dict[str, Any]:
        return await asyncio.to_thread(
            self._request_json,
            "GET",
            "/api/v1/edge/agents/active",
            None,
        )

    def _request_json(
        self,
        method: str,
        path: str,
        payload: dict[str, Any] | None,
    ) -> dict[str, Any]:
        url = f"{self.config.api_base_url.rstrip('/')}{path}"
        body = None if payload is None else json.dumps(payload).encode("utf-8")
        headers = {"Authorization": f"Bearer {self.config.edge_token}"}
        if payload is not None:
            headers["Content-Type"] = "application/json"

        request = urllib.request.Request(url, data=body, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                raw = response.read()
                return json.loads(raw.decode("utf-8")) if raw else {}
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", errors="replace")
            try:
                body_obj = json.loads(raw) if raw else {}
            except json.JSONDecodeError:
                body_obj = {"error": {"code": "http_error", "message": raw}}
            raise BackendRequestError(exc.code, body_obj) from exc
        except urllib.error.URLError as exc:
            raise BackendRequestError(0, {"error": {"code": "backend_unreachable", "message": str(exc)}}) from exc


class BackendRequestError(RuntimeError):
    def __init__(self, status_code: int, body: dict[str, Any]):
        self.status_code = status_code
        self.body = body
        error = body.get("error") if isinstance(body, dict) else None
        code = error.get("code") if isinstance(error, dict) else "backend_error"
        message = error.get("message") if isinstance(error, dict) else str(body)
        super().__init__(f"{status_code} {code}: {message}")


def health_to_heartbeat(health: dict[str, Any] | None, connected: bool) -> dict[str, Any]:
    health = health or {}
    return {
        "health_status": "online" if connected else "offline",
        "rssi": _number_or_default(health.get("rssi"), 0.0),
        "fps": _number_or_default(health.get("fps"), 0.0),
        "current_pan": _angle_or_default(health.get("pan")),
        "current_tilt": _angle_or_default(health.get("tilt")),
    }


def command_to_device_command(message: dict[str, Any]) -> dict[str, Any] | None:
    payload = message.get("payload")
    if not isinstance(payload, dict):
        payload = {}

    msg_type = message.get("type")
    if msg_type == "command.pan_camera":
        return {"cmd": "pan", "angle": _angle_or_default(payload.get("angle"))}
    if msg_type == "command.tilt_camera":
        return {"cmd": "tilt", "angle": _angle_or_default(payload.get("angle"))}
    if msg_type == "command.get_live_snapshot":
        return {"cmd": "snapshot"}
    return None


def command_result(request_id: Any, status: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "type": "response.command_result",
        "request_id": str(request_id or ""),
        "status": status,
        "payload": payload or {},
    }


class EdgeBridge:
    def __init__(self, config: BridgeConfig, hub: DeviceHub | None = None):
        self.config = config
        self.hub = hub or DeviceHub()
        self.backend = BackendClient(config)
        self._last_connected: bool | None = None
        self._token_ready = asyncio.Event()
        if self.config.edge_token:
            self._token_ready.set()
        self.hub.on_health = self._handle_device_health

    async def run(self) -> None:
        async with self.hub.serve(self.config.device_port):
            if isinstance(self.hub, DeviceHub):
                log.info("device listener ready on ws://0.0.0.0:%s/", self.config.device_port)
                if not self.config.edge_token:
                    log.info("waiting for edge token from QR-provisioned camera")
            else:
                log.info("reading device over USB serial")
                if not self.config.edge_token:
                    log.warning("no edge token set; backend forwarding will wait. "
                                "Pass --edge-token for the cloud path (local :%s preview still works)",
                                self.config.stream_port)
            await asyncio.gather(
                self._heartbeat_loop(),
                self._config_loop(),
                self._backend_ws_loop(),
                self._backend_stream_loop(),
                self._stream_server_loop(),
            )

    def _handle_device_health(self, raw: str) -> None:
        try:
            health = json.loads(raw)
        except json.JSONDecodeError:
            return
        if not isinstance(health, dict):
            return
        token = health.get("edge_token") or health.get("t") or ""
        if not isinstance(token, str) or not token.strip():
            return
        token = token.strip()
        if self.config.edge_token and self.config.edge_token != token:
            log.warning("ignoring different edge token from device health")
            return
        if not self.config.edge_token:
            self.config.edge_token = token
            log.info("edge token received from QR-provisioned camera")
        self._token_ready.set()

    async def _wait_for_edge_token(self) -> None:
        if self.config.edge_token:
            return
        await self._token_ready.wait()


    async def _stream_server_loop(self) -> None:
        server = await asyncio.start_server(
            self._handle_stream_request,
            self.config.stream_host,
            self.config.stream_port,
        )
        log.info(
            "video stream ready on http://%s:%s/video.mjpg",
            self.config.stream_host,
            self.config.stream_port,
        )
        async with server:
            await server.serve_forever()

    async def _handle_stream_request(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter,
    ) -> None:
        try:
            raw = await asyncio.wait_for(reader.readline(), timeout=5)
            request_line = raw.decode("ascii", errors="ignore").strip()
            while True:
                line = await asyncio.wait_for(reader.readline(), timeout=5)
                if line in (b"\r\n", b"\n", b""):
                    break

            path = request_line.split(" ")[1] if request_line else "/"
            route = urllib.parse.urlparse(path).path
            if route == "/video.mjpg":
                await self._serve_mjpeg(writer)
            elif route == "/snapshot.jpg":
                await self._serve_snapshot(writer)
            elif route == "/health":
                await self._serve_stream_health(writer)
            else:
                await self._send_http_response(writer, "404 Not Found", "text/plain", b"not found")
        except Exception as exc:  # noqa: BLE001 - request handlers must not stop the bridge
            log.debug("stream request failed: %s", exc)
        finally:
            writer.close()
            try:
                await writer.wait_closed()
            except ConnectionError:
                pass

    async def _serve_mjpeg(self, writer: asyncio.StreamWriter) -> None:
        header = (
            "HTTP/1.1 200 OK\r\n"
            f"Content-Type: multipart/x-mixed-replace; boundary={MJPEG_BOUNDARY}\r\n"
            "Cache-Control: no-store, no-cache, must-revalidate, max-age=0\r\n"
            "Pragma: no-cache\r\n"
            "Access-Control-Allow-Origin: *\r\n"
            "Connection: close\r\n"
            "\r\n"
        )
        writer.write(header.encode("ascii"))
        await writer.drain()

        last_frame: bytes | None = None
        while True:
            frame = self.hub.latest.get("jpeg")
            if isinstance(frame, bytes) and frame and frame is not last_frame:
                part_header = (
                    f"--{MJPEG_BOUNDARY}\r\n"
                    "Content-Type: image/jpeg\r\n"
                    f"Content-Length: {len(frame)}\r\n"
                    "\r\n"
                )
                writer.write(part_header.encode("ascii") + frame + b"\r\n")
                await writer.drain()
                last_frame = frame
            await asyncio.sleep(0.05)

    async def _serve_snapshot(self, writer: asyncio.StreamWriter) -> None:
        frame = self.hub.latest.get("jpeg")
        if not isinstance(frame, bytes) or not frame:
            await self._send_http_response(
                writer,
                "503 Service Unavailable",
                "text/plain",
                b"no frame available",
            )
            return
        await self._send_http_response(writer, "200 OK", "image/jpeg", frame)

    async def _serve_stream_health(self, writer: asyncio.StreamWriter) -> None:
        payload = json.dumps(
            {
                "device_connected": self.hub.connected,
                "has_frame": bool(self.hub.latest.get("jpeg")),
                "fps_received": self.hub.fps_now(),
                "health": self.hub.health or {},
            }
        ).encode("utf-8")
        await self._send_http_response(writer, "200 OK", "application/json", payload)

    async def _send_http_response(
        self,
        writer: asyncio.StreamWriter,
        status: str,
        content_type: str,
        body: bytes,
    ) -> None:
        writer.write(
            (
                f"HTTP/1.1 {status}\r\n"
                f"Content-Type: {content_type}\r\n"
                f"Content-Length: {len(body)}\r\n"
                "Cache-Control: no-store\r\n"
                "Access-Control-Allow-Origin: *\r\n"
                "Connection: close\r\n"
                "\r\n"
            ).encode("ascii")
            + body
        )
        await writer.drain()

    async def _heartbeat_loop(self) -> None:
        while True:
            await self._wait_for_edge_token()
            connected = self.hub.connected
            if connected or self._last_connected is not connected:
                payload = health_to_heartbeat(self.hub.health, connected)
                try:
                    await self.backend.post_heartbeat(payload)
                    log.debug("heartbeat sent: %s", payload)
                except BackendRequestError as exc:
                    log.warning("heartbeat failed: %s", exc)
                self._last_connected = connected
            await asyncio.sleep(self.config.heartbeat_interval_s)

    async def _config_loop(self) -> None:
        while True:
            await self._wait_for_edge_token()
            try:
                response = await self.backend.active_configs()
                configs = response.get("data", [])
                log.info("active backend configs: %s", len(configs) if isinstance(configs, list) else "unknown")
            except BackendRequestError as exc:
                log.warning("active config pull failed: %s", exc)
            await asyncio.sleep(self.config.config_poll_interval_s)

    async def _backend_ws_loop(self) -> None:
        backoff = 1.0
        while True:
            try:
                await self._run_backend_ws_once()
                backoff = 1.0
            except Exception as exc:  # noqa: BLE001 - bridge must keep reconnecting
                log.warning("backend websocket disconnected: %s", exc)
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, self.config.reconnect_max_s)

    async def _backend_stream_loop(self) -> None:
        """Forward the device's JPEG frames into the backend video relay so the
        app can pull live MJPEG from the backend (T3), the way consumer cameras
        stream: device -> edge relay -> cloud -> app. The app never talks to
        this laptop directly."""
        backoff = 1.0
        while True:
            try:
                await self._run_backend_stream_once()
                backoff = 1.0
            except Exception as exc:  # noqa: BLE001 - keep reconnecting
                log.warning("backend video stream disconnected: %s", exc)
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, self.config.reconnect_max_s)

    async def _run_backend_stream_once(self) -> None:
        await self._wait_for_edge_token()
        headers = {"Authorization": f"Bearer {self.config.edge_token}"}
        log.info("connecting backend video stream: %s", self.config.edge_stream_ws_url)
        async with _connect_websocket(self.config.edge_stream_ws_url, headers) as websocket:
            log.info("backend video stream connected")
            last_frame: bytes | None = None
            while True:
                frame = self.hub.latest.get("jpeg")
                if isinstance(frame, bytes) and frame and frame is not last_frame:
                    await websocket.send(frame)
                    last_frame = frame
                # ~33 ms poll matches the firmware's frame cap; the backend
                # broker drops stale frames for slow viewers.
                await asyncio.sleep(0.03)

    async def _run_backend_ws_once(self) -> None:
        await self._wait_for_edge_token()
        headers = {"Authorization": f"Bearer {self.config.edge_token}"}
        log.info("connecting backend websocket: %s", self.config.edge_ws_url)
        async with _connect_websocket(self.config.edge_ws_url, headers) as websocket:
            log.info("backend websocket connected")
            async for raw in websocket:
                try:
                    message = json.loads(raw)
                except json.JSONDecodeError:
                    log.warning("ignoring non-json backend websocket message")
                    continue
                result = await self._handle_backend_command(message)
                if result is not None:
                    await websocket.send(json.dumps(result))

    async def _handle_backend_command(self, message: dict[str, Any]) -> dict[str, Any] | None:
        request_id = message.get("request_id")
        device_command = command_to_device_command(message)
        if device_command is None:
            log.debug("ignoring backend websocket message: %s", message.get("type"))
            return None

        log.info("backend command %s request_id=%s", message.get("type"), request_id)
        if not self.hub.connected:
            return command_result(request_id, "error", {"error": "device_not_connected"})

        if device_command["cmd"] == "snapshot":
            started = time.time()
            jpeg = await self.hub.request_snapshot(timeout=self.config.snapshot_timeout_s)
            if jpeg is None:
                return command_result(request_id, "error", {"error": "snapshot_timeout"})
            return command_result(
                request_id,
                "ok",
                {
                    "snapshot_bytes": len(jpeg),
                    "captured_at_unix": started,
                },
            )

        sent = await self.hub.send_cmd(device_command)
        if not sent:
            return command_result(request_id, "error", {"error": "device_send_failed"})
        payload = {key: value for key, value in device_command.items() if key != "cmd"}
        return command_result(request_id, "ok", payload)


@asynccontextmanager
async def _connect_websocket(url: str, headers: dict[str, str]):
    try:
        async with websockets.connect(url, additional_headers=headers) as websocket:
            yield websocket
    except TypeError as exc:
        if 'additional_headers' not in str(exc):
            raise
        async with websockets.connect(url, extra_headers=headers) as websocket:
            yield websocket


def _number_or_default(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _angle_or_default(value: Any, default: int = 90) -> int:
    try:
        angle = round(float(value))
    except (TypeError, ValueError):
        angle = default
    return max(0, min(180, angle))


def config_from_env(args: argparse.Namespace) -> BridgeConfig:
    edge_token = args.edge_token or os.getenv("SENTINELEDGE_EDGE_TOKEN", "")

    return BridgeConfig(
        api_base_url=args.api_base_url or os.getenv("SENTINELEDGE_API_BASE_URL", DEFAULT_API_BASE_URL),
        edge_token=edge_token,
        device_port=args.device_port,
        heartbeat_interval_s=args.heartbeat_interval,
        config_poll_interval_s=args.config_poll_interval,
        reconnect_max_s=args.reconnect_max,
        snapshot_timeout_s=args.snapshot_timeout,
        stream_host=args.stream_host,
        stream_port=args.stream_port,
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Bridge ESP32 device WebSocket traffic to the SentinelEdge backend.")
    parser.add_argument("--api-base-url", default=None, help="Backend base URL, default env or http://localhost:8000")
    parser.add_argument("--edge-token", default=None, help="Device edge token, default SENTINELEDGE_EDGE_TOKEN or QR-provisioned camera token")
    parser.add_argument("--device-port", type=int, default=DEFAULT_DEVICE_PORT, help="Port the ESP32 dials into")
    parser.add_argument("--heartbeat-interval", type=float, default=DEFAULT_HEARTBEAT_INTERVAL_S)
    parser.add_argument("--config-poll-interval", type=float, default=DEFAULT_CONFIG_POLL_INTERVAL_S)
    parser.add_argument("--reconnect-max", type=float, default=DEFAULT_RECONNECT_MAX_S)
    parser.add_argument("--snapshot-timeout", type=float, default=DEFAULT_SNAPSHOT_TIMEOUT_S)
    parser.add_argument("--stream-host", default=DEFAULT_STREAM_HOST)
    parser.add_argument("--stream-port", type=int, default=DEFAULT_STREAM_PORT)
    parser.add_argument(
        "--serial-port",
        default=os.getenv("SENTINELEDGE_SERIAL_PORT"),
        help="USB serial port of a tethered ESP32 (e.g. COM5 or /dev/ttyACM0). "
        "When set, the device is read over USB instead of the WiFi WebSocket server.",
    )
    parser.add_argument("--serial-baud", type=int, default=115200, help="Serial baud (ignored for USB-CDC, but pyserial needs it)")
    parser.add_argument("--log-level", default="INFO")
    return parser.parse_args()


async def async_main() -> None:
    args = parse_args()
    logging.basicConfig(
        level=getattr(logging, args.log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    hub = None
    if args.serial_port:
        # USB-tethered device: read frames over serial instead of the WiFi WS
        # server. Imported lazily so the WiFi path doesn't require pyserial.
        from serial_hub import SerialDeviceHub

        hub = SerialDeviceHub(args.serial_port, args.serial_baud)
        log.info("device source: USB serial %s @ %d", args.serial_port, args.serial_baud)
    await EdgeBridge(config_from_env(args), hub=hub).run()


if __name__ == "__main__":
    asyncio.run(async_main())



