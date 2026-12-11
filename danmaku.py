# -*- coding: utf-8 -*-
"""
斗鱼实时弹幕抓取 + Windows GDI+ 零依赖实时滚动弹幕渲染器：
  - 纯标准库 SSL WebSocket 连接 wss://danmuproxy.douyu.com:8506/
  - 自动 45 秒心跳、断线自动重连、STT 协议解析、颜色映射
  - 基于 Windows 内置 gdiplus.dll 渲染带黑色描边的微软雅黑抗锯齿弹幕
  - 每条弹幕仅光栅化一次为透明 BGRA 贴图，滚动时直接合成到画布，CPU 占用极低
"""
import base64
import collections
import ctypes
import ctypes.wintypes
import os
import random
import socket
import ssl
import struct
import threading
import time


# 斗鱼弹幕颜色代码映射 (col -> R, G, B)
DOUYU_COLORS = {
    "0": (255, 255, 255),  # 默认白
    "1": (255, 68, 68),    # 红
    "2": (68, 170, 255),   # 浅蓝
    "3": (102, 238, 102),  # 绿
    "4": (255, 165, 50),   # 橙
    "5": (210, 120, 255),  # 紫
    "6": (255, 115, 180),  # 粉
}


def _stt_unescape(s):
    return s.replace("@S", "/").replace("@s", "/").replace("@A", "@")


def parse_stt(raw_str):
    out = {}
    for item in raw_str.split("/"):
        if "@=" in item:
            k, v = item.split("@=", 1)
            out[k] = _stt_unescape(v)
    return out


def dy_pack(msg):
    body = (msg + "\0").encode("utf-8")
    length = len(body) + 8
    return struct.pack("<IIHBB", length, length, 689, 0, 0) + body


class DouyuDanmakuClient:
    """后台线程连接斗鱼弹幕服务器，实时推送弹幕到回调与最近列表。"""

    PORTS = (8506, 8505, 8504, 8503, 8502, 8501)

    def __init__(self, on_danmaku=None, max_history=80):
        self.on_danmaku = on_danmaku
        self.history = collections.deque(maxlen=max_history)
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread = None
        self._sock = None
        self.rid = ""
        self.connected = False
        self.total_count = 0
        self.last_error = ""
        self.dedupe_enabled = True
        self.show_gifts = False
        self._recent_texts = {}  # text -> last_ts

    def start(self, rid):
        rid = str(rid or "").strip()
        self.stop()
        if not rid:
            return
        self.rid = rid
        self._stop_event.clear()
        self.last_error = ""
        self._thread = threading.Thread(target=self._run_loop, args=(rid,), daemon=True)
        self._thread.start()

    def stop(self):
        self._stop_event.set()
        sock = self._sock
        self._sock = None
        if sock:
            try:
                sock.close()
            except Exception:
                pass
        self.connected = False

    def get_recent(self, limit=40):
        with self._lock:
            return list(self.history)[-limit:]

    def _ws_send(self, sock, payload, opcode=0x82):
        mask = os.urandom(4)
        n = len(payload)
        hdr = bytearray([opcode])
        if n < 126:
            hdr.append(0x80 | n)
        elif n < 65536:
            hdr += bytes([0x80 | 126]) + struct.pack("!H", n)
        else:
            hdr += bytes([0x80 | 127]) + struct.pack("!Q", n)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        sock.sendall(bytes(hdr) + mask + masked)

    def _recv_exact(self, sock, buf_state, n):
        out = bytearray()
        if buf_state[0]:
            take = min(n, len(buf_state[0]))
            out += buf_state[0][:take]
            buf_state[0] = buf_state[0][take:]
        while len(out) < n:
            chunk = sock.recv(n - len(out))
            if not chunk:
                raise EOFError("弹幕连接已断开")
            out += chunk
        return bytes(out)

    def _run_loop(self, rid):
        port_idx = 0
        while not self._stop_event.is_set():
            port = self.PORTS[port_idx % len(self.PORTS)]
            port_idx += 1
            sock = None
            hb_stop = threading.Event()
            try:
                host = "danmuproxy.douyu.com"
                ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
                ctx.check_hostname = False
                ctx.verify_mode = ssl.CERT_NONE
                ctx.set_ciphers("ALL:@SECLEVEL=0")
                raw_sock = socket.create_connection((host, port), timeout=10)
                sock = ctx.wrap_socket(raw_sock, server_hostname=host)
                self._sock = sock

                key = base64.b64encode(os.urandom(16)).decode("ascii")
                req = (
                    f"GET / HTTP/1.1\r\n"
                    f"Host: {host}:{port}\r\n"
                    "Upgrade: websocket\r\n"
                    "Connection: Upgrade\r\n"
                    f"Sec-WebSocket-Key: {key}\r\n"
                    "Sec-WebSocket-Version: 13\r\n"
                    "Origin: https://www.douyu.com\r\n\r\n"
                )
                sock.sendall(req.encode("ascii"))
                hdr = b""
                while b"\r\n\r\n" not in hdr:
                    chunk = sock.recv(2048)
                    if not chunk:
                        raise ConnectionError("WebSocket 握手失败")
                    hdr += chunk
                if b"101" not in hdr.split(b"\r\n", 1)[0]:
                    raise ConnectionError("WebSocket 未返回 101")
                buf_state = [hdr.split(b"\r\n\r\n", 1)[1]]

                uid = random.randint(10000000, 99999999)
                self._ws_send(
                    sock,
                    dy_pack(
                        f"type@=loginreq/roomid@={rid}/dfl@=/username@=visitor{uid}/"
                        f"uid@={uid}/ver@=20190610/aver@=218101901/ct@=0/"
                    ),
                )
                self._ws_send(sock, dy_pack(f"type@=joingroup/rid@={rid}/gid@=-9999/"))
                self.connected = True
                self.last_error = ""

                def heartbeat():
                    while not hb_stop.wait(42) and not self._stop_event.is_set():
                        try:
                            self._ws_send(sock, dy_pack("type@=mrkl/"))
                        except Exception:
                            break

                threading.Thread(target=heartbeat, daemon=True).start()
                sock.settimeout(65)

                while not self._stop_event.is_set():
                    b1, b2 = self._recv_exact(sock, buf_state, 2)
                    opcode = b1 & 0x0F
                    masked = bool(b2 & 0x80)
                    n = b2 & 0x7F
                    if n == 126:
                        n = struct.unpack("!H", self._recv_exact(sock, buf_state, 2))[0]
                    elif n == 127:
                        n = struct.unpack("!Q", self._recv_exact(sock, buf_state, 8))[0]
                    mask = self._recv_exact(sock, buf_state, 4) if masked else None
                    data = self._recv_exact(sock, buf_state, n)
                    if mask:
                        data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
                    if opcode == 0x8:
                        break
                    if opcode == 0x9:
                        self._ws_send(sock, data, opcode=0x8A)
                        continue
                    if opcode not in (0x1, 0x2):
                        continue
                    self._handle_packet(data)
            except Exception as e:
                if not self._stop_event.is_set():
                    self.last_error = str(e)
            finally:
                hb_stop.set()
                self.connected = False
                if sock:
                    try:
                        sock.close()
                    except Exception:
                        pass
                self._sock = None
            if not self._stop_event.is_set():
                self._stop_event.wait(3.0)

    def _handle_packet(self, data):
        cur = 0
        total = len(data)
        while cur + 12 <= total:
            mlen = struct.unpack("<I", data[cur : cur + 4])[0]
            if mlen < 9 or cur + 4 + mlen > total:
                break
            body = data[cur + 12 : cur + 4 + mlen - 1].decode("utf-8", "ignore")
            cur += 4 + mlen
            is_chat = "type@=chatmsg/" in body
            is_sc = "type@=sc/" in body or "type@=superchat/" in body
            is_gift = self.show_gifts and "type@=dgb/" in body
            if not (is_chat or is_sc or is_gift):
                continue
            kv = parse_stt(body)
            now = time.time()
            if is_gift:
                user = kv.get("nn") or "水友"
                cnt = kv.get("gfcnt") or "1"
                item = {
                    "kind": "gift",
                    "user": user,
                    "text": f"赠送了礼物 x{cnt}",
                    "color": (255, 200, 90),
                    "time": time.strftime("%H:%M:%S"),
                    "ts": now,
                }
            else:
                txt = (kv.get("txt") or kv.get("content") or "").strip()
                if not txt:
                    continue
                if self.dedupe_enabled and not is_sc:
                    last_t = self._recent_texts.get(txt, 0.0)
                    if now - last_t < 3.5:
                        continue
                    self._recent_texts[txt] = now
                    if len(self._recent_texts) > 200:
                        cutoff = now - 6.0
                        self._recent_texts = {k: v for k, v in self._recent_texts.items() if v >= cutoff}
                item = {
                    "kind": "sc" if is_sc else "chat",
                    "user": kv.get("nn") or "水友",
                    "text": (f"[醒目] {txt}" if is_sc else txt),
                    "color": (255, 224, 102) if is_sc else DOUYU_COLORS.get(kv.get("col", "0"), (255, 255, 255)),
                    "time": time.strftime("%H:%M:%S"),
                    "ts": now,
                }
            with self._lock:
                self.history.append(item)
                self.total_count += 1
            if self.on_danmaku:
                try:
                    self.on_danmaku(item)
                except Exception:
                    pass


# --------------------------------------------------------------------------- #
# Windows GDI+ 实时滚动弹幕渲染器（零外部依赖，输出 32bpp PARGB / BGRA）
# --------------------------------------------------------------------------- #
class _GdiplusStartupInput(ctypes.Structure):
    _fields_ = [
        ("GdiplusVersion", ctypes.c_uint32),
        ("DebugEventCallback", ctypes.c_void_p),
        ("SuppressBackgroundThread", ctypes.c_int),
        ("SuppressExternalCodecs", ctypes.c_int),
    ]


class _RectF(ctypes.Structure):
    _fields_ = [
        ("X", ctypes.c_float),
        ("Y", ctypes.c_float),
        ("Width", ctypes.c_float),
        ("Height", ctypes.c_float),
    ]


PIXEL_FORMAT_32BPP_PARGB = 0x000E200B
UNIT_PIXEL = 2
FONT_STYLE_BOLD = 1
SMOOTHING_MODE_ANTIALIAS = 4
TEXT_RENDERING_ANTIALIAS = 4


class _ActiveDanmaku:
    __slots__ = ("bmp", "buf", "w", "h", "x", "y", "speed", "lane")

    def __init__(self, bmp, buf, w, h, x, y, speed, lane):
        self.bmp = bmp
        self.buf = buf
        self.w = w
        self.h = h
        self.x = x
        self.y = y
        self.speed = speed
        self.lane = lane


class GdiPlusDanmakuRenderer:
    """
    在透明画布 (width x height) 上实时合成滚动弹幕。
    输出原生 BGRA 字节缓冲，直接喂给 FFmpeg `-f rawvideo -pix_fmt bgra`。
    """

    def __init__(self, width=1280, height=380, fps=25):
        self.width = int(width)
        self.height = int(height)
        self.fps = int(fps)
        self.font_size = 30
        self.opacity = 0.90  # 0.2 ~ 1.0
        self.speed_scale = 1.0  # 0.5 ~ 2.0
        self.area_ratio = 0.95  # 使用画布高度比例
        self.max_active = 42
        self._spawn_cooldown = 0.0

        self._pending = collections.deque(maxlen=40)
        self._active = []
        self._lock = threading.Lock()
        self._gdi = None
        self._token = ctypes.c_void_p()
        self._family = ctypes.c_void_p()
        self._str_fmt = ctypes.c_void_p()
        self._canvas_buf = None
        self._canvas_bmp = ctypes.c_void_p()
        self._canvas_gfx = ctypes.c_void_p()
        self._initialized = False
        self._init_gdiplus()

    def _init_gdiplus(self):
        if os.name != "nt":
            return
        gdi = ctypes.windll.gdiplus
        self._gdi = gdi

        # 显式声明常用函数签名，避免 64 位指针截断
        vp = ctypes.c_void_p
        ci = ctypes.c_int
        cu = ctypes.c_uint32
        cf = ctypes.c_float
        cw = ctypes.c_wchar_p

        gdi.GdiplusStartup.argtypes = [ctypes.POINTER(vp), ctypes.POINTER(_GdiplusStartupInput), vp]
        gdi.GdiplusShutdown.argtypes = [vp]
        gdi.GdipCreateFontFamilyFromName.argtypes = [cw, vp, ctypes.POINTER(vp)]
        gdi.GdipDeleteFontFamily.argtypes = [vp]
        gdi.GdipStringFormatGetGenericTypographic.argtypes = [ctypes.POINTER(vp)]
        gdi.GdipCloneStringFormat.argtypes = [vp, ctypes.POINTER(vp)]
        gdi.GdipSetStringFormatFlags.argtypes = [vp, ci]
        gdi.GdipDeleteStringFormat.argtypes = [vp]
        gdi.GdipCreateBitmapFromScan0.argtypes = [ci, ci, ci, ci, vp, ctypes.POINTER(vp)]
        gdi.GdipDisposeImage.argtypes = [vp]
        gdi.GdipGetImageGraphicsContext.argtypes = [vp, ctypes.POINTER(vp)]
        gdi.GdipDeleteGraphics.argtypes = [vp]
        gdi.GdipGraphicsClear.argtypes = [vp, cu]
        gdi.GdipSetSmoothingMode.argtypes = [vp, ci]
        gdi.GdipSetTextRenderingHint.argtypes = [vp, ci]
        gdi.GdipCreatePath.argtypes = [ci, ctypes.POINTER(vp)]
        gdi.GdipDeletePath.argtypes = [vp]
        gdi.GdipAddPathString.argtypes = [vp, cw, ci, vp, ci, cf, ctypes.POINTER(_RectF), vp]
        gdi.GdipGetPathWorldBounds.argtypes = [vp, ctypes.POINTER(_RectF), vp, vp]
        gdi.GdipCreatePen1.argtypes = [cu, cf, ci, ctypes.POINTER(vp)]
        gdi.GdipSetPenLineJoin.argtypes = [vp, ci]
        gdi.GdipDeletePen.argtypes = [vp]
        gdi.GdipDrawPath.argtypes = [vp, vp, vp]
        gdi.GdipCreateSolidFill.argtypes = [cu, ctypes.POINTER(vp)]
        gdi.GdipDeleteBrush.argtypes = [vp]
        gdi.GdipFillPath.argtypes = [vp, vp, vp]
        gdi.GdipDrawImageRectI.argtypes = [vp, vp, ci, ci, ci, ci]

        startup = _GdiplusStartupInput(1, None, 0, 0)
        if gdi.GdiplusStartup(ctypes.byref(self._token), ctypes.byref(startup), None) != 0:
            return

        for fname in ("Microsoft YaHei UI", "Microsoft YaHei", "SimHei", "Arial"):
            fam = ctypes.c_void_p()
            if gdi.GdipCreateFontFamilyFromName(fname, None, ctypes.byref(fam)) == 0 and fam.value:
                self._family = fam
                break
        if not self._family.value:
            return

        generic_fmt = ctypes.c_void_p()
        gdi.GdipStringFormatGetGenericTypographic(ctypes.byref(generic_fmt))
        gdi.GdipCloneStringFormat(generic_fmt, ctypes.byref(self._str_fmt))
        # StringFormatFlagsNoWrap = 0x1000
        gdi.GdipSetStringFormatFlags(self._str_fmt, 0x1000)

        # 创建复用画布
        stride = self.width * 4
        self._canvas_buf = (ctypes.c_ubyte * (stride * self.height))()
        gdi.GdipCreateBitmapFromScan0(
            self.width,
            self.height,
            stride,
            PIXEL_FORMAT_32BPP_PARGB,
            ctypes.cast(self._canvas_buf, ctypes.c_void_p),
            ctypes.byref(self._canvas_bmp),
        )
        gdi.GdipGetImageGraphicsContext(self._canvas_bmp, ctypes.byref(self._canvas_gfx))
        gdi.GdipSetSmoothingMode(self._canvas_gfx, SMOOTHING_MODE_ANTIALIAS)
        self._initialized = True

    def update_style(self, font_size=None, opacity=None, speed_scale=None, area_ratio=None):
        with self._lock:
            if font_size is not None:
                self.font_size = max(18, min(52, int(font_size)))
            if opacity is not None:
                self.opacity = max(0.2, min(1.0, float(opacity)))
            if speed_scale is not None:
                self.speed_scale = max(0.5, min(2.0, float(speed_scale)))
            if area_ratio is not None:
                self.area_ratio = max(0.25, min(1.0, float(area_ratio)))

    def push(self, text, color=(255, 255, 255)):
        text = (text or "").replace("\r", " ").replace("\n", " ").strip()
        # 过滤斗鱼表情占位符和 GDI+ 字体不支持的补充平面 Emoji（避免出现 □□ 方块）
        if "[emot:" in text:
            import re
            text = re.sub(r"\[emot:[^\]]+\]", "", text)
        text = "".join(ch for ch in text if ord(ch) <= 0xFFFF).strip()
        if not text:
            return
        if len(text) > 48:
            text = text[:47] + "…"
        with self._lock:
            self._pending.append((text, color, time.time()))

    def _create_sprite(self, text, color, font_size, opacity):
        gdi = self._gdi
        path = ctypes.c_void_p()
        gdi.GdipCreatePath(0, ctypes.byref(path))
        try:
            layout = _RectF(6.0, 4.0, 4000.0, float(font_size * 2))
            gdi.GdipAddPathString(
                path,
                text,
                len(text),
                self._family,
                FONT_STYLE_BOLD,
                float(font_size),
                ctypes.byref(layout),
                self._str_fmt,
            )
            bounds = _RectF()
            gdi.GdipGetPathWorldBounds(path, ctypes.byref(bounds), None, None)
            w = max(24, min(self.width * 2, int(bounds.X + bounds.Width + 14)))
            h = max(int(font_size + 12), int(bounds.Y + bounds.Height + 12))

            stride = w * 4
            buf = (ctypes.c_ubyte * (stride * h))()
            bmp = ctypes.c_void_p()
            gdi.GdipCreateBitmapFromScan0(
                w, h, stride, PIXEL_FORMAT_32BPP_PARGB, ctypes.cast(buf, ctypes.c_void_p), ctypes.byref(bmp)
            )
            gfx = ctypes.c_void_p()
            gdi.GdipGetImageGraphicsContext(bmp, ctypes.byref(gfx))
            try:
                gdi.GdipSetSmoothingMode(gfx, SMOOTHING_MODE_ANTIALIAS)
                gdi.GdipSetTextRenderingHint(gfx, TEXT_RENDERING_ANTIALIAS)
                gdi.GdipGraphicsClear(gfx, 0)

                alpha = int(max(30, min(255, round(opacity * 255))))
                outline_alpha = int(max(40, min(255, round(opacity * 230))))
                r, g, b = color
                fill_argb = (alpha << 24) | (r << 16) | (g << 8) | b
                outline_argb = (outline_alpha << 24) | 0x000000

                pen = ctypes.c_void_p()
                gdi.GdipCreatePen1(outline_argb, max(2.5, font_size * 0.13), UNIT_PIXEL, ctypes.byref(pen))
                gdi.GdipSetPenLineJoin(pen, 2)  # LineJoinRound
                gdi.GdipDrawPath(gfx, pen, path)
                gdi.GdipDeletePen(pen)

                brush = ctypes.c_void_p()
                gdi.GdipCreateSolidFill(fill_argb, ctypes.byref(brush))
                gdi.GdipFillPath(gfx, brush, path)
                gdi.GdipDeleteBrush(brush)
            finally:
                gdi.GdipDeleteGraphics(gfx)
            return bmp, buf, w, h
        finally:
            gdi.GdipDeletePath(path)

    def _find_free_lane(self, max_lanes, min_gap=56):
        """找一条右侧留白足够的空闲轨道；若全部暂时占用则返回 None（等下一帧再放，避免叠字或扎堆）。"""
        free_lanes = []
        for lane in range(max_lanes):
            rightmost = -1e9
            for dm in self._active:
                if dm.lane == lane:
                    edge = dm.x + dm.w
                    if edge > rightmost:
                        rightmost = edge
            gap = self.width - rightmost
            if gap >= min_gap:
                free_lanes.append((gap, lane))
        if not free_lanes:
            return None
        # 优先选择最空旷的前几条轨道并带一点自然分散，避免全部死板挤在最顶行
        free_lanes.sort(reverse=True)
        top_k = free_lanes[: min(3, len(free_lanes))]
        return random.choice(top_k)[1]

    def render_frame(self, dt):
        """推进所有弹幕位置并返回当前帧的 BGRA 原始字节 (memoryview)。"""
        if not self._initialized:
            return b"\x00" * (self.width * self.height * 4)

        now = time.time()
        with self._lock:
            font_size = self.font_size
            opacity = self.opacity
            speed_scale = self.speed_scale
            area_ratio = self.area_ratio
            # 丢弃积压超过 2.5 秒的过期弹幕，保证画面永远是“实时弹幕”，绝不囤积爆发
            while self._pending and (now - self._pending[0][2] > 2.5):
                self._pending.popleft()
            pending_count = len(self._pending)

        line_h = int(font_size * 1.28)
        usable_h = max(line_h, int(self.height * area_ratio))
        max_lanes = max(1, usable_h // line_h)

        # 平滑逐条投放：每帧最多放 1 条，按轨道空位与节流间隔均匀进入，彻底消除“一阵一阵一大波”
        self._spawn_cooldown = max(0.0, self._spawn_cooldown - dt)
        if pending_count > 0 and self._spawn_cooldown <= 0.0 and len(self._active) < self.max_active:
            lane = self._find_free_lane(max_lanes)
            if lane is not None:
                item = None
                with self._lock:
                    if self._pending:
                        item = self._pending.popleft()
                if item:
                    text, color, _ = item
                    try:
                        bmp, buf, w, h = self._create_sprite(text, color, font_size, opacity)
                        # 基础速度：约 7.2 秒横穿屏幕，长弹幕略快一点，带轻微自然速度差
                        base_speed = (self.width + w * 0.45) / random.uniform(6.8, 7.8)
                        speed = base_speed * speed_scale
                        y = 6 + lane * line_h
                        start_x = float(self.width + random.uniform(6, 22))
                        self._active.append(_ActiveDanmaku(bmp, buf, w, h, start_x, y, speed, lane))
                        # 按轨道数自动计算防共振间隔（约 1.45s / 轨道数），确保所有轨道首尾衔接均匀成流，
                        # 避免 0.3s 内把所有轨道一次性占满后出现 1.5s 空窗的“波浪效应”
                        steady_gap = max(0.12, min(0.28, 1.45 / max(1, max_lanes)))
                        self._spawn_cooldown = steady_gap / max(0.6, speed_scale)
                    except Exception:
                        pass

        gdi = self._gdi
        gdi.GdipGraphicsClear(self._canvas_gfx, 0)

        alive = []
        for dm in self._active:
            dm.x -= dm.speed * dt
            if dm.x + dm.w < -10:
                gdi.GdipDisposeImage(dm.bmp)
                continue
            gdi.GdipDrawImageRectI(self._canvas_gfx, dm.bmp, int(dm.x), int(dm.y), dm.w, dm.h)
            alive.append(dm)
        self._active = alive

        return memoryview(self._canvas_buf).cast("B")

    def clear(self):
        with self._lock:
            self._pending.clear()
        if self._gdi:
            for dm in self._active:
                try:
                    self._gdi.GdipDisposeImage(dm.bmp)
                except Exception:
                    pass
        self._active = []

    def close(self):
        self.clear()
        if not self._initialized or not self._gdi:
            return
        gdi = self._gdi
        try:
            if self._canvas_gfx.value:
                gdi.GdipDeleteGraphics(self._canvas_gfx)
            if self._canvas_bmp.value:
                gdi.GdipDisposeImage(self._canvas_bmp)
            if self._str_fmt.value:
                gdi.GdipDeleteStringFormat(self._str_fmt)
            if self._family.value:
                gdi.GdipDeleteFontFamily(self._family)
            if self._token.value:
                gdi.GdiplusShutdown(self._token)
        except Exception:
            pass
        self._initialized = False
