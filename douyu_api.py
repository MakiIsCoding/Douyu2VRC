# -*- coding: utf-8 -*-
"""
斗鱼接口封装：
  - 解析短号 -> 真实房间号 + 房间标题/主播名/开播状态
  - 通过 homeH5Enc + ub98484234 计算签名，调用 getH5Play 获取所有清晰度（含登录后 2K/原画）
  - 支持带登录 Cookie 请求，校验当前登录账号信息
  - 提供免登录 hlsH5Preview 兜底
"""
import hashlib
import json
import os
import re
import shutil
import ssl
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
DEFAULT_DID = "10000000000000000000000000001501"
CTX = ssl.create_default_context()


def find_node():
    """查找本机 node.exe（用于执行斗鱼混淆签名函数 ub98484234）。"""
    base_dir = os.path.dirname(os.path.abspath(__file__))
    candidates = [
        os.path.join(base_dir, "tools", "node.exe"),
        shutil.which("node"),
        r"C:\Program Files\nodejs\node.exe",
        r"C:\Program Files (x86)\nodejs\node.exe",
    ]
    for c in candidates:
        if c and os.path.isfile(c):
            return c
    return None


def _http_json(url, data=None, headers=None, timeout=15):
    hdrs = {"User-Agent": UA}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, data=data, headers=hdrs, method="POST" if data is not None else "GET")
    with urllib.request.urlopen(req, timeout=timeout, context=CTX) as resp:
        raw = resp.read().decode("utf-8", "replace")
    return json.loads(raw)


def _http_text(url, headers=None, timeout=15):
    hdrs = {"User-Agent": UA}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, headers=hdrs)
    with urllib.request.urlopen(req, timeout=timeout, context=CTX) as resp:
        return resp.read().decode("utf-8", "replace")


def parse_cookie_header(cookie_str):
    """把 'a=1; b=2' 解析为 dict。"""
    result = {}
    if not cookie_str:
        return result
    for part in cookie_str.split(";"):
        part = part.strip()
        if "=" in part:
            k, v = part.split("=", 1)
            k = k.strip()
            if k:
                result[k] = v.strip()
    return result


def dict_to_cookie_header(cookies_dict):
    return "; ".join(f"{k}={v}" for k, v in cookies_dict.items() if k and v is not None)


class DouyuClient:
    def __init__(self, cookie_str=""):
        self.cookie_str = ""
        self.cookies = {}
        self.set_cookie(cookie_str)
        self._enc_cache = {}  # rid -> (js_code, fetched_at)
        self.node_exe = find_node()

    def set_cookie(self, cookie_str):
        self.cookie_str = (cookie_str or "").strip()
        self.cookies = parse_cookie_header(self.cookie_str)

    @property
    def did(self):
        return self.cookies.get("dy_did") or self.cookies.get("acf_did") or DEFAULT_DID

    def has_login_cookie(self):
        return bool(self.cookies.get("acf_auth") and self.cookies.get("acf_uid"))

    def check_login_status(self):
        """检查当前 Cookie 是否有效登录斗鱼，返回 dict。"""
        if not self.has_login_cookie():
            return {
                "logged_in": False,
                "uid": "",
                "nickname": "",
                "message": "未检测到登录态（缺少 acf_auth / acf_uid）",
            }
        uid = self.cookies.get("acf_uid", "")
        nickname = urllib.parse.unquote(self.cookies.get("acf_nickname", "") or self.cookies.get("acf_username", ""))
        try:
            # 轻量接口校验 Cookie 有效性
            res = _http_json(
                "https://www.douyu.com/member/cp/getUserInfo",
                headers={
                    "Cookie": self.cookie_str,
                    "Referer": "https://www.douyu.com/",
                    "X-Requested-With": "XMLHttpRequest",
                },
                timeout=10,
            )
            data = res.get("data") or {}
            if isinstance(data, dict) and (data.get("nickname") or data.get("uid")):
                return {
                    "logged_in": True,
                    "uid": str(data.get("uid") or uid),
                    "nickname": str(data.get("nickname") or nickname or f"用户{uid}"),
                    "message": "已登录",
                }
        except Exception:
            pass
        # 即使上面接口结构变动，只要有 acf_auth + acf_uid 也允许继续尝试 getH5Play
        return {
            "logged_in": True,
            "uid": uid,
            "nickname": nickname or f"UID:{uid}",
            "message": "已加载登录 Cookie",
        }

    def resolve_room(self, room_input):
        """解析各种斗鱼房间号/链接格式（短号、真实号、网页/手机/专题/活动链接），返回房间基本信息。"""
        raw = str(room_input or "").strip()
        room = ""
        # 优先匹配 topic?rid=xxx / ?rid=xxx / /room/xxx / douyu.com/xxx
        for pat in (
            r"[?&]rid=(\d{1,10})",
            r"douyu\.com/(?:room/|beta/)?(\d{1,10})",
            r"^(\d{1,10})$",
        ):
            m = re.search(pat, raw)
            if m:
                room = m.group(1)
                break
        if not room:
            room = re.sub(r"[^\d]", "", raw)
        if not room:
            raise ValueError("请输入有效的斗鱼房间号或直播间链接")

        rid = room
        title = ""
        anchor = ""
        is_live = None

        # 1) 必须先通过 m.douyu.com 解析短号 -> 真实 rid（例如短号 6657 -> 真实 rid 6979222）
        #    注意：open.douyucdn.cn 不支持短号映射，直接查短号会命中旧房间或错误房间
        try:
            page = _http_text(f"https://m.douyu.com/{room}", timeout=12)
            m = re.search(r'"rid"\s*:\s*(\d{1,10})', page)
            if m:
                rid = m.group(1)
            m_t = re.search(r'"roomName"\s*:\s*"([^"]+)"', page)
            if m_t:
                title = m_t.group(1)
            m_a = re.search(r'"nickname"\s*:\s*"([^"]+)"', page)
            if m_a:
                anchor = m_a.group(1)
        except Exception:
            pass

        # 2) 用解析后的真实 rid 查开放接口补全标题、主播名与开播状态
        try:
            info = _http_json(f"https://open.douyucdn.cn/api/RoomApi/room/{rid}", timeout=10)
            if info.get("error") == 0 and isinstance(info.get("data"), dict):
                d = info["data"]
                rid = str(d.get("room_id") or rid)
                title = d.get("room_name") or title
                anchor = d.get("owner_name") or anchor
                is_live = str(d.get("room_status")) == "1"
        except Exception:
            pass

        return {
            "input": room,
            "rid": rid,
            "title": title,
            "anchor": anchor,
            "is_live": is_live,
        }

    def _get_enc_js(self, rid, force=False):
        now = time.time()
        cached = self._enc_cache.get(rid)
        if cached and not force and (now - cached[1] < 600):
            return cached[0]
        res = _http_json(
            f"https://www.douyu.com/swf_api/homeH5Enc?rids={rid}",
            headers={"Referer": f"https://www.douyu.com/{rid}"},
            timeout=15,
        )
        if res.get("error") != 0:
            raise RuntimeError(f"homeH5Enc 失败: error={res.get('error')}")
        js_code = (res.get("data") or {}).get(f"room{rid}")
        if not js_code:
            raise RuntimeError("homeH5Enc 未返回签名脚本")
        self._enc_cache[rid] = (js_code, now)
        return js_code

    def _sign_ub98484234(self, rid, did, tt):
        enc_js = self._get_enc_js(rid)
        if not self.node_exe:
            self.node_exe = find_node()
        if not self.node_exe:
            raise RuntimeError("未找到 node.exe，无法计算斗鱼高画质签名（请安装 Node.js 或放置 tools/node.exe）")

        runner = (
            "const crypto = require('crypto');\n"
            "const CryptoJS = { MD5: (s) => ({ toString: () => crypto.createHash('md5').update(String(s)).digest('hex') }) };\n"
            + enc_js
            + f"\nprocess.stdout.write(String(ub98484234('{rid}', '{did}', '{tt}')));\n"
        )
        creationflags = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW
        proc = subprocess.run(
            [self.node_exe],
            input=runner,
            text=True,
            capture_output=True,
            timeout=15,
            encoding="utf-8",
            creationflags=creationflags,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            raise RuntimeError(f"签名执行失败: {proc.stderr.strip()[:200]}")
        return proc.stdout.strip()

    def get_h5_play(self, rid, rate=0, cdn=""):
        """
        调用斗鱼 getH5Play 接口，返回:
          {
            "url": "https://.../live/xxx.flv?...",
            "rate": 0,
            "rate_name": "原画2K60",
            "requested_rate": 0,
            "downgraded": False,
            "cdn": "...",
            "multirates": [...],
            "cdns": [...],
            "format": "flv" | "hls",
          }
        """
        did = self.did
        tt = str(int(time.time()))
        sig_query = self._sign_ub98484234(rid, did, tt)
        params = dict(urllib.parse.parse_qsl(sig_query))
        params.update(
            {
                "cdn": str(cdn or ""),
                "rate": str(rate),
                "ver": "Douyu_223061205",
                "iar": "0",
                "ive": "1",
                "hevc": "0",
                "fa": "0",
            }
        )
        headers = {
            "User-Agent": UA,
            "Referer": f"https://www.douyu.com/{rid}",
            "Origin": "https://www.douyu.com",
            "Content-Type": "application/x-www-form-urlencoded",
        }
        if self.cookie_str:
            headers["Cookie"] = self.cookie_str

        res = _http_json(
            f"https://www.douyu.com/lapi/live/getH5Play/{rid}",
            data=urllib.parse.urlencode(params).encode("utf-8"),
            headers=headers,
            timeout=15,
        )
        err = res.get("error")
        if err != 0:
            msg = res.get("msg") or ""
            hint = {
                -4: "房间被封禁",
                -5: "房间未开播",
                102: "房间不存在",
                104: "房间未开播",
                -15: "签名校验失败",
            }.get(err, msg)
            raise RuntimeError(f"斗鱼接口返回 error={err} ({hint or msg})")

        d = res.get("data") or {}
        rtmp_url = d.get("rtmp_url") or ""
        rtmp_live = d.get("rtmp_live") or ""
        if not rtmp_url or not rtmp_live:
            raise RuntimeError("斗鱼接口未返回有效拉流地址（可能未开播）")

        full_url = f"{rtmp_url.rstrip('/')}/{rtmp_live.lstrip('/')}"
        multirates = d.get("multirates") or []
        cdns = d.get("cdnsWithName") or []
        actual_rate = d.get("rate")
        rate_name = ""
        for mr in multirates:
            if mr.get("rate") == actual_rate:
                rate_name = mr.get("name") or ""
                break
        requested_rate = int(rate)
        downgraded = (actual_rate is not None) and (int(actual_rate) != requested_rate)
        fmt = "hls" if ".m3u8" in rtmp_live.lower() else "flv"

        return {
            "url": full_url,
            "rate": actual_rate,
            "rate_name": rate_name or f"rate={actual_rate}",
            "requested_rate": requested_rate,
            "downgraded": downgraded,
            "cdn": d.get("rtmp_cdn") or cdn or "",
            "multirates": multirates,
            "cdns": cdns,
            "format": fmt,
        }

    def get_preview_hls(self, rid):
        """免登录移动端预览接口（兜底用）。"""
        t13 = str(int(time.time() * 1000))
        url = f"https://playweb.douyucdn.cn/lapi/live/hlsH5Preview/{rid}"
        hdrs = {
            "User-Agent": UA,
            "rid": str(rid),
            "time": t13,
            "auth": hashlib.md5(f"{rid}{t13}".encode()).hexdigest(),
            "Content-Type": "application/x-www-form-urlencoded",
            "Referer": f"https://m.douyu.com/{rid}",
        }
        body = urllib.parse.urlencode({"rid": rid, "did": self.did}).encode("utf-8")
        res = _http_json(url, data=body, headers=hdrs, timeout=15)
        data = res.get("data") or {}
        if res.get("error") != 0 or not data.get("rtmp_live"):
            raise RuntimeError(f"预览接口失败 error={res.get('error')}")
        return {
            "url": data["rtmp_url"].rstrip("/") + "/" + data["rtmp_live"].lstrip("/"),
            "rate": -1,
            "rate_name": "免登录预览(兜底)",
            "requested_rate": -1,
            "downgraded": True,
            "cdn": "preview-hls",
            "multirates": [],
            "cdns": [],
            "format": "hls",
        }
