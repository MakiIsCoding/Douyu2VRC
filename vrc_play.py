# -*- coding: utf-8 -*-
"""
斗鱼直播间 → VRChat 高清弹幕推流服务（主入口）

功能亮点：
  1. 浏览器登录态获取：支持一键弹出 Edge/Chrome 独立登录窗口（官方 CDP 同步 Cookie）、
     自动读取 Firefox 登录态、手动粘贴 Cookie，登录状态本地持久化。
  2. 登录后高清画质：通过斗鱼 getH5Play 接口获取全部清晰度（含 原画 2K60 / 蓝光 4M 等），
     支持在网页控制台一键切换清晰度与线路。
  3. 实时弹幕与开关：直连斗鱼弹幕 WebSocket，提供弹幕开关；
     关闭时零转码原画直出，开启时使用 Windows GDI+ + GPU 硬件编码实时叠加滚动弹幕。
  4. VRChat 流畅兼容：标准 2 秒独立关键帧 HLS (.m3u8 + .ts)，断流自动重连、切片序号连续，
     双击 Start.bat 自动打开本地 Web 控制台，一键复制地址填入 VRChat。
"""
import json
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from browser_auth import (
    BrowserLoginSession,
    DATA_DIR,
    clear_saved_cookie,
    load_saved_cookie,
    save_cookie,
    try_auto_detect_browser_cookie,
)
from danmaku import DouyuDanmakuClient, GdiPlusDanmakuRenderer
from douyu_api import DouyuClient
from streamer import StreamPipeline
from web_ui import INDEX_HTML


PORT = int(os.environ.get("DOUYU_PORT", "8888"))
CONFIG_FILE = os.path.join(DATA_DIR, "config.json")


def log(*args):
    print(time.strftime("[%H:%M:%S]"), *args, flush=True)


def lan_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def all_lan_ips():
    """枚举本机所有 IPv4 地址，并优先把真实局域网 IP (192.168/10/172) 排在代理虚拟网卡 (198.18) 之前。"""
    raw = []
    primary = lan_ip()
    if primary:
        raw.append(primary)
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            addr = info[4][0]
            if addr and addr not in raw and not addr.startswith("169.254."):
                raw.append(addr)
    except Exception:
        pass
    if "127.0.0.1" not in raw:
        raw.append("127.0.0.1")

    def _score(ip):
        if ip.startswith("192.168."):
            return 0
        if ip.startswith("10."):
            return 1
        if ip.startswith("172."):
            try:
                sec = int(ip.split(".")[1])
                if 16 <= sec <= 31:
                    return 2
            except Exception:
                pass
        if ip.startswith("100."):  # Tailscale / CGNAT
            return 3
        if ip == "127.0.0.1":
            return 5
        if ip.startswith("198.18."):  # Clash / VPN TUN 虚拟网卡
            return 6
        return 4

    return sorted(raw, key=_score)


def open_firewall(port):
    if os.name != "nt":
        return
    try:
        subprocess.run(
            ["netsh", "advfirewall", "firewall", "delete", "rule", "name=DouyuForVRC"],
            capture_output=True,
            timeout=8,
        )
        out = subprocess.run(
            [
                "netsh",
                "advfirewall",
                "firewall",
                "add",
                "rule",
                "name=DouyuForVRC",
                "dir=in",
                "action=allow",
                "protocol=TCP",
                f"localport={port}",
            ],
            capture_output=True,
            timeout=8,
        )
        log(
            "防火墙规则:",
            f"已放行 TCP {port}" if out.returncode == 0 else f"自动添加需管理员权限（局域网访问请放行 TCP {port}）",
        )
    except Exception as e:
        log("防火墙规则检测跳过:", e)


class AppState:
    def __init__(self, initial_room=None):
        os.makedirs(DATA_DIR, exist_ok=True)
        self.config = self._load_config()
        if initial_room:
            self.config["room"] = str(initial_room)

        cookie_str, cookie_src = load_saved_cookie()
        self.cookie_source = cookie_src
        self.douyu = DouyuClient(cookie_str)
        self.auth_info = self.douyu.check_login_status()

        self.room_info = {
            "input": self.config.get("room", "9999"),
            "rid": self.config.get("room", "9999"),
            "title": "",
            "anchor": "",
            "is_live": None,
        }
        self._lock = threading.Lock()

        # 弹幕渲染器 + 客户端
        self.renderer = GdiPlusDanmakuRenderer(width=1280, height=380, fps=25)
        st = self.config.get("danmaku_style") or {}
        self.renderer.update_style(
            font_size=st.get("font_size", 30),
            opacity=st.get("opacity", 0.90),
            speed_scale=st.get("speed_scale", 1.0),
            area_ratio=st.get("area_ratio", 0.95),
        )
        self.danmaku = DouyuDanmakuClient(on_danmaku=self._on_danmaku)
        self.danmaku.dedupe_enabled = bool(self.config.get("dedupe_enabled", True))
        self.danmaku.show_gifts = bool(self.config.get("show_gifts", False))

        # FFmpeg HLS 推流管线
        self.pipeline = StreamPipeline(
            get_stream_fn=self._fetch_current_stream,
            danmaku_renderer=self.renderer,
            log_fn=log,
        )

        # 浏览器一键登录会话
        self.browser_login = BrowserLoginSession(on_cookie_acquired=self._on_cookie_acquired)

        self.available_ips = all_lan_ips()
        saved_ip = self.config.get("selected_ip", "")
        self.ip = saved_ip if saved_ip in self.available_ips else self.available_ips[0]
        self.port = PORT

    def _load_config(self):
        default = {
            "room": "6657",
            "rate": 0,  # 0 = 最高画质（原画/2K）
            "cdn": "",
            "selected_ip": "",
            "danmaku_enabled": False,
            "dedupe_enabled": True,
            "show_gifts": False,
            "favorites": [],
            "danmaku_style": {
                "font_size": 30,
                "opacity": 0.90,
                "speed_scale": 1.0,
                "area_ratio": 0.95,
            },
        }
        try:
            if os.path.isfile(CONFIG_FILE):
                with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                default.update(loaded)
        except Exception:
            pass
        return default

    def save_config(self):
        try:
            with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump(self.config, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def _on_danmaku(self, item):
        # 礼物提示仅显示在右侧列表，避免刷屏遮挡 VRChat 画面；聊天和醒目留言叠加到画面
        if self.config.get("danmaku_enabled") and item.get("kind") != "gift":
            self.renderer.push(item["text"], item.get("color", (255, 255, 255)))

    def _on_cookie_acquired(self, cookie_str, source):
        log(f"已同步浏览器登录态 ({source})，正在刷新高画质流…")
        self.apply_cookie(cookie_str, source, save=False)

    def apply_cookie(self, cookie_str, source="manual", save=True):
        if save:
            save_cookie(cookie_str, source=source)
        self.cookie_source = source
        self.douyu.set_cookie(cookie_str)
        self.auth_info = self.douyu.check_login_status()
        # 登录态变化后，自动重启推流以立即生效 2K/原画
        if self.room_info.get("rid"):
            self.pipeline.trigger_restart()
        return self.auth_info

    def logout(self):
        clear_saved_cookie()
        self.cookie_source = ""
        self.douyu.set_cookie("")
        self.auth_info = self.douyu.check_login_status()
        if self.room_info.get("rid"):
            self.pipeline.trigger_restart()

    def _fetch_current_stream(self):
        rid = self.room_info["rid"]
        rate = int(self.config.get("rate", 0))
        cdn = self.config.get("cdn", "")
        try:
            return self.douyu.get_h5_play(rid, rate=rate, cdn=cdn)
        except Exception as e:
            # 仅在签名/Node 不可用时兜底预览接口；未开播/封禁等业务错误直接透出提示
            msg = str(e)
            if "node" in msg.lower() or "签名" in msg:
                log("getH5Play 不可用，自动降级至免登录预览接口:", msg)
                return self.douyu.get_preview_hls(rid)
            raise

    def switch_room(self, room_input):
        info = self.douyu.resolve_room(room_input)
        self.room_info = info
        self.config["room"] = info["input"]
        self.save_config()
        log(f"切换直播间: {info['input']} -> rid={info['rid']} ({info.get('anchor') or ''} {info.get('title') or ''})")
        self.renderer.clear()
        self.danmaku.start(info["rid"])
        self.pipeline.start(info["rid"], danmaku_enabled=bool(self.config.get("danmaku_enabled")))
        return info

    def set_quality(self, rate=None, cdn=None):
        changed = False
        if rate is not None:
            self.config["rate"] = int(rate)
            changed = True
        if cdn is not None:
            self.config["cdn"] = str(cdn)
            changed = True
        if changed:
            self.save_config()
            self.pipeline.trigger_restart()

    def set_danmaku_enabled(self, enabled):
        enabled = bool(enabled)
        self.config["danmaku_enabled"] = enabled
        self.save_config()
        if not enabled:
            self.renderer.clear()
        self.pipeline.trigger_restart(danmaku_enabled=enabled)

    def set_danmaku_style(self, font_size=None, opacity=None, speed_scale=None, area_ratio=None):
        st = self.config.setdefault("danmaku_style", {})
        if font_size is not None:
            st["font_size"] = int(font_size)
        if opacity is not None:
            st["opacity"] = float(opacity)
        if speed_scale is not None:
            st["speed_scale"] = float(speed_scale)
        if area_ratio is not None:
            st["area_ratio"] = float(area_ratio)
        self.renderer.update_style(
            font_size=st.get("font_size"),
            opacity=st.get("opacity"),
            speed_scale=st.get("speed_scale"),
            area_ratio=st.get("area_ratio"),
        )
        self.save_config()

    def set_danmaku_options(self, dedupe_enabled=None, show_gifts=None):
        if dedupe_enabled is not None:
            self.config["dedupe_enabled"] = bool(dedupe_enabled)
            self.danmaku.dedupe_enabled = bool(dedupe_enabled)
        if show_gifts is not None:
            self.config["show_gifts"] = bool(show_gifts)
            self.danmaku.show_gifts = bool(show_gifts)
        self.save_config()

    def set_selected_ip(self, ip):
        ip = str(ip or "").strip()
        if ip in self.available_ips:
            self.ip = ip
            self.config["selected_ip"] = ip
            self.save_config()

    def add_favorite(self):
        favs = list(self.config.get("favorites") or [])
        room = str(self.room_info.get("input") or self.room_info.get("rid") or "").strip()
        if not room:
            return
        label = self.room_info.get("anchor") or room
        if label != room:
            label = f"{label} ({room})"
        favs = [f for f in favs if str(f.get("room")) != room]
        favs.insert(0, {"room": room, "label": label})
        self.config["favorites"] = favs[:12]
        self.save_config()

    def remove_favorite(self, room):
        room = str(room or "").strip()
        favs = [f for f in (self.config.get("favorites") or []) if str(f.get("room")) != room]
        self.config["favorites"] = favs
        self.save_config()

    def get_status(self):
        return {
            "vrc_url": f"http://{self.ip}:{self.port}/m3u8",
            "local_url": f"http://127.0.0.1:{self.port}/",
            "selected_ip": self.ip,
            "available_ips": self.available_ips,
            "room": self.room_info,
            "config": self.config,
            "auth": {
                **self.auth_info,
                "source": self.cookie_source,
                "browser_login": self.browser_login.get_state(),
            },
            "stream": self.pipeline.get_status(),
            "danmaku": {
                "connected": self.danmaku.connected,
                "total_count": self.danmaku.total_count,
                "last_error": self.danmaku.last_error,
                "recent": self.danmaku.get_recent(40),
            },
        }

    def shutdown(self):
        self.danmaku.stop()
        self.pipeline.stop()
        self.renderer.close()


APP = None


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        # 过滤高频轮询日志，保持控制台整洁
        path = getattr(self, "path", "")
        if path.startswith("/api/status") or path.startswith("/hls/") or path.startswith("/seg_"):
            return
        log(f"{self.address_string()} {fmt % args}")

    def _send_bytes(self, code, data, ctype="application/octet-stream", extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS, HEAD")
        self.send_header("Access-Control-Allow-Headers", "*")
        if extra:
            for k, v in extra.items():
                self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            try:
                self.wfile.write(data)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass

    def _send_json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self._send_bytes(code, body, "application/json; charset=utf-8", {"Cache-Control": "no-store"})

    def _read_json(self):
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8", "replace"))

    def do_OPTIONS(self):
        self._send_bytes(204, b"")

    def do_HEAD(self):
        self.do_GET()

    def _serve_m3u8(self):
        # 最多等待 4 秒让首段 HLS 切片生成，提升 VRChat 首次打开成功率
        path = APP.pipeline.get_hls_path("index.m3u8")
        if not path and APP.pipeline.state in ("starting", "running"):
            for _ in range(20):
                time.sleep(0.2)
                path = APP.pipeline.get_hls_path("index.m3u8")
                if path:
                    break
        if not path:
            empty = "#EXTM3U\n#EXT-X-VERSION:3\n#EXT-X-TARGETDURATION:2\n#EXT-X-MEDIA-SEQUENCE:0\n"
            self._send_bytes(
                200,
                empty.encode("utf-8"),
                "application/vnd.apple.mpegurl",
                {"Cache-Control": "no-cache, no-store, must-revalidate"},
            )
            return
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                text = f.read()
            # 把相对路径 seg_000001.ts 重写为 /hls/seg_000001.ts，兼容所有播放器
            out_lines = []
            for line in text.splitlines():
                if line and not line.startswith("#") and not line.startswith("/") and "://" not in line:
                    out_lines.append("/hls/" + line.strip())
                else:
                    out_lines.append(line)
            body = ("\n".join(out_lines) + "\n").encode("utf-8")
            self._send_bytes(
                200,
                body,
                "application/vnd.apple.mpegurl",
                {"Cache-Control": "no-cache, no-store, must-revalidate"},
            )
        except Exception as e:
            self._send_bytes(500, str(e).encode("utf-8"), "text/plain; charset=utf-8")

    def _serve_segment(self, filename):
        path = APP.pipeline.get_hls_path(filename)
        if not path:
            self._send_bytes(404, b"segment not found", "text/plain")
            return
        try:
            with open(path, "rb") as f:
                data = f.read()
            self._send_bytes(
                200,
                data,
                "video/mp2t",
                {"Cache-Control": "no-cache, no-store, must-revalidate", "Accept-Ranges": "bytes"},
            )
        except Exception:
            self._send_bytes(404, b"segment expired", "text/plain")

    def do_GET(self):
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path

        # Web 控制台主页
        if path in ("/", "/index.html"):
            self._send_bytes(200, INDEX_HTML.encode("utf-8"), "text/html; charset=utf-8")
            return

        # VRChat HLS 入口（兼容旧版 /m3u8 和常见 /live.m3u8 /index.m3u8）
        if path in ("/m3u8", "/live.m3u8", "/index.m3u8"):
            self._serve_m3u8()
            return

        # HLS TS 切片
        if path.startswith("/hls/") and path.endswith(".ts"):
            self._serve_segment(path[len("/hls/"):])
            return
        if path.endswith(".ts"):
            self._serve_segment(path.lstrip("/"))
            return

        # 状态查询 API
        if path == "/api/status":
            self._send_json(APP.get_status())
            return

        self._send_bytes(404, b"not found", "text/plain")

    def do_POST(self):
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        try:
            body = self._read_json()

            if path == "/api/room":
                room = body.get("room", "")
                info = APP.switch_room(room)
                self._send_json({"ok": True, **info})
                return

            if path == "/api/quality":
                APP.set_quality(rate=body.get("rate"), cdn=body.get("cdn"))
                self._send_json({"ok": True})
                return

            if path == "/api/restart":
                APP.pipeline.trigger_restart()
                self._send_json({"ok": True})
                return

            if path == "/api/auth/browser_login":
                res = APP.browser_login.start()
                self._send_json(res)
                return

            if path == "/api/auth/auto_read":
                res = try_auto_detect_browser_cookie()
                if res.get("ok") and res.get("cookie"):
                    APP.apply_cookie(res["cookie"], source=res.get("source", "浏览器"), save=False)
                self._send_json(res)
                return

            if path == "/api/auth/cookie":
                cookie = (body.get("cookie") or "").strip()
                if not cookie:
                    self._send_json({"ok": False, "message": "Cookie 不能为空"}, 400)
                    return
                info = APP.apply_cookie(cookie, source="手动粘贴", save=True)
                self._send_json({"ok": True, "auth": info, "message": info.get("message", "已保存")})
                return

            if path == "/api/auth/logout":
                APP.logout()
                self._send_json({"ok": True})
                return

            if path == "/api/danmaku/toggle":
                APP.set_danmaku_enabled(bool(body.get("enabled")))
                self._send_json({"ok": True})
                return

            if path == "/api/danmaku/style":
                APP.set_danmaku_style(
                    font_size=body.get("font_size"),
                    opacity=body.get("opacity"),
                    speed_scale=body.get("speed_scale"),
                    area_ratio=body.get("area_ratio"),
                )
                self._send_json({"ok": True})
                return

            if path == "/api/danmaku/test":
                txt = body.get("text") or f"测试弹幕 666666 ({time.strftime('%H:%M:%S')})"
                APP.renderer.push(txt, (255, 220, 80))
                self._send_json({"ok": True})
                return

            if path == "/api/danmaku/options":
                APP.set_danmaku_options(
                    dedupe_enabled=body.get("dedupe_enabled"),
                    show_gifts=body.get("show_gifts"),
                )
                self._send_json({"ok": True})
                return

            if path == "/api/ip":
                APP.set_selected_ip(body.get("ip"))
                self._send_json({"ok": True})
                return

            if path == "/api/favorites/add":
                APP.add_favorite()
                self._send_json({"ok": True})
                return

            if path == "/api/favorites/remove":
                APP.remove_favorite(body.get("room"))
                self._send_json({"ok": True})
                return

            self._send_json({"ok": False, "error": "未知接口"}, 404)
        except Exception as e:
            self._send_json({"ok": False, "error": str(e)}, 400)


def main():
    global APP
    cli_room = sys.argv[1] if len(sys.argv) > 1 else None
    no_browser = "--no-browser" in sys.argv

    APP = AppState(initial_room=cli_room)
    open_firewall(PORT)

    # 启动初始房间拉流与弹幕
    try:
        APP.switch_room(APP.config.get("room", "9999"))
    except Exception as e:
        log("初始房间启动提示:", e)

    srv = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    srv.daemon_threads = True

    ui_url = f"http://127.0.0.1:{PORT}/"
    vrc_url = f"http://{APP.ip}:{PORT}/m3u8"
    log("=" * 56)
    log(f"  控制台地址:   {ui_url}")
    log(f"  VRChat 填入:  {vrc_url}")
    log(f"  FFmpeg:       {APP.pipeline.ffmpeg_exe or '未找到'}")
    log(f"  硬件编码器:   {APP.pipeline.encoder or '无'}")
    log("  按 Ctrl+C 停止服务（观看期间请不要关闭此窗口）")
    log("=" * 56)

    if not no_browser:
        threading.Timer(0.8, lambda: webbrowser.open(ui_url)).start()

    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        log("正在停止服务…")
    finally:
        APP.shutdown()
        log("已停止")


if __name__ == "__main__":
    main()
