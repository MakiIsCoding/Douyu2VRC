# -*- coding: utf-8 -*-
"""
浏览器登录状态获取与持久化（仅使用正规/公开接口，不绕过系统权限）：
  1. 推荐：一键启动本机 Edge/Chrome 独立登录窗口，通过官方 DevTools Protocol (CDP)
     读取用户登录后的 douyu.com Cookie（含 HttpOnly 的 acf_auth / acf_uid）。
  2. 自动读取：支持直接读取 Firefox cookies.sqlite，或未启用 App-Bound 加密的 Chromium v10 Cookie。
  3. 手动粘贴：支持从浏览器 F12 复制 Cookie 字符串直接导入。
"""
import base64
import ctypes
import ctypes.wintypes
import glob
import json
import os
import shutil
import socket
import sqlite3
import struct
import subprocess
import tempfile
import threading
import time
import urllib.request

from douyu_api import dict_to_cookie_header, parse_cookie_header


DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
COOKIE_FILE = os.path.join(DATA_DIR, "cookies.json")
BROWSER_PROFILE_DIR = os.path.join(DATA_DIR, "browser_profile")


def _ensure_data_dir():
    os.makedirs(DATA_DIR, exist_ok=True)


def load_saved_cookie():
    try:
        if os.path.isfile(COOKIE_FILE):
            with open(COOKIE_FILE, "r", encoding="utf-8") as f:
                obj = json.load(f)
            return obj.get("cookie", ""), obj.get("source", "")
    except Exception:
        pass
    return "", ""


def save_cookie(cookie_str, source="manual"):
    _ensure_data_dir()
    with open(COOKIE_FILE, "w", encoding="utf-8") as f:
        json.dump(
            {
                "cookie": cookie_str.strip(),
                "source": source,
                "updated_at": int(time.time()),
            },
            f,
            ensure_ascii=False,
            indent=2,
        )


def clear_saved_cookie():
    if os.path.isfile(COOKIE_FILE):
        try:
            os.remove(COOKIE_FILE)
        except Exception:
            pass


def find_chromium_browser():
    """查找本机已安装的 Edge / Chrome / Brave / Vivaldi 浏览器可执行文件路径。"""
    candidates = [
        ("Microsoft Edge", r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
        ("Microsoft Edge", r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
        ("Google Chrome", r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
        ("Google Chrome", r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
        ("Google Chrome", os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe")),
        ("Brave", r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe"),
        ("Brave", os.path.expandvars(r"%LOCALAPPDATA%\BraveSoftware\Brave-Browser\Application\brave.exe")),
        ("Vivaldi", os.path.expandvars(r"%LOCALAPPDATA%\Vivaldi\Application\vivaldi.exe")),
    ]
    for name, path in candidates:
        if path and os.path.isfile(path):
            return name, path
    return None, None


# --------------------------------------------------------------------------- #
# 方式 1：官方 CDP 独立登录窗口（Edge / Chrome）
# --------------------------------------------------------------------------- #
class _SimpleWSClient:
    """极简 RFC6455 明文 WebSocket 客户端（仅用于本机 127.0.0.1 CDP）。"""

    def __init__(self, ws_url, timeout=8):
        # ws://127.0.0.1:9222/devtools/page/xxx
        assert ws_url.startswith("ws://")
        rest = ws_url[5:]
        host_port, path = rest.split("/", 1)
        path = "/" + path
        if ":" in host_port:
            host, port = host_port.split(":", 1)
            port = int(port)
        else:
            host, port = host_port, 80
        self.sock = socket.create_connection((host, port), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        req = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host}:{port}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n"
        )
        self.sock.sendall(req.encode("ascii"))
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise ConnectionError("CDP WebSocket 握手失败")
            buf += chunk
        if b"101" not in buf.split(b"\r\n", 1)[0]:
            raise ConnectionError("CDP WebSocket 未返回 101")
        self._leftover = buf.split(b"\r\n\r\n", 1)[1]

    def _recv_exact(self, n):
        out = bytearray()
        if self._leftover:
            take = min(n, len(self._leftover))
            out += self._leftover[:take]
            self._leftover = self._leftover[take:]
        while len(out) < n:
            chunk = self.sock.recv(n - len(out))
            if not chunk:
                raise EOFError("CDP 连接已关闭")
            out += chunk
        return bytes(out)

    def send_text(self, text):
        payload = text.encode("utf-8")
        mask = os.urandom(4)
        n = len(payload)
        hdr = bytearray([0x81])
        if n < 126:
            hdr.append(0x80 | n)
        elif n < 65536:
            hdr += bytes([0x80 | 126]) + struct.pack("!H", n)
        else:
            hdr += bytes([0x80 | 127]) + struct.pack("!Q", n)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self.sock.sendall(bytes(hdr) + mask + masked)

    def recv_text(self):
        while True:
            b1, b2 = self._recv_exact(2)
            opcode = b1 & 0x0F
            masked = bool(b2 & 0x80)
            n = b2 & 0x7F
            if n == 126:
                n = struct.unpack("!H", self._recv_exact(2))[0]
            elif n == 127:
                n = struct.unpack("!Q", self._recv_exact(8))[0]
            mask = self._recv_exact(4) if masked else None
            data = self._recv_exact(n)
            if mask:
                data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
            if opcode == 0x8:
                raise EOFError("CDP 关闭")
            if opcode == 0x9:
                # pong
                continue
            if opcode in (0x1, 0x2):
                return data.decode("utf-8", "replace")

    def close(self):
        try:
            self.sock.close()
        except Exception:
            pass


def _pick_free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _cdp_get_douyu_cookies(port):
    """通过本机 CDP 端口读取 douyu.com 所有 Cookie（含 HttpOnly）。"""
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=3) as r:
        targets = json.loads(r.read().decode("utf-8", "replace"))
    ws_url = None
    for t in targets:
        if t.get("type") == "page" and t.get("webSocketDebuggerUrl"):
            ws_url = t["webSocketDebuggerUrl"]
            if "douyu.com" in (t.get("url") or ""):
                break
    if not ws_url:
        return {}
    ws = _SimpleWSClient(ws_url, timeout=5)
    try:
        ws.send_text(json.dumps({"id": 1, "method": "Network.getAllCookies"}))
        for _ in range(10):
            msg = json.loads(ws.recv_text())
            if msg.get("id") == 1:
                cookies = (msg.get("result") or {}).get("cookies") or []
                out = {}
                for c in cookies:
                    dom = (c.get("domain") or "").lower()
                    if "douyu.com" in dom:
                        out[c["name"]] = c["value"]
                return out
    finally:
        ws.close()
    return {}


class BrowserLoginSession:
    """管理一键打开 Edge/Chrome 登录斗鱼并自动同步 Cookie 的会话。"""

    def __init__(self, on_cookie_acquired=None):
        self.on_cookie_acquired = on_cookie_acquired
        self._lock = threading.Lock()
        self._proc = None
        self._port = None
        self.status = "idle"  # idle | waiting | success | error
        self.message = ""
        self.browser_name = ""

    def start(self):
        with self._lock:
            if self.status == "waiting" and self._proc and self._proc.poll() is None:
                return {"ok": True, "status": "waiting", "message": f"请在已打开的 {self.browser_name} 窗口中登录斗鱼"}
            name, exe = find_chromium_browser()
            if not exe:
                self.status = "error"
                self.message = "未找到 Edge 或 Chrome 浏览器，请使用手动粘贴 Cookie。"
                return {"ok": False, "status": "error", "message": self.message}

            _ensure_data_dir()
            os.makedirs(BROWSER_PROFILE_DIR, exist_ok=True)
            port = _pick_free_port()
            cmd = [
                exe,
                f"--remote-debugging-port={port}",
                f"--user-data-dir={BROWSER_PROFILE_DIR}",
                "--no-first-run",
                "--no-default-browser-check",
                "--window-size=1100,760",
                "--app=https://www.douyu.com/",
            ]
            try:
                self._proc = subprocess.Popen(cmd)
            except Exception as e:
                self.status = "error"
                self.message = f"启动 {name} 失败: {e}"
                return {"ok": False, "status": "error", "message": self.message}

            self._port = port
            self.browser_name = name
            self.status = "waiting"
            self.message = f"已打开 {name} 斗鱼登录窗口，请登录账号（登录成功后会自动识别）"
            threading.Thread(target=self._poll_loop, args=(port, self._proc), daemon=True).start()
            return {"ok": True, "status": "waiting", "message": self.message}

    def _poll_loop(self, port, proc):
        deadline = time.time() + 300  # 最多等待 5 分钟
        while time.time() < deadline:
            if proc.poll() is not None:
                with self._lock:
                    if self.status == "waiting":
                        self.status = "idle"
                        self.message = "登录窗口已关闭（未检测到登录态）"
                return
            try:
                cookies = _cdp_get_douyu_cookies(port)
                if cookies.get("acf_auth") and cookies.get("acf_uid"):
                    cookie_str = dict_to_cookie_header(cookies)
                    save_cookie(cookie_str, source=f"{self.browser_name} 登录窗口")
                    with self._lock:
                        self.status = "success"
                        self.message = f"已从 {self.browser_name} 获取登录状态！"
                    if self.on_cookie_acquired:
                        try:
                            self.on_cookie_acquired(cookie_str, f"{self.browser_name} 登录窗口")
                        except Exception:
                            pass
                    # 等待 1.5 秒后自动关闭登录弹窗，体验更干净
                    time.sleep(1.5)
                    try:
                        proc.terminate()
                    except Exception:
                        pass
                    return
            except Exception:
                pass
            time.sleep(1.2)

        with self._lock:
            if self.status == "waiting":
                self.status = "error"
                self.message = "等待登录超时，请重试"

    def get_state(self):
        with self._lock:
            return {
                "status": self.status,
                "message": self.message,
                "browser": self.browser_name,
            }


# --------------------------------------------------------------------------- #
# 方式 2：自动读取 Firefox / 本地已有 CDP / 未加密 Cookie
# --------------------------------------------------------------------------- #
def read_firefox_douyu_cookies():
    """直接读取 Firefox profiles 中的 cookies.sqlite（纯标准库 sqlite3）。"""
    appdata = os.environ.get("APPDATA", "")
    if not appdata:
        return None
    pattern = os.path.join(appdata, "Mozilla", "Firefox", "Profiles", "*", "cookies.sqlite")
    for db_path in glob.glob(pattern):
        tmp = None
        try:
            fd, tmp = tempfile.mkstemp(suffix=".sqlite")
            os.close(fd)
            shutil.copy2(db_path, tmp)
            conn = sqlite3.connect(tmp)
            cur = conn.cursor()
            cur.execute("SELECT name, value FROM moz_cookies WHERE host LIKE '%douyu.com%'")
            rows = cur.fetchall()
            conn.close()
            cookies = {k: v for k, v in rows if k and v}
            if cookies.get("acf_auth") and cookies.get("acf_uid"):
                return dict_to_cookie_header(cookies)
        except Exception:
            pass
        finally:
            if tmp and os.path.exists(tmp):
                try:
                    os.remove(tmp)
                except Exception:
                    pass
    return None


def try_auto_detect_browser_cookie():
    """
    尝试自动读取已登录的浏览器 Cookie：
      1. 检查本地已运行的 Edge/Chrome 调试端口（9222）
      2. 检查 Firefox cookies.sqlite
      3. 检查 Edge/Chrome 本地 profile 是否存在（如果使用 v20 App-Bound 加密，返回清晰提示引导使用一键登录窗口）
    """
    # 1) 尝试常见 CDP 调试端口
    for port in (9222, 9229):
        try:
            cookies = _cdp_get_douyu_cookies(port)
            if cookies.get("acf_auth") and cookies.get("acf_uid"):
                cstr = dict_to_cookie_header(cookies)
                save_cookie(cstr, source=f"本机浏览器调试端口({port})")
                return {"ok": True, "cookie": cstr, "source": f"本机浏览器调试端口({port})", "message": "已自动读取浏览器登录态"}
        except Exception:
            pass

    # 2) 尝试 Firefox
    ff_cookie = read_firefox_douyu_cookies()
    if ff_cookie:
        save_cookie(ff_cookie, source="Firefox")
        return {"ok": True, "cookie": ff_cookie, "source": "Firefox", "message": "已从 Firefox 自动读取斗鱼登录态"}

    # 3) 提示用户现代 Edge/Chrome 已启用系统级 Cookie 加密，引导使用一键浏览器登录窗口
    name, _ = find_chromium_browser()
    if name:
        return {
            "ok": False,
            "cookie": "",
            "source": "",
            "message": f"检测到 {name}，但新版浏览器已启用系统级 Cookie 加密保护，无法直接读取后台数据库。请点击上方「打开浏览器登录斗鱼」一键同步登录态（只需登录一次，后续自动记住）。",
        }
    return {
        "ok": False,
        "cookie": "",
        "source": "",
        "message": "未检测到可自动读取的浏览器登录态，请手动粘贴 Cookie。",
    }
