"""Tkinter desktop console for the SentinelEdge edge laptop bridge.

Run from source:
    python receiver/edge_console.py

When packaged with PyInstaller, this file also acts as a small dispatcher so the
frozen app can launch bridge/simulator child processes without requiring a
separate Python executable.
"""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import shutil
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import urllib.error
import urllib.request
import webbrowser

APP_TITLE = "SentinelEdge Edge Console"
DEFAULT_BACKEND_URL = "http://localhost:8000"
DEFAULT_STREAM_PORT = "8766"
DEFAULT_DEVICE_PORT = "8765"
CONFIG_FILE = ".edge_console.local.json"
SOURCE_REAL_USB = "Real ESP32 USB"
SOURCE_SIM_SYNTH = "Simulator Synthetic"
SOURCE_SIM_WEBCAM = "Simulator Webcam"
SOURCE_SIM_VIDEO = "Simulator Video"
SOURCE_MODES = (SOURCE_REAL_USB, SOURCE_SIM_SYNTH, SOURCE_SIM_WEBCAM, SOURCE_SIM_VIDEO)


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def receiver_dir() -> Path:
    if is_frozen():
        base = Path(sys.executable).resolve().parent
        candidate = base / "receiver"
        if candidate.exists():
            return candidate
        bundle = Path(getattr(sys, "_MEIPASS", base)) / "receiver"
        if bundle.exists():
            return bundle
    return Path(__file__).resolve().parent


def repo_root() -> Path:
    return receiver_dir().parent


def config_path() -> Path:
    return receiver_dir() / CONFIG_FILE


def bridge_child_command(args: list[str], python_exe: str) -> list[str]:
    if is_frozen():
        return [sys.executable, "--run-edge-bridge", *args]
    return [python_exe, "-u", str(receiver_dir() / "edge_bridge.py"), *args]


def simulator_child_command(args: list[str], python_exe: str) -> list[str]:
    if is_frozen():
        return [sys.executable, "--run-simulate-device", *args]
    return [python_exe, "-u", str(receiver_dir() / "simulate_device.py"), *args]


def python_candidates() -> list[str]:
    candidates: list[str] = []
    env_python = os.getenv("SENTINELEDGE_EDGE_PYTHON")
    if env_python:
        candidates.append(env_python)
    candidates.append(sys.executable)
    for name in ("python", "python3"):
        resolved = shutil.which(name)
        if resolved:
            candidates.append(resolved)
    if os.name == "nt":
        try:
            result = subprocess.run(["py", "-0p"], capture_output=True, text=True, timeout=5)
            for line in result.stdout.splitlines():
                parts = line.strip().split()
                if parts:
                    candidate = parts[-1]
                    if candidate.lower().endswith("python.exe"):
                        candidates.append(candidate)
        except (OSError, subprocess.SubprocessError):
            pass
    seen: set[str] = set()
    unique: list[str] = []
    for candidate in candidates:
        normalized = str(Path(candidate).expanduser()) if candidate else ""
        key = normalized.lower()
        if normalized and key not in seen:
            seen.add(key)
            unique.append(normalized)
    return unique


def missing_python_modules(python_exe: str, modules: tuple[str, ...]) -> list[str]:
    missing: list[str] = []
    for module in modules:
        try:
            result = subprocess.run(
                [python_exe, "-c", f"import {module}"],
                capture_output=True,
                text=True,
                timeout=8,
            )
        except (OSError, subprocess.SubprocessError):
            missing.append(module)
            continue
        if result.returncode != 0:
            missing.append(module)
    return missing


def detect_child_python(modules: tuple[str, ...] = ("websockets",)) -> str:
    for candidate in python_candidates():
        if not missing_python_modules(candidate, modules):
            return candidate
    return sys.executable


def available_serial_ports() -> list[str]:
    try:
        from serial.tools import list_ports

        return [port.device for port in list_ports.comports()]
    except Exception:
        if os.name == "nt":
            return [f"COM{i}" for i in range(1, 33)]
        return sorted(str(p) for p in Path("/dev").glob("tty.*")) + sorted(str(p) for p in Path("/dev").glob("ttyUSB*"))


class ManagedProcess:
    def __init__(self, name: str, command: list[str], cwd: Path, output_queue: queue.Queue[tuple[str, str]]):
        self.name = name
        self.command = command
        self.cwd = cwd
        self.output_queue = output_queue
        self.process: subprocess.Popen[str] | None = None
        self._thread: threading.Thread | None = None

    @property
    def running(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def start(self) -> None:
        if self.running:
            return
        env = os.environ.copy()
        env["PYTHONUNBUFFERED"] = "1"
        creationflags = 0
        if os.name == "nt":
            creationflags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        self.process = subprocess.Popen(
            self.command,
            cwd=str(self.cwd),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            env=env,
            creationflags=creationflags,
        )
        self.output_queue.put((self.name, f"started: {' '.join(self.command)}"))
        self._thread = threading.Thread(target=self._reader, daemon=True)
        self._thread.start()

    def _reader(self) -> None:
        assert self.process is not None
        assert self.process.stdout is not None
        for line in self.process.stdout:
            self.output_queue.put((self.name, line.rstrip()))
        code = self.process.wait()
        self.output_queue.put((self.name, f"exited with code {code}"))

    def stop(self, timeout: float = 4.0) -> None:
        if self.process is None:
            return
        proc = self.process
        if proc.poll() is None:
            self.output_queue.put((self.name, "stopping"))
            proc.terminate()
            try:
                proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                self.output_queue.put((self.name, "force killing"))
                proc.kill()
                proc.wait(timeout=timeout)
        self.process = None


class EdgeConsole(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP_TITLE)
        self.geometry("980x720")
        self.minsize(860, 600)

        self.output_queue: queue.Queue[tuple[str, str]] = queue.Queue()
        self.bridge_proc: ManagedProcess | None = None
        self.sim_proc: ManagedProcess | None = None
        self._health_fail_count = 0

        self.backend_url = tk.StringVar(value=DEFAULT_BACKEND_URL)
        self.child_python = tk.StringVar(value=detect_child_python(("websockets", "cv2", "numpy")))
        self.edge_token = tk.StringVar(value="")
        self.remember_token = tk.BooleanVar(value=False)
        self.source_mode = tk.StringVar(value=SOURCE_REAL_USB)
        self.serial_port = tk.StringVar(value="")
        self.stream_port = tk.StringVar(value=DEFAULT_STREAM_PORT)
        self.device_port = tk.StringVar(value=DEFAULT_DEVICE_PORT)
        self.sim_fps = tk.StringVar(value="25")
        self.video_path = tk.StringVar(value="")
        self.bridge_status = tk.StringVar(value="Bridge: stopped")
        self.sim_status = tk.StringVar(value="Simulator: stopped")
        self.health_status = tk.StringVar(value="Health: not checked")
        self.fps_status = tk.StringVar(value="FPS: -")

        self._build_ui()
        self._load_config()
        self._refresh_ports(select_current=True)
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(200, self._drain_output)
        self.after(1000, self._poll_health)
        self.after(500, self._refresh_process_status_loop)

    def _build_ui(self) -> None:
        outer = ttk.Frame(self, padding=12)
        outer.pack(fill=tk.BOTH, expand=True)

        config = ttk.LabelFrame(outer, text="Bridge Configuration", padding=10)
        config.pack(fill=tk.X)
        config.columnconfigure(1, weight=1)
        config.columnconfigure(4, weight=1)

        ttk.Label(config, text="Source").grid(row=0, column=0, sticky=tk.W, padx=(0, 8), pady=4)
        source = ttk.Combobox(config, textvariable=self.source_mode, values=SOURCE_MODES, state="readonly")
        source.grid(row=0, column=1, sticky=tk.EW, pady=4)
        source.bind("<<ComboboxSelected>>", lambda _event: self._sync_mode_state())

        ttk.Label(config, text="Backend URL").grid(row=0, column=2, sticky=tk.W, padx=(16, 8), pady=4)
        ttk.Entry(config, textvariable=self.backend_url).grid(row=0, column=3, columnspan=2, sticky=tk.EW, pady=4)

        ttk.Label(config, text="Edge token").grid(row=1, column=0, sticky=tk.W, padx=(0, 8), pady=4)
        ttk.Entry(config, textvariable=self.edge_token, show="*").grid(row=1, column=1, sticky=tk.EW, pady=4)
        ttk.Checkbutton(config, text="Remember token", variable=self.remember_token).grid(row=1, column=2, sticky=tk.W, padx=(16, 8), pady=4)

        ttk.Label(config, text="Stream port").grid(row=1, column=3, sticky=tk.W, padx=(16, 8), pady=4)
        ttk.Entry(config, textvariable=self.stream_port, width=10).grid(row=1, column=4, sticky=tk.W, pady=4)

        ttk.Label(config, text="Serial port").grid(row=2, column=0, sticky=tk.W, padx=(0, 8), pady=4)
        self.serial_combo = ttk.Combobox(config, textvariable=self.serial_port)
        self.serial_combo.grid(row=2, column=1, sticky=tk.EW, pady=4)
        ttk.Button(config, text="Refresh ports", command=self._refresh_ports).grid(row=2, column=2, sticky=tk.W, padx=(16, 8), pady=4)

        ttk.Label(config, text="Device WS port").grid(row=2, column=3, sticky=tk.W, padx=(16, 8), pady=4)
        ttk.Entry(config, textvariable=self.device_port, width=10).grid(row=2, column=4, sticky=tk.W, pady=4)

        ttk.Label(config, text="Simulator FPS").grid(row=3, column=0, sticky=tk.W, padx=(0, 8), pady=4)
        ttk.Entry(config, textvariable=self.sim_fps, width=10).grid(row=3, column=1, sticky=tk.W, pady=4)

        ttk.Label(config, text="Video file").grid(row=3, column=2, sticky=tk.W, padx=(16, 8), pady=4)
        self.video_entry = ttk.Entry(config, textvariable=self.video_path)
        self.video_entry.grid(row=3, column=3, sticky=tk.EW, pady=4)
        self.video_button = ttk.Button(config, text="Browse", command=self._browse_video)
        self.video_button.grid(row=3, column=4, sticky=tk.W, padx=(8, 0), pady=4)

        ttk.Label(config, text="Child Python").grid(row=4, column=0, sticky=tk.W, padx=(0, 8), pady=4)
        ttk.Entry(config, textvariable=self.child_python).grid(row=4, column=1, columnspan=3, sticky=tk.EW, pady=4)
        ttk.Button(config, text="Auto", command=self._auto_python).grid(row=4, column=4, sticky=tk.W, padx=(8, 0), pady=4)

        controls = ttk.Frame(outer)
        controls.pack(fill=tk.X, pady=(12, 8))
        ttk.Button(controls, text="Start", command=self._start).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(controls, text="Stop", command=self._stop).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(controls, text="Open Health", command=lambda: self._open_url("health")).pack(side=tk.LEFT, padx=(12, 8))
        ttk.Button(controls, text="Open Snapshot", command=lambda: self._open_url("snapshot.jpg")).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(controls, text="Open MJPEG", command=lambda: self._open_url("video.mjpg")).pack(side=tk.LEFT, padx=(0, 8))
        ttk.Button(controls, text="Clear Log", command=self._clear_log).pack(side=tk.RIGHT)

        status = ttk.LabelFrame(outer, text="Status", padding=10)
        status.pack(fill=tk.X, pady=(0, 8))
        ttk.Label(status, textvariable=self.bridge_status).pack(side=tk.LEFT, padx=(0, 24))
        ttk.Label(status, textvariable=self.sim_status).pack(side=tk.LEFT, padx=(0, 24))
        ttk.Label(status, textvariable=self.health_status).pack(side=tk.LEFT, padx=(0, 24))
        ttk.Label(status, textvariable=self.fps_status).pack(side=tk.LEFT)

        log_frame = ttk.LabelFrame(outer, text="Process Log", padding=8)
        log_frame.pack(fill=tk.BOTH, expand=True)
        log_frame.rowconfigure(0, weight=1)
        log_frame.columnconfigure(0, weight=1)
        self.log_text = tk.Text(log_frame, wrap=tk.WORD, height=18)
        self.log_text.grid(row=0, column=0, sticky=tk.NSEW)
        scroll = ttk.Scrollbar(log_frame, command=self.log_text.yview)
        scroll.grid(row=0, column=1, sticky=tk.NS)
        self.log_text.configure(yscrollcommand=scroll.set)

        self._sync_mode_state()

    def _load_config(self) -> None:
        path = config_path()
        if not path.exists():
            return
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            self._append_log("console", f"could not read config: {path}")
            return
        self.backend_url.set(data.get("backend_url") or DEFAULT_BACKEND_URL)
        saved_python = data.get("child_python") or self.child_python.get()
        if saved_python and not missing_python_modules(saved_python, ("websockets", "cv2", "numpy")):
            self.child_python.set(saved_python)
        else:
            self.child_python.set(detect_child_python(("websockets", "cv2", "numpy")))
        self.source_mode.set(data.get("source_mode") or SOURCE_REAL_USB)
        self.serial_port.set(data.get("serial_port") or "")
        self.stream_port.set(str(data.get("stream_port") or DEFAULT_STREAM_PORT))
        self.device_port.set(str(data.get("device_port") or DEFAULT_DEVICE_PORT))
        self.sim_fps.set(str(data.get("sim_fps") or "25"))
        self.video_path.set(data.get("video_path") or "")
        self.remember_token.set(bool(data.get("remember_token")))
        if self.remember_token.get():
            self.edge_token.set(data.get("edge_token") or "")

    def _save_config(self) -> None:
        data = {
            "backend_url": self.backend_url.get().strip(),
            "child_python": self.child_python.get().strip(),
            "source_mode": self.source_mode.get(),
            "serial_port": self.serial_port.get().strip(),
            "stream_port": self.stream_port.get().strip(),
            "device_port": self.device_port.get().strip(),
            "sim_fps": self.sim_fps.get().strip(),
            "video_path": self.video_path.get().strip(),
            "remember_token": self.remember_token.get(),
        }
        if self.remember_token.get() and self.edge_token.get().strip():
            data["edge_token"] = self.edge_token.get().strip()
        path = config_path()
        try:
            path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        except OSError as exc:
            self._append_log("console", f"could not save config: {exc}")

    def _sync_mode_state(self) -> None:
        mode = self.source_mode.get()
        video_enabled = mode == SOURCE_SIM_VIDEO
        state = tk.NORMAL if video_enabled else tk.DISABLED
        self.video_entry.configure(state=state)
        self.video_button.configure(state=state)

    def _refresh_ports(self, select_current: bool = False) -> None:
        ports = available_serial_ports()
        self.serial_combo.configure(values=ports)
        if ports and (not self.serial_port.get() or not select_current):
            if self.serial_port.get() not in ports:
                self.serial_port.set(ports[0])
        self._append_log("console", "serial ports: " + (", ".join(ports) if ports else "none detected"))

    def _auto_python(self) -> None:
        modules = ("websockets", "serial") if self.source_mode.get() == SOURCE_REAL_USB else ("websockets", "cv2", "numpy")
        detected = detect_child_python(modules)
        self.child_python.set(detected)
        missing = missing_python_modules(detected, modules)
        if missing:
            self._append_log("console", f"auto Python did not find required modules: {', '.join(missing)}")
        else:
            self._append_log("console", f"using child Python: {detected}")

    def _browse_video(self) -> None:
        path = filedialog.askopenfilename(
            title="Select simulator video",
            filetypes=(("Video files", "*.mp4 *.mov *.avi *.mkv"), ("All files", "*.*")),
        )
        if path:
            self.video_path.set(path)

    def _validate_common(self) -> bool:
        try:
            int(self.stream_port.get())
            int(self.device_port.get())
            fps = float(self.sim_fps.get())
            if fps <= 0:
                raise ValueError
        except ValueError:
            messagebox.showerror(APP_TITLE, "Stream port, device port, and simulator FPS must be valid positive numbers.")
            return False
        if not self.backend_url.get().strip():
            messagebox.showerror(APP_TITLE, "Backend URL is required.")
            return False
        python_exe = self.child_python.get().strip()
        if not python_exe:
            messagebox.showerror(APP_TITLE, "Child Python executable is required.")
            return False
        modules = ("websockets", "serial") if self.source_mode.get() == SOURCE_REAL_USB else ("websockets", "cv2", "numpy")
        missing = missing_python_modules(python_exe, modules)
        if missing:
            messagebox.showerror(
                APP_TITLE,
                "Child Python is missing required modules: " + ", ".join(missing) +
                "\n\nInstall receiver requirements for that Python, or click Auto to select another interpreter.",
            )
            return False
        if not self.edge_token.get().strip():
            if not messagebox.askyesno(APP_TITLE, "No edge token was provided. Local preview may work, but backend forwarding will wait. Continue?"):
                return False
        return True

    def _start(self) -> None:
        if self.bridge_proc and self.bridge_proc.running:
            messagebox.showinfo(APP_TITLE, "Bridge is already running.")
            return
        if not self._validate_common():
            return

        mode = self.source_mode.get()
        if mode == SOURCE_REAL_USB and not self.serial_port.get().strip():
            messagebox.showerror(APP_TITLE, "Select or enter the ESP32 serial port for real USB mode.")
            return
        if mode == SOURCE_SIM_VIDEO and not self.video_path.get().strip():
            messagebox.showerror(APP_TITLE, "Select a video file for simulator video mode.")
            return

        self._save_config()
        self._clear_log()
        bridge_args = [
            "--api-base-url",
            self.backend_url.get().strip(),
            "--stream-port",
            self.stream_port.get().strip(),
            "--device-port",
            self.device_port.get().strip(),
        ]
        token = self.edge_token.get().strip()
        if token:
            bridge_args.extend(["--edge-token", token])
        if mode == SOURCE_REAL_USB:
            bridge_args.extend(["--serial-port", self.serial_port.get().strip()])

        python_exe = self.child_python.get().strip()
        self.bridge_proc = ManagedProcess("bridge", bridge_child_command(bridge_args, python_exe), receiver_dir(), self.output_queue)
        self.bridge_proc.start()

        if mode != SOURCE_REAL_USB:
            sim_args = ["--host", "127.0.0.1", "--port", self.device_port.get().strip(), "--fps", self.sim_fps.get().strip(), "--tone"]
            if mode == SOURCE_SIM_SYNTH:
                sim_args.append("--synthetic")
            elif mode == SOURCE_SIM_VIDEO:
                sim_args.extend(["--video", self.video_path.get().strip(), "--loop-video"])
            self.sim_proc = ManagedProcess("sim", simulator_child_command(sim_args, python_exe), receiver_dir(), self.output_queue)
            self.after(800, self.sim_proc.start)
        else:
            self.sim_proc = None
        self._refresh_process_status()

    def _stop(self) -> None:
        if self.sim_proc is not None:
            self.sim_proc.stop()
            self.sim_proc = None
        if self.bridge_proc is not None:
            self.bridge_proc.stop()
            self.bridge_proc = None
        self._refresh_process_status()

    def _open_url(self, route: str) -> None:
        webbrowser.open(f"http://localhost:{self.stream_port.get().strip()}/{route}")

    def _poll_health(self) -> None:
        port = self.stream_port.get().strip() or DEFAULT_STREAM_PORT
        url = f"http://localhost:{port}/health"
        try:
            with urllib.request.urlopen(url, timeout=0.5) as response:
                data = json.loads(response.read().decode("utf-8"))
            connected = bool(data.get("device_connected"))
            has_frame = bool(data.get("has_frame"))
            fps = data.get("fps_received", "-")
            self.health_status.set(f"Health: connected={connected} frame={has_frame}")
            self.fps_status.set(f"FPS: {fps}")
            self._health_fail_count = 0
        except (OSError, urllib.error.URLError, json.JSONDecodeError):
            self._health_fail_count += 1
            if self._health_fail_count > 2:
                self.health_status.set("Health: unavailable")
                self.fps_status.set("FPS: -")
        self.after(1000, self._poll_health)

    def _refresh_process_status(self) -> None:
        bridge_running = self.bridge_proc.running if self.bridge_proc else False
        sim_running = self.sim_proc.running if self.sim_proc else False
        self.bridge_status.set("Bridge: running" if bridge_running else "Bridge: stopped")
        if self.source_mode.get() == SOURCE_REAL_USB:
            self.sim_status.set("Simulator: n/a")
        else:
            self.sim_status.set("Simulator: running" if sim_running else "Simulator: stopped")

    def _refresh_process_status_loop(self) -> None:
        self._refresh_process_status()
        self.after(500, self._refresh_process_status_loop)

    def _drain_output(self) -> None:
        try:
            while True:
                name, line = self.output_queue.get_nowait()
                self._append_log(name, line)
        except queue.Empty:
            pass
        self.after(200, self._drain_output)

    def _append_log(self, name: str, line: str) -> None:
        stamp = time.strftime("%H:%M:%S")
        self.log_text.insert(tk.END, f"[{stamp}] [{name}] {line}\n")
        self.log_text.see(tk.END)

    def _clear_log(self) -> None:
        self.log_text.delete("1.0", tk.END)

    def _on_close(self) -> None:
        self._save_config()
        self._stop()
        self.destroy()


def run_edge_bridge_child(argv: list[str]) -> None:
    import edge_bridge

    sys.argv = ["edge_bridge.py", *argv]
    asyncio.run(edge_bridge.async_main())


def run_simulate_device_child(argv: list[str]) -> None:
    import simulate_device

    asyncio.run(simulate_device.main(argv))


def main() -> None:
    if len(sys.argv) > 1 and sys.argv[1] == "--run-edge-bridge":
        run_edge_bridge_child(sys.argv[2:])
        return
    if len(sys.argv) > 1 and sys.argv[1] == "--run-simulate-device":
        run_simulate_device_child(sys.argv[2:])
        return
    app = EdgeConsole()
    app.mainloop()


if __name__ == "__main__":
    main()







