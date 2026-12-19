"""SD-Protocol WebSocket host, local Property Inspector HTTP server, and sc-streamdeck process supervisor."""

from __future__ import annotations

import base64
from collections import deque
from dataclasses import dataclass, field
import hashlib
import html
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import json
import mimetypes
import os
import shutil
import socket
import struct
import subprocess
import threading
import time
from typing import Any, Callable
from urllib.parse import parse_qs, quote, urlparse

from loguru import logger as log
from PIL import Image

from .metadata import (
    BundleMetadata,
    UPSTREAM_PLUGIN_UUID,
    UPSTREAM_PROFILE_NAME_MK2,
    detect_device_type,
)

_WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
_MAX_WS_PAYLOAD = 16 * 1024 * 1024  # 16 MiB safety cap


_LOOPBACK_NAMES = frozenset({"127.0.0.1", "localhost"})


def _host_name(host: str) -> str:
    """Host part of a Host header or URL netloc, lower-cased and without the port."""
    host = host.strip().lower()
    if host.startswith("["):
        return host[1:].split("]", 1)[0]
    return host.rsplit(":", 1)[0] if ":" in host else host


def _request_allowed(host: str | None, origin: str | None, inspector_port: int) -> bool:
    """Decide whether a local HTTP or WebSocket request may be served.

    Both servers listen on loopback only, but a web page in the user's browser can
    still reach loopback ports. Two rules keep other sites out:

    * the Host header must be a loopback name (stops DNS rebinding), and
    * a browser Origin, when sent, must be our own inspector page. Clients that
      send no Origin, such as the sc-streamdeck engine, are not browsers.
    """
    if _host_name(host or "") not in _LOOPBACK_NAMES:
        return False
    if origin is None:
        return True
    try:
        parsed = urlparse(origin)
        return (
            parsed.scheme == "http"
            and _host_name(parsed.netloc) in _LOOPBACK_NAMES
            and parsed.port == inspector_port
        )
    except ValueError:
        return False


def _js_json(value: Any) -> str:
    """json.dumps that is safe to place inside an inline <script> block."""
    return json.dumps(value).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise EOFError("socket closed")
        buf.extend(chunk)
    return bytes(buf)


def _unmask(data: bytes, mask: bytes) -> bytes:
    out = bytearray(len(data))
    m0, m1, m2, m3 = mask[0], mask[1], mask[2], mask[3]
    # Fast slice-wise XOR would use numpy, but pure Python loop over 4-byte stride is plenty fast for small JSON/base64.
    for i, b in enumerate(data):
        rem = i & 3
        if rem == 0:
            out[i] = b ^ m0
        elif rem == 1:
            out[i] = b ^ m1
        elif rem == 2:
            out[i] = b ^ m2
        else:
            out[i] = b ^ m3
    return bytes(out)


class _WSConnection:
    """Minimal RFC 6455 server-side WebSocket connection using stdlib sockets."""

    def __init__(self, sock: socket.socket, addr: tuple[str, int]):
        self.sock = sock
        self.addr = addr
        self._send_lock = threading.Lock()
        self._closed = False

    def handshake(self, request_allowed: Callable[[dict[str, str]], bool] | None = None) -> bool:
        self.sock.settimeout(5.0)
        raw = bytearray()
        try:
            while b"\r\n\r\n" not in raw:
                chunk = self.sock.recv(4096)
                if not chunk:
                    return False
                raw.extend(chunk)
                if len(raw) > 32768:
                    return False
        except OSError:
            return False

        header_text = raw.split(b"\r\n\r\n", 1)[0].decode("latin-1", errors="replace")
        headers: dict[str, str] = {}
        for line in header_text.split("\r\n")[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                headers[k.strip().lower()] = v.strip()

        if request_allowed is not None and not request_allowed(headers):
            try:
                self.sock.sendall(b"HTTP/1.1 403 Forbidden\r\nConnection: close\r\n\r\n")
            except OSError:
                pass
            return False

        ws_key = headers.get("sec-websocket-key")
        if not ws_key:
            try:
                self.sock.sendall(b"HTTP/1.1 400 Bad Request\r\nConnection: close\r\n\r\n")
            except OSError:
                pass
            return False

        accept = base64.b64encode(hashlib.sha1((ws_key + _WS_GUID).encode("ascii")).digest()).decode("ascii")
        response = (
            "HTTP/1.1 101 Switching Protocols\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Accept: {accept}\r\n\r\n"
        )
        try:
            self.sock.sendall(response.encode("ascii"))
            self.sock.settimeout(None)
            return True
        except OSError:
            return False

    def send_frame(self, opcode: int, payload: bytes) -> None:
        if self._closed:
            return
        header = bytearray([0x80 | (opcode & 0x0F)])
        length = len(payload)
        if length < 126:
            header.append(length)
        elif length < 65536:
            header.append(126)
            header.extend(struct.pack("!H", length))
        else:
            header.append(127)
            header.extend(struct.pack("!Q", length))
        with self._send_lock:
            if self._closed:
                return
            try:
                self.sock.sendall(bytes(header) + payload)
            except OSError:
                self._closed = True

    def send_text(self, text: str) -> None:
        self.send_frame(0x1, text.encode("utf-8"))

    def send_json(self, obj: dict[str, Any]) -> None:
        self.send_text(json.dumps(obj, separators=(",", ":")))

    def recv_text(self) -> str | None:
        fragments: list[bytes] = []
        message_opcode: int | None = None
        while not self._closed:
            try:
                head = _recv_exact(self.sock, 2)
            except (EOFError, OSError):
                self.close()
                return None

            b0, b1 = head[0], head[1]
            fin = (b0 & 0x80) != 0
            opcode = b0 & 0x0F
            masked = (b1 & 0x80) != 0
            length = b1 & 0x7F

            try:
                if length == 126:
                    length = struct.unpack("!H", _recv_exact(self.sock, 2))[0]
                elif length == 127:
                    length = struct.unpack("!Q", _recv_exact(self.sock, 8))[0]
                if length > _MAX_WS_PAYLOAD:
                    self.close()
                    return None
                mask = _recv_exact(self.sock, 4) if masked else b""
                payload = _recv_exact(self.sock, length) if length else b""
            except (EOFError, OSError):
                self.close()
                return None

            if masked and payload:
                payload = _unmask(payload, mask)

            if opcode == 0x8:  # Close
                try:
                    self.send_frame(0x8, payload[:2])
                except Exception:
                    pass
                self.close()
                return None
            if opcode == 0x9:  # Ping
                self.send_frame(0xA, payload)
                continue
            if opcode == 0xA:  # Pong
                continue

            if opcode in (0x1, 0x2):
                message_opcode = opcode
                fragments = [payload]
            elif opcode == 0x0 and message_opcode is not None:
                fragments.append(payload)
            else:
                continue

            if fin:
                full = b"".join(fragments)
                fragments = []
                message_opcode = None
                return full.decode("utf-8", errors="replace")
        return None

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass


@dataclass
class SlotState:
    context: str
    action_uuid: str
    device_id: str = "sc-ricey-mk2-01"
    controller: str = "Keypad"
    column: int = 0
    row: int = 0
    page_id: str = ""
    settings: dict[str, Any] = field(default_factory=dict)
    state: int = 0
    images: dict[int, Image.Image | None] = field(default_factory=dict)
    default_image: Image.Image | None = None
    titles: dict[int, str | None] = field(default_factory=dict)
    default_title: str | None = None
    on_visual: Callable[[Image.Image | None, str | None, str | None], None] | None = None
    on_settings: Callable[[dict[str, Any]], None] | None = None
    on_evicted: Callable[[], None] | None = None

    def current_image(self) -> Image.Image | None:
        if self.state in self.images:
            return self.images[self.state]
        return self.default_image

    def current_title(self) -> str | None:
        if self.state in self.titles:
            return self.titles[self.state]
        return self.default_title


class StarDeckBridge:
    """Hosts the native Linux sc-streamdeck binary and bridges sd-protocol to StreamController."""

    def __init__(
        self,
        plugin_dir: str,
        get_global_settings: Callable[[], dict[str, Any]],
        save_global_settings: Callable[[dict[str, Any]], None],
        on_switch_page: Callable[..., None] | None = None,
        on_status_change: Callable[[], None] | None = None,
    ):
        self.plugin_dir = plugin_dir
        self.bundle_dir = os.path.join(plugin_dir, "bundle")
        self.binary_path = os.path.join(plugin_dir, "bin", "sc-streamdeck")
        self.metadata = BundleMetadata(self.bundle_dir)

        self._get_global_settings = get_global_settings
        self._save_global_settings = save_global_settings
        self._on_switch_page = on_switch_page
        self._on_status_change = on_status_change

        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._restart_event = threading.Event()

        self._ws_sock: socket.socket | None = None
        self._ws_port: int = 0
        self._http_server: ThreadingHTTPServer | None = None
        self._http_port: int = 0

        self._plugin_ws: _WSConnection | None = None
        self._plugin_registered: bool = False
        self._proc: subprocess.Popen[str] | None = None
        self._inspector_ws: dict[str, list[_WSConnection]] = {}

        self._slots: dict[str, SlotState] = {}
        self._file_image_cache: dict[str, Image.Image] = {}
        self._recent_logs: deque[str] = deque(maxlen=200)

        self._default_device_id: str = "sc-ricey-mk2-01"
        self._device_id: str = self._default_device_id
        self._device_name: str = "Stream Deck MK.2"
        self._device_type: int = 0  # MK.2
        self._device_columns: int = 5
        self._device_rows: int = 3
        self._devices: dict[str, dict[str, Any]] = {}
        self._last_error: str = ""

        self._ws_thread: threading.Thread | None = None
        self._http_thread: threading.Thread | None = None
        self._proc_thread: threading.Thread | None = None

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def start(self) -> None:
        with self._lock:
            if self._ws_thread is not None and self._ws_thread.is_alive():
                return
            self._stop_event.clear()
            self._restart_event.clear()

            # 1. Start WebSocket server on loopback ephemeral port
            srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            srv.bind(("127.0.0.1", 0))
            srv.listen(16)
            srv.settimeout(1.0)
            self._ws_sock = srv
            self._ws_port = int(srv.getsockname()[1])

            self._ws_thread = threading.Thread(
                target=self._ws_accept_loop,
                name="sc-stardeck-ws-server",
                daemon=True,
            )
            self._ws_thread.start()

            # 2. Start local HTTP Property Inspector server on loopback ephemeral port
            self._start_http_server()

            # 3. Start sc-streamdeck subprocess supervisor
            self._proc_thread = threading.Thread(
                target=self._process_supervisor_loop,
                name="sc-stardeck-engine",
                daemon=True,
            )
            self._proc_thread.start()

            log.info(
                f"[SC-RiceyStreamDeck] Bridge started (ws=127.0.0.1:{self._ws_port}, "
                f"inspector=http://127.0.0.1:{self._http_port})"
            )

    def stop(self) -> None:
        self._stop_event.set()
        self._restart_event.set()
        with self._lock:
            ws_sock = self._ws_sock
            self._ws_sock = None
            plugin_ws = self._plugin_ws
            self._plugin_ws = None
            self._plugin_registered = False
            proc = self._proc
            self._proc = None
            http_srv = self._http_server
            self._http_server = None
            inspectors = [conn for conns in self._inspector_ws.values() for conn in conns]
            self._inspector_ws.clear()

        if plugin_ws:
            plugin_ws.close()
        for conn in inspectors:
            conn.close()
        if ws_sock:
            try:
                ws_sock.close()
            except OSError:
                pass
        if http_srv:
            try:
                http_srv.shutdown()
                http_srv.server_close()
            except Exception:
                pass
        self._terminate_proc(proc)

    def restart_engine(self) -> None:
        with self._lock:
            proc = self._proc
        self._restart_event.set()
        self._terminate_proc(proc)

    def _terminate_proc(self, proc: subprocess.Popen[str] | None) -> None:
        if proc is None:
            return
        try:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=2.0)
                except subprocess.TimeoutExpired:
                    proc.kill()
        except Exception:
            pass

    # ------------------------------------------------------------------
    # Status & URLs
    # ------------------------------------------------------------------

    @property
    def is_engine_connected(self) -> bool:
        with self._lock:
            return self._plugin_ws is not None and self._plugin_registered

    @property
    def inspector_base_url(self) -> str:
        return f"http://127.0.0.1:{self._http_port}"

    def inspector_url_for(self, context: str) -> str:
        return f"{self.inspector_base_url}/propertyinspector/inspector.html?context={quote(context, safe='')}"

    def global_inspector_url(self) -> str:
        return f"{self.inspector_base_url}/propertyinspector/inspector.html?context=__global__"

    def status_summary(self) -> str:
        with self._lock:
            if not os.path.isfile(self.binary_path):
                return f"Missing engine binary: {self.binary_path}"
            if self._plugin_ws is not None and self._plugin_registered:
                return f"Engine running ({len(self._slots)} active key(s)) • Inspector :{self._http_port}"
            if self._last_error:
                return f"Engine offline: {self._last_error}"
            return "Starting sc-streamdeck engine…"

    def recent_logs(self) -> list[str]:
        with self._lock:
            return list(self._recent_logs)

    def _push_log(self, line: str) -> None:
        with self._lock:
            self._recent_logs.append(line)

    # ------------------------------------------------------------------
    # Device registration info
    # ------------------------------------------------------------------

    def register_device(
        self, device_id: str, name: str, columns: int, rows: int, dials: int = 0
    ) -> None:
        dev_id = (device_id or "").strip() or self._default_device_id
        cols = max(1, int(columns or 5))
        rws = max(1, int(rows or 3))
        dial_cnt = max(0, int(dials or 0))
        dev_name = (name or "").strip() or "Stream Deck"
        dev_type = detect_device_type(dev_name, cols, rws, dial_cnt)

        info = {
            "id": dev_id,
            "name": dev_name,
            "size": {"columns": cols, "rows": rws},
            "type": dev_type,
        }

        disconnect_placeholder = False
        announce = False
        with self._lock:
            prev = self._devices.get(dev_id)
            changed = (
                prev is None
                or prev["type"] != dev_type
                or prev["size"] != info["size"]
                or prev["name"] != dev_name
            )
            if dev_id != self._default_device_id and self._default_device_id in self._devices:
                self._devices.pop(self._default_device_id, None)
                disconnect_placeholder = True
            self._devices[dev_id] = info
            self._device_id = dev_id
            self._device_name = dev_name
            self._device_columns = cols
            self._device_rows = rws
            self._device_type = dev_type
            announce = changed and self._plugin_ws is not None and self._plugin_registered

        if disconnect_placeholder and self._plugin_ws is not None and self._plugin_registered:
            self._send_to_plugin(
                {"event": "deviceDidDisconnect", "device": self._default_device_id}
            )
        if announce:
            if prev is not None and prev["type"] != dev_type:
                self._send_to_plugin({"event": "deviceDidDisconnect", "device": dev_id})
            self._send_to_plugin(
                {
                    "event": "deviceDidConnect",
                    "device": dev_id,
                    "deviceInfo": {
                        "name": dev_name,
                        "size": {"columns": cols, "rows": rws},
                        "type": dev_type,
                    },
                }
            )
            self.push_global_settings()

    def set_device_geometry(
        self, device_id: str, name: str, columns: int, rows: int, dials: int = 0
    ) -> None:
        self.register_device(device_id, name, columns, rows, dials=dials)

    def _active_devices_list(self) -> list[dict[str, Any]]:
        if self._devices:
            return [dict(d) for d in self._devices.values()]
        return [
            {
                "id": self._device_id,
                "name": self._device_name,
                "size": {
                    "columns": self._device_columns,
                    "rows": self._device_rows,
                },
                "type": self._device_type,
            }
        ]

    def _registration_info(self) -> dict[str, Any]:
        with self._lock:
            version = str(self.metadata.manifest.get("Version") or "1.0.1.0")
            return {
                "application": {
                    "font": "sans-serif",
                    "language": "en",
                    "platform": "linux",
                    "platformVersion": "1.0",
                    "version": "7.1.0",
                },
                "plugin": {
                    "uuid": UPSTREAM_PLUGIN_UUID,
                    "version": version,
                },
                "devicePixelRatio": 2,
                "colors": {
                    "buttonPressedBackgroundColor": "#303030",
                    "buttonPressedBorderColor": "#646464",
                    "buttonPressedTextColor": "#969696",
                    "disabledColor": "#f7821b",
                    "highlightColor": "#0078ff",
                    "mouseDownColor": "#286290",
                },
                "devices": self._active_devices_list(),
            }

    def _effective_global_settings(self) -> dict[str, Any]:
        raw = dict(self._get_global_settings() or {})
        # Remove bridge-only keys before handing to sc-streamdeck (unknown keys are harmless,
        # but keeping it clean avoids complaints in logs).
        cleaned = {k: v for k, v in raw.items() if not k.startswith("_sc_ricey_")}
        # Mark our attached devices as already having their profiles installed so sc-streamdeck
        # doesn't hold auto-switching for the 15s install settle timer.
        installed = list(cleaned.get("installed_decks") or [])
        with self._lock:
            known_ids = list(self._devices.keys()) or [self._device_id]
        for dev_id in known_ids:
            if dev_id not in installed:
                installed.append(dev_id)
        cleaned["installed_decks"] = installed
        cleaned.setdefault("auto_profile_switch_prompted", True)
        return cleaned

    def push_global_settings(self) -> None:
        payload = {"settings": self._effective_global_settings()}
        msg = {"event": "didReceiveGlobalSettings", "payload": payload}
        self._send_to_plugin(msg)
        self._send_to_all_inspectors(msg)

    # ------------------------------------------------------------------
    # ActionCore slot API
    # ------------------------------------------------------------------

    def register_slot(
        self,
        context: str,
        action_uuid: str,
        column: int,
        row: int,
        settings: dict[str, Any],
        on_visual: Callable[[Image.Image | None, str | None, str | None], None],
        on_settings: Callable[[dict[str, Any]], None],
        controller: str = "Keypad",
        page_id: str = "",
        on_evicted: Callable[[], None] | None = None,
        device_id: str | None = None,
    ) -> None:
        with self._lock:
            resolved_dev_id = (device_id or "").strip() or self._device_id
        slot = SlotState(
            context=context,
            action_uuid=action_uuid,
            device_id=resolved_dev_id,
            controller=controller,
            column=column,
            row=row,
            page_id=page_id,
            settings=dict(settings),
            on_visual=on_visual,
            on_settings=on_settings,
            on_evicted=on_evicted,
        )
        # Load default manifest image immediately so key isn't blank while engine starts
        default_path = self.metadata.default_state_image_path(action_uuid, 0)
        if default_path:
            slot.default_image = self._load_file_image(default_path)

        evicted: list[SlotState] = []
        with self._lock:
            # Evict stale slots on the same device from other pages (StreamController caches hidden pages)
            # or at the same coordinate.
            for old_ctx in list(self._slots.keys()):
                if old_ctx == context:
                    continue
                old = self._slots[old_ctx]
                if old.device_id != resolved_dev_id:
                    continue
                same_coord = (
                    old.controller == controller
                    and old.column == column
                    and old.row == row
                )
                different_page = bool(page_id) and bool(old.page_id) and old.page_id != page_id
                if same_coord or different_page:
                    evicted.append(self._slots.pop(old_ctx))
            self._slots[context] = slot
            send_now = self._plugin_ws is not None and self._plugin_registered

        for old in evicted:
            if old.on_evicted is not None:
                try:
                    old.on_evicted()
                except Exception:
                    pass
            if send_now:
                self._send_to_plugin(self._action_event("willDisappear", old))

        if slot.default_image is not None:
            self._notify_slot_visual(slot, flash=None)

        if send_now:
            self._send_will_appear(slot)

    def unregister_slot(self, context: str) -> None:
        with self._lock:
            slot = self._slots.pop(context, None)
            send_now = self._plugin_ws is not None and self._plugin_registered
        if slot is not None and send_now:
            self._send_to_plugin(self._action_event("willDisappear", slot))

    def update_slot_settings(self, context: str, settings: dict[str, Any]) -> None:
        with self._lock:
            slot = self._slots.get(context)
            if slot is None:
                return
            slot.settings = dict(settings)
            send_now = self._plugin_ws is not None and self._plugin_registered
        if send_now:
            ev = self._action_event("didReceiveSettings", slot)
            self._send_to_plugin(ev)
            self._send_to_inspector(context, ev)

    def send_key_down(self, context: str) -> None:
        with self._lock:
            slot = self._slots.get(context)
            if slot is None:
                return
            ev = self._action_event(
                "keyDown",
                slot,
                extra={"isInMultiAction": False, "state": slot.state},
            )
        self._send_to_plugin(ev)

    def send_key_up(self, context: str) -> None:
        with self._lock:
            slot = self._slots.get(context)
            if slot is None:
                return
            ev = self._action_event(
                "keyUp",
                slot,
                extra={"isInMultiAction": False, "state": slot.state},
            )
        self._send_to_plugin(ev)

    def send_dial_rotate(self, context: str, ticks: int, pressed: bool = False) -> None:
        with self._lock:
            slot = self._slots.get(context)
            if slot is None:
                return
            ev = self._action_event(
                "dialRotate",
                slot,
                extra={"ticks": int(ticks), "pressed": bool(pressed)},
            )
        self._send_to_plugin(ev)

    def send_dial_down(self, context: str) -> None:
        with self._lock:
            slot = self._slots.get(context)
            if slot is None:
                return
            ev = self._action_event("dialDown", slot)
        self._send_to_plugin(ev)

    def send_dial_up(self, context: str) -> None:
        with self._lock:
            slot = self._slots.get(context)
            if slot is None:
                return
            ev = self._action_event("dialUp", slot)
        self._send_to_plugin(ev)

    def send_touch_tap(self, context: str, hold: bool = False, tap_pos: tuple[int, int] = (100, 50)) -> None:
        with self._lock:
            slot = self._slots.get(context)
            if slot is None:
                return
            ev = self._action_event(
                "touchTap",
                slot,
                extra={"hold": bool(hold), "tapPos": [int(tap_pos[0]), int(tap_pos[1])]},
            )
        self._send_to_plugin(ev)

    def get_slot_snapshot(self, context: str) -> tuple[Image.Image | None, str | None]:
        with self._lock:
            slot = self._slots.get(context)
            if slot is None:
                return None, None
            return slot.current_image(), slot.current_title()

    def _action_event(
        self,
        event_name: str,
        slot: SlotState,
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "controller": slot.controller,
            "coordinates": {"column": slot.column, "row": slot.row},
            "isInMultiAction": False,
            "settings": slot.settings,
            "state": slot.state,
        }
        if extra:
            payload.update(extra)
        return {
            "event": event_name,
            "action": slot.action_uuid,
            "context": slot.context,
            "device": slot.device_id,
            "payload": payload,
        }

    def _send_will_appear(self, slot: SlotState) -> None:
        self._send_to_plugin(self._action_event("willAppear", slot))

    # ------------------------------------------------------------------
    # Subprocess supervisor
    # ------------------------------------------------------------------

    def _build_engine_command(self) -> tuple[list[str], dict[str, str]]:
        info_json = json.dumps(self._registration_info(), separators=(",", ":"))
        raw_globals = self._get_global_settings() or {}
        game_dir = str(raw_globals.get("_sc_ricey_game_dir") or "").strip()
        log_level = str(raw_globals.get("log_level") or "info").strip()

        engine_args = [
            self.binary_path,
            "-port",
            str(self._ws_port),
            "-pluginUUID",
            UPSTREAM_PLUGIN_UUID,
            "-registerEvent",
            "registerPlugin",
            "-info",
            info_json,
        ]

        env = os.environ.copy()
        env["SC_STREAMDECK_PLUGIN_DIR"] = self.bundle_dir
        env["SC_STREAMDECK_LOG"] = log_level
        if game_dir:
            env["SC_GAME_DIR"] = game_dir

        in_flatpak = os.path.exists("/.flatpak-info")
        flatpak_spawn = shutil.which("flatpak-spawn") if in_flatpak else None
        if in_flatpak and flatpak_spawn:
            cmd = [
                flatpak_spawn,
                "--host",
                "--watch-bus",
                f"--directory={self.plugin_dir}",
                f"--env=SC_STREAMDECK_PLUGIN_DIR={self.bundle_dir}",
                f"--env=SC_STREAMDECK_LOG={log_level}",
            ]
            if game_dir:
                cmd.append(f"--env=SC_GAME_DIR={game_dir}")
            cmd.append("--")
            cmd.extend(engine_args)
            return cmd, env
        return engine_args, env

    def _process_supervisor_loop(self) -> None:
        backoff = 1.0
        while not self._stop_event.is_set():
            self._restart_event.clear()
            if not os.path.isfile(self.binary_path):
                msg = f"Binary not found at {self.binary_path}; run build.sh first."
                with self._lock:
                    self._last_error = msg
                log.warning(f"[SC-RiceyStreamDeck] {msg}")
                self._notify_status()
                self._stop_event.wait(5.0)
                continue

            cmd, env = self._build_engine_command()
            log.info(f"[SC-RiceyStreamDeck] Launching sc-streamdeck engine (port {self._ws_port})")
            proc: subprocess.Popen[str] | None = None
            try:
                proc = subprocess.Popen(
                    cmd,
                    cwd=self.plugin_dir,
                    env=env,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE,
                    text=True,
                )
                with self._lock:
                    self._proc = proc
                    self._last_error = ""
                self._notify_status()

                if proc.stderr is not None:
                    for raw_line in proc.stderr:
                        line = raw_line.rstrip()
                        if line:
                            self._push_log(f"[stderr] {line}")
                            log.debug(f"[sc-streamdeck] {line}")

                rc = proc.wait()
                if not self._stop_event.is_set() and not self._restart_event.is_set():
                    with self._lock:
                        self._last_error = f"exited with code {rc}"
                    log.warning(f"[SC-RiceyStreamDeck] sc-streamdeck exited with code {rc}")
                    self._notify_status()
            except Exception as exc:
                with self._lock:
                    self._last_error = str(exc)
                log.error(f"[SC-RiceyStreamDeck] Failed to launch sc-streamdeck: {exc}")
                self._notify_status()
            finally:
                with self._lock:
                    if self._proc is proc:
                        self._proc = None

            if self._stop_event.is_set():
                break
            if self._restart_event.is_set():
                backoff = 1.0
                continue
            self._stop_event.wait(backoff)
            backoff = min(10.0, backoff * 1.5)

    # ------------------------------------------------------------------
    # WebSocket server & message router
    # ------------------------------------------------------------------

    def _ws_accept_loop(self) -> None:
        while not self._stop_event.is_set():
            with self._lock:
                srv = self._ws_sock
            if srv is None:
                break
            try:
                client_sock, addr = srv.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            threading.Thread(
                target=self._handle_ws_client,
                args=(client_sock, addr),
                name="sc-stardeck-ws-client",
                daemon=True,
            ).start()

    def _handle_ws_client(self, client_sock: socket.socket, addr: tuple[str, int]) -> None:
        conn = _WSConnection(client_sock, addr)
        if not conn.handshake(
            lambda h: _request_allowed(h.get("host"), h.get("origin"), self._http_port)
        ):
            conn.close()
            return

        role: str | None = None
        inspector_context: str | None = None
        try:
            while not self._stop_event.is_set():
                text = conn.recv_text()
                if text is None:
                    break
                try:
                    msg = json.loads(text)
                except ValueError:
                    continue
                if not isinstance(msg, dict):
                    continue

                event = msg.get("event")
                if role is None:
                    if event == "registerPlugin":
                        role = "plugin"
                        self._on_plugin_registered(conn)
                        continue
                    if event == "registerPropertyInspector":
                        role = "inspector"
                        inspector_context = str(msg.get("uuid") or "")
                        self._on_inspector_connected(inspector_context, conn)
                        continue
                    # Ignore anything before registration
                    continue

                if role == "plugin":
                    self._handle_plugin_message(msg)
                elif role == "inspector" and inspector_context is not None:
                    self._handle_inspector_message(inspector_context, conn, msg)
        finally:
            conn.close()
            if role == "plugin":
                with self._lock:
                    if self._plugin_ws is conn:
                        self._plugin_ws = None
                        self._plugin_registered = False
                log.info("[SC-RiceyStreamDeck] sc-streamdeck WebSocket disconnected")
                self._notify_status()
            elif role == "inspector" and inspector_context is not None:
                self._on_inspector_disconnected(inspector_context, conn)

    def _on_plugin_registered(self, conn: _WSConnection) -> None:
        with self._lock:
            old = self._plugin_ws
            self._plugin_ws = conn
            self._plugin_registered = True
            slots = list(self._slots.values())
            devices = self._active_devices_list()
        if old is not None and old is not conn:
            old.close()

        log.info(f"[SC-RiceyStreamDeck] sc-streamdeck registered ({len(slots)} active slot(s))")
        for dev in devices:
            conn.send_json(
                {
                    "event": "deviceDidConnect",
                    "device": dev["id"],
                    "deviceInfo": {
                        "name": dev["name"],
                        "size": dev["size"],
                        "type": dev["type"],
                    },
                }
            )
        conn.send_json(
            {
                "event": "didReceiveGlobalSettings",
                "payload": {"settings": self._effective_global_settings()},
            }
        )
        for slot in slots:
            conn.send_json(self._action_event("willAppear", slot))
        self._notify_status()

    def _on_inspector_connected(self, context: str, conn: _WSConnection) -> None:
        with self._lock:
            self._inspector_ws.setdefault(context, []).append(conn)
            slot = self._slots.get(context)
            dev_id = self._device_id
        if slot is not None:
            self._send_to_plugin(
                {
                    "event": "propertyInspectorDidAppear",
                    "action": slot.action_uuid,
                    "context": context,
                    "device": dev_id,
                }
            )

    def _on_inspector_disconnected(self, context: str, conn: _WSConnection) -> None:
        notify = False
        with self._lock:
            conns = self._inspector_ws.get(context)
            if conns and conn in conns:
                conns.remove(conn)
                if not conns:
                    self._inspector_ws.pop(context, None)
                    notify = True
            slot = self._slots.get(context)
            dev_id = self._device_id
        if notify and slot is not None:
            self._send_to_plugin(
                {
                    "event": "propertyInspectorDidDisappear",
                    "action": slot.action_uuid,
                    "context": context,
                    "device": dev_id,
                }
            )

    def _send_to_plugin(self, msg: dict[str, Any]) -> None:
        with self._lock:
            conn = self._plugin_ws if self._plugin_registered else None
        if conn is not None:
            conn.send_json(msg)

    def _send_to_inspector(self, context: str, msg: dict[str, Any]) -> None:
        with self._lock:
            conns = list(self._inspector_ws.get(context, ()))
        for conn in conns:
            conn.send_json(msg)

    def _send_to_all_inspectors(self, msg: dict[str, Any]) -> None:
        with self._lock:
            conns = [c for lst in self._inspector_ws.values() for c in lst]
        for conn in conns:
            conn.send_json(msg)

    # ------------------------------------------------------------------
    # Outbound messages from sc-streamdeck -> StreamController
    # ------------------------------------------------------------------

    def _handle_plugin_message(self, msg: dict[str, Any]) -> None:
        event = str(msg.get("event") or "")
        context = str(msg.get("context") or "")
        payload = msg.get("payload") if isinstance(msg.get("payload"), dict) else {}

        if event == "setImage":
            self._handle_set_image(context, payload)
        elif event == "setFeedback":
            raw_img = payload.get("instrument")
            if raw_img:
                self._handle_set_image(context, {"image": raw_img})
        elif event == "setTitle":
            self._handle_set_title(context, payload)
        elif event == "setState":
            self._handle_set_state(context, payload)
        elif event in ("showOk", "showAlert"):
            with self._lock:
                slot = self._slots.get(context)
            if slot is not None:
                self._notify_slot_visual(slot, flash="ok" if event == "showOk" else "alert")
        elif event == "setSettings":
            with self._lock:
                slot = self._slots.get(context)
                if slot is None:
                    return
                slot.settings = dict(payload)
                cb = slot.on_settings
                ev = self._action_event("didReceiveSettings", slot)
            if cb is not None:
                try:
                    cb(dict(payload))
                except Exception as exc:
                    log.debug(f"[SC-RiceyStreamDeck] on_settings error: {exc}")
            self._send_to_inspector(context, ev)
        elif event == "getGlobalSettings":
            self._send_to_plugin(
                {
                    "event": "didReceiveGlobalSettings",
                    "payload": {"settings": self._effective_global_settings()},
                }
            )
        elif event == "setGlobalSettings":
            merged = dict(self._get_global_settings() or {})
            merged.update(payload)
            self._save_global_settings(merged)
            self._send_to_all_inspectors(
                {
                    "event": "didReceiveGlobalSettings",
                    "payload": {"settings": self._effective_global_settings()},
                }
            )
        elif event == "sendToPropertyInspector":
            self._send_to_inspector(
                context,
                {
                    "event": "sendToPropertyInspector",
                    "action": msg.get("action", ""),
                    "context": context,
                    "payload": payload,
                },
            )
        elif event == "switchToProfile":
            profile_name = str(payload.get("profile") or "").removeprefix("profiles/")
            page_index = int(payload.get("page") or 0)
            device_id = str(msg.get("device") or "")
            log.info(
                f"[SC-RiceyStreamDeck] Engine requested switchToProfile: "
                f"{profile_name} page={page_index} device={device_id or '*'}"
            )
            if self._on_switch_page is not None:
                try:
                    try:
                        self._on_switch_page(profile_name, page_index, device_id)
                    except TypeError:
                        self._on_switch_page(profile_name, page_index)
                except Exception as exc:
                    log.warning(f"[SC-RiceyStreamDeck] Page switch failed: {exc}")
        elif event == "logMessage":
            line = str(payload.get("message") or "").strip()
            if line:
                self._push_log(line)
                log.info(f"[sc-streamdeck] {line}")

    # ------------------------------------------------------------------
    # Messages from browser Property Inspector -> engine & StreamController
    # ------------------------------------------------------------------

    def _handle_inspector_message(
        self, context: str, conn: _WSConnection, msg: dict[str, Any]
    ) -> None:
        event = str(msg.get("event") or "")
        payload = msg.get("payload") if isinstance(msg.get("payload"), dict) else {}

        if event == "getSettings":
            with self._lock:
                slot = self._slots.get(context)
            if slot is not None:
                conn.send_json(self._action_event("didReceiveSettings", slot))
        elif event == "setSettings":
            with self._lock:
                slot = self._slots.get(context)
                if slot is None:
                    return
                slot.settings = dict(payload)
                cb = slot.on_settings
                ev = self._action_event("didReceiveSettings", slot)
            if cb is not None:
                try:
                    cb(dict(payload))
                except Exception as exc:
                    log.debug(f"[SC-RiceyStreamDeck] Inspector save settings error: {exc}")
            self._send_to_plugin(ev)
        elif event == "getGlobalSettings":
            conn.send_json(
                {
                    "event": "didReceiveGlobalSettings",
                    "payload": {"settings": self._effective_global_settings()},
                }
            )
        elif event == "setGlobalSettings":
            merged = dict(self._get_global_settings() or {})
            merged.update(payload)
            self._save_global_settings(merged)
            self.push_global_settings()
        elif event == "sendToPlugin":
            with self._lock:
                slot = self._slots.get(context)
                action_uuid = slot.action_uuid if slot is not None else f"{UPSTREAM_PLUGIN_UUID}.status"
            self._send_to_plugin(
                {
                    "event": "sendToPlugin",
                    "action": action_uuid,
                    "context": context,
                    "payload": payload,
                }
            )

    # ------------------------------------------------------------------
    # Image decoding & slot updates
    # ------------------------------------------------------------------

    def _decode_image(self, src: Any) -> Image.Image | None:
        if not src or not isinstance(src, str):
            return None
        if src.startswith("data:image/png;base64,"):
            b64 = src.split(",", 1)[1]
            try:
                raw = base64.b64decode(b64)
                with Image.open(BytesIO(raw)) as im:
                    return im.convert("RGBA")
            except Exception as exc:
                log.debug(f"[SC-RiceyStreamDeck] Failed to decode PNG data URI: {exc}")
                return None
        if src.startswith("data:"):
            return None
        path = self.metadata.resolve_image_path(src)
        if path:
            return self._load_file_image(path)
        return None

    def _load_file_image(self, path: str) -> Image.Image | None:
        with self._lock:
            cached = self._file_image_cache.get(path)
        if cached is not None:
            return cached
        try:
            with Image.open(path) as im:
                rgba = im.convert("RGBA")
            with self._lock:
                self._file_image_cache[path] = rgba
            return rgba
        except Exception as exc:
            log.debug(f"[SC-RiceyStreamDeck] Failed to load bundle image {path}: {exc}")
            return None

    def _handle_set_image(self, context: str, payload: dict[str, Any]) -> None:
        raw_img = payload.get("image")
        img = self._decode_image(raw_img) if raw_img else None
        state_val = payload.get("state")

        with self._lock:
            slot = self._slots.get(context)
            if slot is None:
                return
            if state_val is None:
                if img is None:
                    slot.images.clear()
                    default_path = self.metadata.default_state_image_path(slot.action_uuid, slot.state)
                    slot.default_image = self._load_file_image(default_path) if default_path else None
                else:
                    slot.default_image = img
                    slot.images.clear()
            else:
                st = int(state_val)
                if img is None:
                    slot.images.pop(st, None)
                else:
                    slot.images[st] = img

        self._notify_slot_visual(slot, flash=None)

    def _handle_set_title(self, context: str, payload: dict[str, Any]) -> None:
        title = payload.get("title")
        title_str = str(title) if title is not None else None
        state_val = payload.get("state")

        with self._lock:
            slot = self._slots.get(context)
            if slot is None:
                return
            if state_val is None:
                slot.default_title = title_str
                slot.titles.clear()
            else:
                st = int(state_val)
                if title_str is None:
                    slot.titles.pop(st, None)
                else:
                    slot.titles[st] = title_str

        self._notify_slot_visual(slot, flash=None)

    def _handle_set_state(self, context: str, payload: dict[str, Any]) -> None:
        st = int(payload.get("state") or 0)
        with self._lock:
            slot = self._slots.get(context)
            if slot is None:
                return
            slot.state = st
            if st not in slot.images and slot.default_image is None:
                default_path = self.metadata.default_state_image_path(slot.action_uuid, st)
                if default_path:
                    slot.default_image = self._load_file_image(default_path)

        self._notify_slot_visual(slot, flash=None)

    def _notify_slot_visual(self, slot: SlotState, flash: str | None) -> None:
        cb = slot.on_visual
        if cb is None:
            return
        try:
            cb(slot.current_image(), slot.current_title(), flash)
        except Exception as exc:
            log.debug(f"[SC-RiceyStreamDeck] Slot visual callback error: {exc}")

    def _notify_status(self) -> None:
        cb = self._on_status_change
        if cb is not None:
            try:
                cb()
            except Exception:
                pass

    # ------------------------------------------------------------------
    # Local HTTP server for CIG's Property Inspector (pi.html)
    # ------------------------------------------------------------------

    def _start_http_server(self) -> None:
        bridge = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                pass

            def do_GET(self) -> None:  # noqa: N802
                if not _request_allowed(
                    self.headers.get("Host"), self.headers.get("Origin"), bridge._http_port
                ):
                    self._send_bytes(HTTPStatus.FORBIDDEN, "text/plain; charset=utf-8", b"Forbidden")
                    return
                parsed = urlparse(self.path)
                rel = parsed.path

                if rel in ("/", "/index.html"):
                    self._serve_index()
                    return
                if rel == "/propertyinspector/inspector.html":
                    qs = parse_qs(parsed.query)
                    ctx = (qs.get("context") or ["__global__"])[0]
                    self._serve_inspector(ctx)
                    return

                self._serve_bundle_file(rel)

            def _send_bytes(self, status: int, content_type: str, data: bytes) -> None:
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Referrer-Policy", "no-referrer")
                self.end_headers()
                self.wfile.write(data)

            def _serve_index(self) -> None:
                with bridge._lock:
                    slots = sorted(
                        bridge._slots.values(),
                        key=lambda s: (s.row, s.column, s.context),
                    )
                    status = bridge.status_summary()

                rows_html = []
                for s in slots:
                    meta = bridge.metadata.actions_by_uuid.get(s.action_uuid, {})
                    name = html.escape(str(meta.get("Name", s.action_uuid.split(".")[-1])))
                    ctx_q = quote(s.context, safe="")
                    rows_html.append(
                        f'<li><a href="/propertyinspector/inspector.html?context={ctx_q}">'
                        f"Key ({s.column},{s.row}) — {name}</a></li>"
                    )
                if not rows_html:
                    rows_html.append("<li class='muted'>No active SC-RiceyStreamDeck keys on the current page.</li>")

                status = html.escape(status)
                page = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>SC-RiceyStreamDeck Inspector</title>
<style>
  body {{ background:#1a1e24; color:#e5ecf4; font:14px/1.6 system-ui,sans-serif; max-width:680px; margin:28px auto; padding:0 16px; }}
  h1 {{ font-size:20px; margin-bottom:4px; color:#38bdf8; }}
  .status {{ background:#11161d; border:1px solid #2b3544; border-radius:8px; padding:10px 14px; margin:14px 0; }}
  ul {{ list-style:none; padding:0; }}
  li {{ margin:8px 0; }}
  a {{ color:#7dd3fc; text-decoration:none; }}
  a:hover {{ text-decoration:underline; }}
  .btn {{ display:inline-block; background:#0284c7; color:#fff; padding:8px 14px; border-radius:6px; font-weight:600; }}
  .btn:hover {{ background:#0369a1; text-decoration:none; }}
  .muted {{ color:#8b9bb0; }}
</style></head><body>
  <h1>SC-RiceyStreamDeck — Web Inspector</h1>
  <div class="status">{status}</div>
  <p><a class="btn" href="/propertyinspector/inspector.html?context=__global__">Open Global Plugin Settings</a></p>
  <h2>Active Keys on Current Deck Page</h2>
  <ul>{"".join(rows_html)}</ul>
</body></html>"""
                self._send_bytes(HTTPStatus.OK, "text/html; charset=utf-8", page.encode("utf-8"))

            def _serve_inspector(self, ctx: str) -> None:
                pi_path = os.path.join(bridge.bundle_dir, "propertyinspector", "pi.html")
                if not os.path.isfile(pi_path):
                    self._send_bytes(
                        HTTPStatus.NOT_FOUND,
                        "text/plain; charset=utf-8",
                        b"pi.html not found in staged bundle; run build.sh first.",
                    )
                    return

                with open(pi_path, "r", encoding="utf-8") as fh:
                    pi_html = fh.read()

                is_global = ctx == "__global__"
                with bridge._lock:
                    slot = None if is_global else bridge._slots.get(ctx)
                    info = bridge._registration_info()

                if slot is not None:
                    action_uuid = slot.action_uuid
                    meta = bridge.metadata.actions_by_uuid.get(action_uuid, {})
                    title_label = f"Key ({slot.column},{slot.row}) — {meta.get('Name', action_uuid)}"
                    action_info = {
                        "action": action_uuid,
                        "context": ctx,
                        "device": slot.device_id,
                        "payload": {
                            "controller": slot.controller,
                            "coordinates": {"column": slot.column, "row": slot.row},
                            "isInMultiAction": False,
                            "settings": slot.settings,
                        },
                    }
                else:
                    is_global = True
                    ctx = "__global__"
                    title_label = "Global Plugin Settings"
                    action_info = {
                        "action": f"{UPSTREAM_PLUGIN_UUID}.status",
                        "context": "__global__",
                        "device": bridge._device_id,
                        "payload": {
                            "controller": "Keypad",
                            "coordinates": {"column": 0, "row": 0},
                            "isInMultiAction": False,
                            "settings": {},
                        },
                    }

                banner = (
                    '<div style="background:#0f172a;border-bottom:1px solid #1e3a5f;'
                    'padding:8px 12px;margin:-12px -16px 12px;display:flex;'
                    'justify-content:space-between;align-items:center;font-size:12px;">'
                    f'<strong style="color:#38bdf8;">SC-RiceyStreamDeck • {html.escape(title_label)}</strong>'
                    '<a href="/" style="color:#94a3b8;text-decoration:none;">All Keys</a>'
                    "</div>"
                )
                boot_js = (
                    "<script>\n"
                    "window.addEventListener('DOMContentLoaded', function() {\n"
                    f"  const port = {bridge._ws_port};\n"
                    f"  const uuid = {_js_json(ctx)};\n"
                    f"  const info = {_js_json(json.dumps(info))};\n"
                    f"  const actionInfo = {_js_json(json.dumps(action_info))};\n"
                    "  if (typeof connectElgatoStreamDeckSocket === 'function') {\n"
                    "    connectElgatoStreamDeckSocket(port, uuid, 'registerPropertyInspector', info, actionInfo);\n"
                    "  }\n"
                    + (
                        "  document.querySelectorAll('details').forEach(d => { d.open = true; });\n"
                        if is_global
                        else ""
                    )
                    + "});\n</script>\n"
                )

                pi_html = pi_html.replace("<body>", f"<body>\n{banner}", 1)
                pi_html = pi_html.replace("</body>", f"{boot_js}</body>", 1)
                self._send_bytes(HTTPStatus.OK, "text/html; charset=utf-8", pi_html.encode("utf-8"))

            def _serve_bundle_file(self, rel: str) -> None:
                clean = rel.lstrip("/")
                bundle_real = os.path.realpath(bridge.bundle_dir)
                target = os.path.realpath(os.path.join(bundle_real, clean))
                if not target.startswith(bundle_real + os.sep) or not os.path.isfile(target):
                    self._send_bytes(HTTPStatus.NOT_FOUND, "text/plain", b"Not Found")
                    return
                ctype, _ = mimetypes.guess_type(target)
                if not ctype:
                    ctype = "application/octet-stream"
                with open(target, "rb") as fh:
                    data = fh.read()
                self._send_bytes(HTTPStatus.OK, ctype, data)

        self._http_server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._http_port = int(self._http_server.server_address[1])
        self._http_thread = threading.Thread(
            target=self._http_server.serve_forever,
            name="sc-stardeck-http-inspector",
            daemon=True,
        )
        self._http_thread.start()
