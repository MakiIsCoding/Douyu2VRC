# -*- coding: utf-8 -*-
"""
FFmpeg HLS 转封装 / 实时弹幕合成管线：
  - 自动探测本机可用 ffmpeg.exe 与最佳硬件编码器（NVENC -> QSV -> AMF -> libx264 -> libopenh264）
  - 弹幕关闭时：使用 `-c copy` 零转码将斗鱼 HTTP-FLV（含 2K60 原画）转为 VRChat 友好的标准 HLS (.m3u8 + .ts)
  - 弹幕开启时：通过 stdin 实时喂入 GDI+ 透明 BGRA 弹幕帧，使用 GPU 硬件编码实时合成到视频流中
  - 支持断流自动重连、无缝切换清晰度/弹幕开关、保持 HLS 切片序号单调递增
"""
import glob
import os
import re
import shutil
import subprocess
import threading
import time

from douyu_api import UA


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
HLS_DIR = os.path.join(BASE_DIR, "data", "hls")


def find_ffmpeg():
    """自动查找可用的 ffmpeg.exe。"""
    candidates = [
        os.path.join(BASE_DIR, "tools", "ffmpeg.exe"),
        shutil.which("ffmpeg"),
        r"C:\Program Files\Virtual Desktop Streamer\ffmpeg.exe",
        r"C:\ffmpeg\bin\ffmpeg.exe",
        r"D:\oopz\ffmpeg.exe",
    ]
    # 扫描剪映等常见安装路径
    for pat in (r"D:\JianyingPro\*\ffmpeg.exe", r"C:\Program Files\*\ffmpeg.exe"):
        candidates.extend(glob.glob(pat))

    for c in candidates:
        if c and os.path.isfile(c):
            return c
    return None


def detect_best_encoder(ffmpeg_exe):
    """探测最佳 H.264 编码器。"""
    if not ffmpeg_exe:
        return None
    creationflags = 0x08000000 if os.name == "nt" else 0
    try:
        out = subprocess.check_output(
            [ffmpeg_exe, "-hide_banner", "-encoders"],
            text=True,
            stderr=subprocess.STDOUT,
            timeout=8,
            creationflags=creationflags,
        )
    except Exception:
        return "libx264"

    # 优先 NVIDIA NVENC（低延迟、高画质、几乎不占 CPU）
    for enc in ("h264_nvenc", "h264_qsv", "h264_amf", "libx264", "libopenh264"):
        if re.search(rf"\b{enc}\b", out):
            if enc in ("h264_nvenc", "h264_qsv", "h264_amf"):
                # 快速验证硬件编码器实际可初始化
                test = subprocess.run(
                    [
                        ffmpeg_exe,
                        "-hide_banner",
                        "-loglevel",
                        "error",
                        "-f",
                        "lavfi",
                        "-i",
                        "color=black:s=256x144:d=0.2",
                        "-c:v",
                        enc,
                        "-f",
                        "null",
                        "-",
                    ],
                    capture_output=True,
                    timeout=8,
                    creationflags=creationflags,
                )
                if test.returncode == 0:
                    return enc
            else:
                return enc
    return "libx264"


class StreamPipeline:
    """管理单路斗鱼 -> 本地 HLS 的后台转封装/弹幕叠加进程。"""

    def __init__(self, get_stream_fn, danmaku_renderer, log_fn=print):
        """
        get_stream_fn(): callable -> returns dict from DouyuClient.get_h5_play(...)
        danmaku_renderer: GdiPlusDanmakuRenderer
        """
        self.get_stream_fn = get_stream_fn
        self.renderer = danmaku_renderer
        self.log = log_fn

        self.ffmpeg_exe = find_ffmpeg()
        self.encoder = detect_best_encoder(self.ffmpeg_exe) if self.ffmpeg_exe else None

        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._restart_event = threading.Event()
        self._supervisor_thread = None
        self._proc = None
        self._pipe_stop = threading.Event()
        self._seq_base = 1
        self.generation = 0

        self.danmaku_enabled = False
        self.rid = ""
        self.running = False
        self.state = "idle"  # idle | starting | running | reconnecting | error
        self.last_error = ""
        self.stream_info = {}
        self.started_at = 0.0

    def _clean_hls_dir(self, keep_recent=False):
        os.makedirs(HLS_DIR, exist_ok=True)
        if keep_recent:
            return
        for fn in os.listdir(HLS_DIR):
            p = os.path.join(HLS_DIR, fn)
            try:
                if os.path.isfile(p):
                    os.remove(p)
            except Exception:
                pass

    def _next_seq_number(self):
        self._seq_base += 1
        return self._seq_base

    def start(self, rid, danmaku_enabled=False):
        with self._lock:
            self.rid = str(rid)
            self.danmaku_enabled = bool(danmaku_enabled)
            already_running = self.running and self._supervisor_thread and self._supervisor_thread.is_alive()

        if already_running:
            # 复用唯一的守护线程热切换，彻底杜绝两个 FFmpeg 同时写同一个 HLS 目录
            self.trigger_restart(rid=self.rid, danmaku_enabled=self.danmaku_enabled)
            return

        self.stop()
        self.rid = str(rid)
        self.danmaku_enabled = bool(danmaku_enabled)
        self._stop_event = threading.Event()
        self._restart_event = threading.Event()
        self._clean_hls_dir(keep_recent=False)
        self.running = True
        self.state = "starting"
        self.last_error = ""
        ev = self._stop_event
        self._supervisor_thread = threading.Thread(target=self._supervisor_loop, args=(ev,), daemon=True)
        self._supervisor_thread.start()

    def trigger_restart(self, rid=None, danmaku_enabled=None):
        """切换房间、清晰度或弹幕开关时热重启唯一管线（清理旧切片并递增 generation）。"""
        with self._lock:
            if rid is not None:
                self.rid = str(rid)
            if danmaku_enabled is not None:
                self.danmaku_enabled = bool(danmaku_enabled)
            is_alive = self.running and self._supervisor_thread and self._supervisor_thread.is_alive()

        if not is_alive:
            self.start(self.rid, self.danmaku_enabled)
            return
        self.state = "starting"
        self._restart_event.set()
        self._kill_proc()
        self._clean_hls_dir(keep_recent=False)

    def stop(self):
        self.running = False
        self._stop_event.set()
        self._restart_event.set()
        self._kill_proc()
        t = self._supervisor_thread
        if t and t.is_alive() and t is not threading.current_thread():
            t.join(timeout=3.0)
        self._supervisor_thread = None
        self.state = "idle"

    def _kill_proc(self):
        self._pipe_stop.set()
        with self._lock:
            proc = self._proc
            self._proc = None
        if proc and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=2.5)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

    def _build_ffmpeg_cmd(self, stream_url, rid, with_danmaku, start_seq, gen_id):
        os.makedirs(HLS_DIR, exist_ok=True)
        out_m3u8 = os.path.join(HLS_DIR, "index.m3u8")
        seg_pat = os.path.join(HLS_DIR, f"g{gen_id}_seg_%06d.ts")

        is_hls_src = ".m3u8" in stream_url.lower()
        cmd = [
            self.ffmpeg_exe,
            "-hide_banner",
            "-loglevel",
            "warning",
            "-fflags",
            "+genpts+discardcorrupt",
            "-reconnect",
            "1",
            "-reconnect_delay_max",
            "3",
        ]
        if not is_hls_src:
            cmd += ["-reconnect_streamed", "1"]
        cmd += [
            "-user_agent",
            UA,
            "-headers",
            f"Referer: https://www.douyu.com/{rid}\r\nOrigin: https://www.douyu.com\r\n",
            "-i",
            stream_url,
        ]

        if with_danmaku and self.renderer and self.renderer._initialized:
            w, h, fps = self.renderer.width, self.renderer.height, self.renderer.fps
            cmd += [
                "-f",
                "rawvideo",
                "-pix_fmt",
                "bgra",
                "-s",
                f"{w}x{h}",
                "-r",
                str(fps),
                "-thread_queue_size",
                "64",
                "-i",
                "pipe:0",
                "-filter_complex",
                # 1) 归零视频与弹幕 PTS 并统一 SAR=1:1，兼容横屏 2K/1080p、竖屏 9:16、非方像素流
                # 2) 使用 iw 等比缩放弹幕层，彻底消除拉伸变形
                "[0:v]setpts=PTS-STARTPTS,setsar=1[base0];"
                "[1:v]setpts=PTS-STARTPTS[dm0];"
                f"[dm0][base0]scale2ref=w=iw:h='trunc(iw*{h}/{w}/2)*2'[dm][base];"
                "[base][dm]overlay=x=0:y=16:eof_action=pass:repeatlast=1:shortest=0,format=yuv420p[v]",
                "-map",
                "[v]",
                "-map",
                "0:a?",
                "-af",
                "asetpts=PTS-STARTPTS",
            ]
            enc = self.encoder or "libx264"
            if enc == "h264_nvenc":
                cmd += [
                    "-c:v",
                    "h264_nvenc",
                    "-preset",
                    "p2",
                    "-tune",
                    "ll",
                    "-rc",
                    "vbr",
                    "-cq",
                    "21",
                    "-b:v",
                    "10M",
                    "-maxrate",
                    "16M",
                    "-bufsize",
                    "20M",
                    "-force_key_frames",
                    "expr:gte(t,n_forced*2)",
                    "-forced-idr",
                    "1",
                ]
            elif enc == "h264_qsv":
                cmd += [
                    "-c:v",
                    "h264_qsv",
                    "-preset",
                    "veryfast",
                    "-b:v",
                    "10M",
                    "-maxrate",
                    "15M",
                    "-force_key_frames",
                    "expr:gte(t,n_forced*2)",
                ]
            elif enc == "h264_amf":
                cmd += [
                    "-c:v",
                    "h264_amf",
                    "-quality",
                    "speed",
                    "-b:v",
                    "10M",
                    "-maxrate",
                    "15M",
                    "-force_key_frames",
                    "expr:gte(t,n_forced*2)",
                ]
            elif enc == "libopenh264":
                cmd += [
                    "-c:v",
                    "libopenh264",
                    "-b:v",
                    "8M",
                    "-force_key_frames",
                    "expr:gte(t,n_forced*2)",
                ]
            else:
                cmd += [
                    "-c:v",
                    "libx264",
                    "-preset",
                    "ultrafast",
                    "-tune",
                    "zerolatency",
                    "-crf",
                    "22",
                    "-maxrate",
                    "12M",
                    "-bufsize",
                    "16M",
                    "-force_key_frames",
                    "expr:gte(t,n_forced*2)",
                    "-sc_threshold",
                    "0",
                ]
            cmd += ["-c:a", "aac", "-b:a", "192k", "-ar", "48000"]
        else:
            # 无弹幕：零转码原画直出，极低 CPU/GPU 占用，规整起始时间戳
            cmd += [
                "-map",
                "0:v:0",
                "-map",
                "0:a:0?",
                "-c",
                "copy",
                "-avoid_negative_ts",
                "make_zero",
            ]

        cmd += [
            "-f",
            "hls",
            "-hls_time",
            "2",
            "-hls_list_size",
            "6",
            "-hls_flags",
            "delete_segments+independent_segments+temp_file+discont_start",
            "-start_number",
            str(start_seq),
            "-hls_segment_filename",
            seg_pat,
            out_m3u8,
        ]
        return cmd

    def _danmaku_feeder(self, proc, stop_ev):
        """
        以固定帧间隔 dt = 1/fps 生成弹幕帧并写入管道。
        依赖操作系统管道背压自动与 FFmpeg 消费速率同步（兼容 CDN 初始突发加速且绝不漂移）。
        """
        dt = 1.0 / float(self.renderer.fps)
        stdin = proc.stdin
        if not stdin:
            return
        try:
            while not stop_ev.is_set() and proc.poll() is None:
                frame = self.renderer.render_frame(dt)
                stdin.write(frame)
                stdin.flush()
        except (BrokenPipeError, OSError, ValueError):
            pass
        finally:
            try:
                stdin.close()
            except Exception:
                pass

    def _supervisor_loop(self, stop_ev):
        if not self.ffmpeg_exe:
            self.state = "error"
            self.last_error = "未找到 ffmpeg.exe，请安装 FFmpeg 或将 ffmpeg.exe 放到 tools/ 目录"
            self.log("[错误]", self.last_error)
            return

        creationflags = 0x08000000 if os.name == "nt" else 0
        while not stop_ev.is_set():
            self._restart_event.clear()
            self.state = "starting"
            try:
                with self._lock:
                    cur_rid = self.rid
                    with_dm = self.danmaku_enabled
                info = self.get_stream_fn()
                # 如果在拉取接口期间用户又切换了房间/模式，立刻放弃本次旧结果
                if stop_ev.is_set() or self._restart_event.is_set() or cur_rid != self.rid:
                    continue

                self.stream_info = info
                stream_url = info["url"]
                with self._lock:
                    self.generation += 1
                    gen_id = self.generation
                seq = self._next_seq_number()
                self._clean_hls_dir(keep_recent=False)
                cmd = self._build_ffmpeg_cmd(stream_url, cur_rid, with_dm, seq, gen_id)

                mode_txt = f"弹幕叠加 ({self.encoder})" if with_dm else "原画直出 (零转码)"
                self.log(f"启动推流[G{gen_id}]: 房间={cur_rid} 画质={info.get('rate_name')} 模式={mode_txt}")

                self._pipe_stop = threading.Event()
                proc = subprocess.Popen(
                    cmd,
                    stdin=subprocess.PIPE if with_dm else subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE,
                    creationflags=creationflags,
                )
                with self._lock:
                    self._proc = proc
                self.started_at = time.time()
                self.state = "running"
                self.last_error = ""

                if with_dm:
                    threading.Thread(
                        target=self._danmaku_feeder, args=(proc, self._pipe_stop), daemon=True
                    ).start()

                err_lines = []

                def read_stderr():
                    try:
                        for raw in proc.stderr:
                            line = raw.decode("utf-8", "replace").strip()
                            if line:
                                err_lines.append(line)
                                if len(err_lines) > 20:
                                    err_lines.pop(0)
                    except Exception:
                        pass

                t_err = threading.Thread(target=read_stderr, daemon=True)
                t_err.start()

                proc.wait()
                self._pipe_stop.set()
                t_err.join(timeout=1.0)

                if stop_ev.is_set():
                    break
                if self._restart_event.is_set():
                    # 用户主动切换模式/清晰度/房间，立即重启
                    continue

                tail = " | ".join(err_lines[-3:]) if err_lines else f"exit={proc.returncode}"
                self.last_error = f"拉流中断，正在重连 ({tail[:160]})"
                self.state = "reconnecting"
                self.log("[重连]", self.last_error)
            except Exception as e:
                if stop_ev.is_set():
                    break
                if self._restart_event.is_set():
                    continue
                self.last_error = str(e)
                self.state = "error"
                self.log("[推流异常]", e)

            if not stop_ev.is_set() and not self._restart_event.is_set():
                stop_ev.wait(3.0)

    def get_hls_path(self, filename="index.m3u8"):
        safe = os.path.basename(filename)
        p = os.path.join(HLS_DIR, safe)
        return p if os.path.isfile(p) else None

    def get_status(self):
        m3u8_ready = os.path.isfile(os.path.join(HLS_DIR, "index.m3u8"))
        return {
            "state": self.state,
            "m3u8_ready": m3u8_ready,
            "generation": self.generation,
            "danmaku_enabled": self.danmaku_enabled,
            "encoder": self.encoder or "未检测到",
            "ffmpeg_found": bool(self.ffmpeg_exe),
            "last_error": self.last_error,
            "stream_info": {
                "rate": self.stream_info.get("rate"),
                "rate_name": self.stream_info.get("rate_name", ""),
                "requested_rate": self.stream_info.get("requested_rate"),
                "downgraded": self.stream_info.get("downgraded", False),
                "cdn": self.stream_info.get("cdn", ""),
                "multirates": self.stream_info.get("multirates", []),
                "cdns": self.stream_info.get("cdns", []),
            },
        }
