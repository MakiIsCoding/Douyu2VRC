# -*- coding: utf-8 -*-
"""
Apple Liquid Glass 风格本地 Web 控制台（单页零构建）
"""

INDEX_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>斗鱼 → VRChat · Liquid Glass 控制台</title>
<style>
  :root {
    --text: rgba(255, 255, 255, 0.94);
    --text-2: rgba(235, 242, 255, 0.68);
    --text-3: rgba(220, 230, 255, 0.45);
    --glass-bg: linear-gradient(145deg, rgba(255, 255, 255, 0.115) 0%, rgba(255, 255, 255, 0.04) 100%);
    --glass-bg-strong: linear-gradient(145deg, rgba(255, 255, 255, 0.16) 0%, rgba(255, 255, 255, 0.06) 100%);
    --glass-border: rgba(255, 255, 255, 0.16);
    --glass-border-hi: rgba(255, 255, 255, 0.30);
    --glass-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.28),
                    inset 0 -1px 0 rgba(255, 255, 255, 0.05),
                    0 24px 60px rgba(0, 0, 0, 0.42);
    --accent: #ff7a45;
    --accent-2: #ff9f43;
    --blue: #38bdf8;
    --indigo: #818cf8;
    --green: #34d399;
    --yellow: #fbbf24;
    --red: #f87171;
    --spring: cubic-bezier(0.22, 1, 0.36, 1);
  }

  * { box-sizing: border-box; }

  body {
    margin: 0;
    min-height: 100vh;
    color: var(--text);
    background: #070b14;
    font-family: -apple-system, BlinkMacSystemFont, "SF Pro Display", "SF Pro Text", "Microsoft YaHei UI", "Segoe UI", sans-serif;
    line-height: 1.5;
    -webkit-font-smoothing: antialiased;
    overflow-x: hidden;
  }

  /* Liquid Ambient Mesh Backdrop */
  .ambient {
    position: fixed;
    inset: 0;
    z-index: -1;
    overflow: hidden;
    background:
      radial-gradient(1200px 700px at 12% 8%, rgba(56, 189, 248, 0.24), transparent 60%),
      radial-gradient(900px 680px at 88% 14%, rgba(139, 92, 246, 0.24), transparent 62%),
      radial-gradient(960px 640px at 52% 94%, rgba(255, 122, 69, 0.18), transparent 60%),
      linear-gradient(180deg, #070b14 0%, #0b1120 52%, #080d18 100%);
  }
  .orb {
    position: absolute;
    border-radius: 50%;
    filter: blur(80px);
    opacity: 0.48;
    animation: floatOrb 18s ease-in-out infinite alternate;
  }
  .orb.o1 { width: 420px; height: 420px; left: -90px; top: -80px; background: radial-gradient(circle, #38bdf8, transparent 70%); }
  .orb.o2 { width: 460px; height: 460px; right: -110px; top: 10%; background: radial-gradient(circle, #a855f7, transparent 70%); animation-delay: -6s; }
  .orb.o3 { width: 380px; height: 380px; left: 36%; bottom: -120px; background: radial-gradient(circle, #fb923c, transparent 70%); animation-delay: -11s; }
  @keyframes floatOrb {
    0% { transform: translate(0, 0) scale(1); }
    100% { transform: translate(36px, 28px) scale(1.08); }
  }

  .wrap { max-width: 1120px; margin: 0 auto; padding: 24px 18px 60px; position: relative; }

  /* Floating Glass Header */
  header {
    display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between;
    gap: 12px;
    padding: 14px 20px;
    margin-bottom: 20px;
    border-radius: 999px;
    background: var(--glass-bg);
    border: 1px solid var(--glass-border);
    box-shadow: var(--glass-shadow);
    backdrop-filter: blur(28px) saturate(190%);
    -webkit-backdrop-filter: blur(28px) saturate(190%);
  }
  @media (max-width: 720px) { header { border-radius: 24px; } }

  .brand { display: flex; align-items: center; gap: 12px; }
  .logo-dot {
    width: 34px; height: 34px; border-radius: 12px;
    background: linear-gradient(135deg, #ff7a45 0%, #fb7185 52%, #818cf8 100%);
    box-shadow: inset 0 1px 1px rgba(255,255,255,0.55), 0 8px 20px rgba(255,122,69,0.35);
    display: grid; place-items: center; font-weight: 800; font-size: 15px; color: #fff;
  }
  .brand h1 { margin: 0; font-size: 17px; font-weight: 700; letter-spacing: -0.01em; }

  .pill {
    display: inline-flex; align-items: center; gap: 7px;
    padding: 6px 12px; border-radius: 999px; font-size: 12px; font-weight: 600;
    background: rgba(255, 255, 255, 0.08);
    border: 1px solid rgba(255, 255, 255, 0.14);
    box-shadow: inset 0 1px 0 rgba(255,255,255,0.22);
    color: var(--text-2);
    backdrop-filter: blur(16px);
  }
  .pill.ok { color: #a7f3d0; border-color: rgba(52, 211, 153, 0.42); background: rgba(16, 185, 129, 0.16); }
  .pill.warn { color: #fde68a; border-color: rgba(251, 191, 36, 0.42); background: rgba(245, 158, 11, 0.16); }
  .pill.err { color: #fecaca; border-color: rgba(248, 113, 113, 0.45); background: rgba(239, 68, 68, 0.18); }
  .dot { width: 7px; height: 7px; border-radius: 50%; background: currentColor; box-shadow: 0 0 10px currentColor; }

  /* Grid & Liquid Glass Cards */
  .grid { display: grid; grid-template-columns: 1.22fr 1fr; gap: 18px; }
  @media (max-width: 880px) { .grid { grid-template-columns: 1fr; } }

  .card {
    position: relative;
    background: var(--glass-bg);
    border: 1px solid var(--glass-border);
    border-radius: 24px;
    padding: 20px 22px;
    margin-bottom: 18px;
    box-shadow: var(--glass-shadow);
    backdrop-filter: blur(30px) saturate(190%);
    -webkit-backdrop-filter: blur(30px) saturate(190%);
    transition: border-color 0.25s var(--spring), transform 0.25s var(--spring);
  }
  .card:hover { border-color: rgba(255, 255, 255, 0.23); }

  .card h2 {
    margin: 0 0 14px; font-size: 15.5px; font-weight: 700; letter-spacing: -0.01em;
    display: flex; align-items: center; justify-content: space-between; gap: 8px;
  }
  .sub { color: var(--text-2); font-size: 12.5px; }

  /* VRChat URL Hero Box */
  .vrc-box {
    display: flex; gap: 10px; align-items: center; flex-wrap: wrap;
    background: rgba(5, 10, 22, 0.42);
    border: 1px solid rgba(255, 255, 255, 0.14);
    box-shadow: inset 0 2px 10px rgba(0, 0, 0, 0.35), inset 0 1px 0 rgba(255,255,255,0.08);
    border-radius: 16px;
    padding: 10px 12px;
    margin: 10px 0;
  }
  .vrc-url {
    flex: 1; min-width: 220px;
    font-family: "SF Mono", Consolas, monospace; font-size: 15px; font-weight: 600;
    color: #bae6fd; word-break: break-all; user-select: all;
    padding: 2px 4px;
  }

  .row { display: flex; gap: 9px; align-items: center; flex-wrap: wrap; }

  /* Glass Inputs & Selects */
  input[type="text"], textarea, select {
    background: rgba(6, 11, 24, 0.45);
    color: var(--text);
    border: 1px solid rgba(255, 255, 255, 0.15);
    box-shadow: inset 0 1px 4px rgba(0, 0, 0, 0.35);
    border-radius: 13px;
    padding: 10px 14px;
    font-size: 13.5px;
    outline: none;
    transition: border-color 0.2s, box-shadow 0.2s, background 0.2s;
  }
  input[type="text"]:focus, textarea:focus, select:focus {
    border-color: rgba(125, 211, 252, 0.65);
    background: rgba(10, 18, 36, 0.62);
    box-shadow: 0 0 0 3px rgba(56, 189, 248, 0.18);
  }
  select option { background: #0f172a; color: #f8fafc; }
  .grow { flex: 1; min-width: 160px; }

  /* Liquid Glass Buttons */
  button {
    cursor: pointer;
    border: 1px solid rgba(255, 255, 255, 0.18);
    background: linear-gradient(180deg, rgba(255,255,255,0.14) 0%, rgba(255,255,255,0.06) 100%);
    box-shadow: inset 0 1px 0 rgba(255,255,255,0.28), 0 6px 18px rgba(0,0,0,0.22);
    color: var(--text);
    border-radius: 13px;
    padding: 9px 15px;
    font-size: 13px;
    font-weight: 600;
    backdrop-filter: blur(14px);
    transition: all 0.2s var(--spring);
  }
  button:hover {
    transform: translateY(-1px);
    border-color: rgba(255, 255, 255, 0.34);
    background: linear-gradient(180deg, rgba(255,255,255,0.22) 0%, rgba(255,255,255,0.10) 100%);
  }
  button:active { transform: translateY(0) scale(0.98); }

  button.primary {
    background: linear-gradient(135deg, rgba(255,122,69,0.92), rgba(244,63,94,0.86));
    border-color: rgba(255, 180, 150, 0.5);
    box-shadow: inset 0 1px 0 rgba(255,255,255,0.42), 0 10px 24px rgba(255,107,69,0.32);
    color: #fff;
  }
  button.primary:hover { filter: brightness(1.08); }

  button.blue {
    background: linear-gradient(135deg, rgba(56,189,248,0.88), rgba(99,102,241,0.88));
    border-color: rgba(186, 230, 253, 0.5);
    box-shadow: inset 0 1px 0 rgba(255,255,255,0.42), 0 10px 24px rgba(56,189,248,0.28);
    color: #fff;
  }
  button.blue:hover { filter: brightness(1.08); }

  button.danger {
    color: #fecaca;
    border-color: rgba(248, 113, 113, 0.38);
    background: rgba(239, 68, 68, 0.14);
  }
  button.sm { padding: 6px 11px; font-size: 12px; border-radius: 10px; }

  /* Favorite Room Chips */
  .fav-list { display: flex; flex-wrap: wrap; gap: 7px; margin-top: 10px; }
  .fav-chip {
    display: inline-flex; align-items: center; gap: 6px;
    padding: 5px 11px; border-radius: 999px; font-size: 12px; font-weight: 600;
    background: rgba(255, 255, 255, 0.08); border: 1px solid rgba(255, 255, 255, 0.14);
    color: var(--text); cursor: pointer; transition: 0.18s var(--spring);
  }
  .fav-chip:hover { background: rgba(255,255,255,0.16); transform: translateY(-1px); }
  .fav-chip .x { opacity: 0.55; font-size: 13px; padding: 0 2px; }
  .fav-chip .x:hover { opacity: 1; color: var(--red); }

  /* Quality Segmented Glass Buttons */
  .rate-list { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 9px; }
  .rate-btn {
    padding: 8px 14px; border-radius: 13px; font-size: 13px;
    background: rgba(255, 255, 255, 0.06);
    border: 1px solid rgba(255, 255, 255, 0.14);
    color: var(--text);
  }
  .rate-btn.active {
    background: linear-gradient(135deg, rgba(255,122,69,0.32), rgba(244,63,94,0.22));
    border-color: rgba(255, 155, 110, 0.72);
    color: #fff;
    box-shadow: inset 0 1px 0 rgba(255,255,255,0.35), 0 0 20px rgba(255,122,69,0.22);
  }
  .rate-btn .bit { font-size: 11px; color: var(--text-2); margin-left: 5px; }

  /* Glass Alerts */
  .alert {
    margin-top: 11px; padding: 10px 13px; border-radius: 13px; font-size: 12.5px;
    background: rgba(251, 191, 36, 0.13); border: 1px solid rgba(251, 191, 36, 0.34); color: #fef08a;
    backdrop-filter: blur(12px);
  }
  .alert.err { background: rgba(239, 68, 68, 0.15); border-color: rgba(248, 113, 113, 0.38); color: #fecaca; }
  .alert.ok { background: rgba(16, 185, 129, 0.15); border-color: rgba(52, 211, 153, 0.38); color: #a7f3d0; }

  /* Apple Liquid Glass Toggle Switch */
  .switch-wrap {
    display: flex; align-items: center; justify-content: space-between; gap: 12px;
    padding: 13px 15px;
    background: rgba(255, 255, 255, 0.06);
    border: 1px solid rgba(255, 255, 255, 0.13);
    box-shadow: inset 0 1px 0 rgba(255,255,255,0.18);
    border-radius: 16px;
  }
  .switch { position: relative; width: 54px; height: 30px; flex-shrink: 0; }
  .switch input { opacity: 0; width: 0; height: 0; }
  .slider {
    position: absolute; inset: 0;
    background: rgba(255, 255, 255, 0.16);
    border: 1px solid rgba(255, 255, 255, 0.2);
    border-radius: 999px; cursor: pointer;
    transition: all 0.28s var(--spring);
    box-shadow: inset 0 2px 6px rgba(0, 0, 0, 0.32);
  }
  .slider:before {
    content: ""; position: absolute; width: 24px; height: 24px; left: 2px; top: 2px;
    background: linear-gradient(180deg, #ffffff 0%, #e2e8f0 100%);
    border-radius: 50%;
    box-shadow: 0 3px 10px rgba(0, 0, 0, 0.35);
    transition: transform 0.28s var(--spring);
  }
  .switch input:checked + .slider {
    background: linear-gradient(135deg, #34d399, #10b981);
    border-color: rgba(167, 243, 208, 0.55);
    box-shadow: inset 0 1px 4px rgba(0,0,0,0.18), 0 0 18px rgba(52,211,153,0.35);
  }
  .switch input:checked + .slider:before { transform: translateX(24px); }

  .mini-checks { display: flex; flex-wrap: wrap; gap: 14px; margin-top: 11px; }
  .mini-check {
    display: inline-flex; align-items: center; gap: 6px;
    font-size: 12.5px; color: var(--text-2); cursor: pointer; user-select: none;
  }
  .mini-check input { accent-color: var(--blue); width: 15px; height: 15px; }

  /* Sliders */
  .sliders { display: grid; grid-template-columns: 1fr 1fr; gap: 12px 16px; margin-top: 14px; }
  .sl-item label { display: flex; justify-content: space-between; font-size: 12px; color: var(--text-2); margin-bottom: 5px; }
  .sl-item input[type="range"] {
    width: 100%; height: 6px; border-radius: 999px;
    accent-color: #38bdf8; cursor: pointer;
  }

  /* Danmaku Feed */
  .dm-feed {
    height: 235px; overflow-y: auto;
    background: rgba(5, 10, 22, 0.42);
    border: 1px solid rgba(255, 255, 255, 0.12);
    box-shadow: inset 0 2px 10px rgba(0,0,0,0.35);
    border-radius: 16px; padding: 10px 12px; font-size: 13px; margin-top: 12px;
  }
  .dm-feed::-webkit-scrollbar { width: 6px; }
  .dm-feed::-webkit-scrollbar-thumb { background: rgba(255,255,255,0.2); border-radius: 999px; }
  .dm-line { padding: 4px 0; border-bottom: 1px solid rgba(255,255,255,0.05); word-break: break-all; }
  .dm-time { color: var(--text-3); font-size: 11px; margin-right: 6px; font-family: monospace; }
  .dm-user { color: #7dd3fc; font-weight: 600; margin-right: 6px; }
  .dm-sc { background: rgba(251,191,36,0.14); border-radius: 8px; padding: 4px 7px; margin: 3px 0; }

  video {
    width: 100%; max-height: 360px; background: #000; border-radius: 16px;
    margin-top: 12px; border: 1px solid rgba(255, 255, 255, 0.16);
    box-shadow: 0 16px 40px rgba(0,0,0,0.5);
  }
  details { margin-top: 12px; }
  summary { cursor: pointer; color: var(--text-2); font-size: 12.5px; user-select: none; }

  .toast {
    position: fixed; right: 24px; bottom: 24px;
    background: rgba(15, 23, 42, 0.78); color: #fff;
    border: 1px solid rgba(255, 255, 255, 0.24);
    box-shadow: inset 0 1px 0 rgba(255,255,255,0.28), 0 16px 40px rgba(0,0,0,0.5);
    backdrop-filter: blur(24px) saturate(180%);
    padding: 11px 18px; border-radius: 999px;
    font-size: 13px; font-weight: 600;
    opacity: 0; transform: translateY(14px) scale(0.96);
    transition: all 0.25s var(--spring); pointer-events: none; z-index: 99;
  }
  .toast.show { opacity: 1; transform: translateY(0) scale(1); }
</style>
</head>
<body>
<div class="ambient">
  <div class="orb o1"></div>
  <div class="orb o2"></div>
  <div class="orb o3"></div>
</div>

<div class="wrap">
  <header>
    <div class="brand">
      <div class="logo-dot">DY</div>
      <h1>斗鱼 → VRChat</h1>
      <span id="streamBadge" class="pill"><span class="dot"></span>连接中…</span>
    </div>
    <div class="row">
      <span id="encoderBadge" class="pill">编码器: 检测中</span>
      <span id="dmConnBadge" class="pill">弹幕: 连接中</span>
    </div>
  </header>

  <!-- VRChat 播放地址主卡片 -->
  <div class="card">
    <h2>
      <span>VRChat 播放地址</span>
      <span id="readyHint" class="sub">等待切片就绪…</span>
    </h2>
    <div class="vrc-box">
      <div id="vrcUrl" class="vrc-url">http://127.0.0.1:8888/m3u8</div>
      <select id="ipSelect" onchange="switchIp()" title="若电脑有多网卡/VPN，可切换局域网 IP"></select>
      <button class="primary" onclick="copyVrcUrl()">一键复制</button>
      <button onclick="togglePreview()">本机预览</button>
    </div>
    <div class="sub">
      填入 VRChat 视频播放器（ProTV / VizVid / YamaPlayer 等）即可流畅观看；支持横屏 2K60、竖屏与无音轨直播间，切换清晰度或弹幕开关无需更换地址。
    </div>
    <div id="previewBox" style="display:none;">
      <video id="previewVideo" controls playsinline muted></video>
      <div class="row" style="margin-top:8px;">
        <button class="sm" onclick="startPreview()">刷新预览画面</button>
        <span class="sub">（预览默认静音，点击播放器音量键可开启声音）</span>
      </div>
    </div>
  </div>

  <div class="grid">
    <!-- 左栏：直播间 + 清晰度 + 浏览器登录 -->
    <div>
      <div class="card">
        <h2>
          <span>直播间 & 清晰度</span>
          <span id="roomMeta" class="sub"></span>
        </h2>
        <div class="row">
          <input id="roomInput" class="grow" type="text" placeholder="输入房间号、短号或任意斗鱼链接（如 6657 / 9999）">
          <button class="primary" onclick="switchRoom()">切换</button>
          <button onclick="saveFavorite()" title="收藏当前直播间">★ 收藏</button>
        </div>

        <div id="favList" class="fav-list"></div>

        <div style="margin-top:15px;">
          <div class="sub">清晰度选择（登录后可解锁 2K / 原画）：</div>
          <div id="rateList" class="rate-list">
            <span class="sub">加载清晰度列表中…</span>
          </div>
          <div id="downgradeWarn" class="alert" style="display:none;"></div>
          <div id="streamErr" class="alert err" style="display:none;"></div>
        </div>

        <div class="row" style="margin-top:14px;">
          <span class="sub">线路：</span>
          <select id="cdnSelect" onchange="switchCdn()">
            <option value="">自动最优线路</option>
          </select>
          <button class="sm" onclick="refreshStream()">重连拉流</button>
        </div>
      </div>

      <div class="card">
        <h2>
          <span>浏览器登录状态</span>
          <span id="loginBadge" class="pill">未登录</span>
        </h2>
        <div id="loginMsg" class="sub" style="margin-bottom:12px;">
          未登录时斗鱼会限制最高画质，登录账号后即可解锁 2K / 原画 60 帧。
        </div>
        <div class="row">
          <button class="blue" onclick="openBrowserLogin()">打开浏览器登录斗鱼（推荐）</button>
          <button onclick="autoReadBrowser()">自动读取浏览器</button>
          <button class="danger" id="logoutBtn" style="display:none;" onclick="logoutCookie()">退出</button>
        </div>
        <div id="loginAlert" class="alert" style="display:none;"></div>

        <details>
          <summary>高级选项：手动粘贴浏览器 Cookie</summary>
          <div style="margin-top:9px;">
            <textarea id="cookieInput" rows="3" style="width:100%;" placeholder="在浏览器打开 douyu.com → F12 → 网络(Network) → 复制任意请求头中的 Cookie"></textarea>
            <div class="row" style="margin-top:8px;">
              <button class="primary sm" onclick="saveManualCookie()">保存 Cookie 并刷新画质</button>
            </div>
          </div>
        </details>
      </div>
    </div>

    <!-- 右栏：弹幕开关 + 样式调节 + 实时弹幕 -->
    <div>
      <div class="card">
        <h2>
          <span>实时弹幕叠加</span>
          <span id="dmCount" class="sub">已收到 0 条</span>
        </h2>

        <div class="switch-wrap">
          <div>
            <div style="font-weight:700;font-size:14px;">在 VRChat 画面中显示弹幕</div>
            <div class="sub" id="dmModeDesc">已关闭：零转码原画直出</div>
          </div>
          <label class="switch">
            <input type="checkbox" id="dmToggle" onchange="toggleDanmaku()">
            <span class="slider"></span>
          </label>
        </div>

        <div class="mini-checks">
          <label class="mini-check">
            <input type="checkbox" id="chkDedupe" checked onchange="updateDmOptions()"> 防刷屏去重
          </label>
          <label class="mini-check">
            <input type="checkbox" id="chkGifts" onchange="updateDmOptions()"> 列表显示礼物提示
          </label>
        </div>

        <div class="sliders">
          <div class="sl-item">
            <label><span>弹幕字号</span><span id="valFont">30px</span></label>
            <input type="range" id="slFont" min="18" max="50" value="30" oninput="updateDmStyle()">
          </div>
          <div class="sl-item">
            <label><span>不透明度</span><span id="valOpacity">90%</span></label>
            <input type="range" id="slOpacity" min="30" max="100" value="90" oninput="updateDmStyle()">
          </div>
          <div class="sl-item">
            <label><span>滚动速度</span><span id="valSpeed">1.0x</span></label>
            <input type="range" id="slSpeed" min="60" max="180" value="100" oninput="updateDmStyle()">
          </div>
          <div class="sl-item">
            <label><span>显示区域</span><span id="valArea">95%</span></label>
            <input type="range" id="slArea" min="30" max="100" value="95" oninput="updateDmStyle()">
          </div>
        </div>

        <div class="row" style="margin-top:12px;">
          <button class="sm" onclick="sendTestDanmaku()">发一条测试弹幕</button>
          <span class="sub">样式实时生效，无需重启画面</span>
        </div>

        <div id="dmFeed" class="dm-feed">
          <div class="sub">等待直播间弹幕…</div>
        </div>
      </div>
    </div>
  </div>
</div>

<div id="toast" class="toast"></div>

<script src="https://cdn.jsdelivr.net/npm/hls.js@1.5.17/dist/hls.min.js"></script>
<script>
let lastState = null;
let hlsPlayer = null;
let styleTimer = null;
let roomInputDirty = false;
let previewGen = -1;

document.getElementById('roomInput').addEventListener('input', () => { roomInputDirty = true; });
document.getElementById('roomInput').addEventListener('keydown', (e) => {
  if (e.key === 'Enter') switchRoom();
});

function toast(msg) {
  const el = document.getElementById('toast');
  el.textContent = msg;
  el.classList.add('show');
  clearTimeout(el._t);
  el._t = setTimeout(() => el.classList.remove('show'), 2600);
}

async function api(path, body) {
  const opts = body !== undefined
    ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }
    : { method: 'GET' };
  const r = await fetch(path, opts);
  return await r.json();
}

function copyVrcUrl() {
  const url = document.getElementById('vrcUrl').textContent.trim();
  if (navigator.clipboard) {
    navigator.clipboard.writeText(url).then(() => toast('已复制 VRC 地址：' + url));
  } else {
    const ta = document.createElement('textarea');
    ta.value = url; document.body.appendChild(ta); ta.select();
    document.execCommand('copy'); document.body.removeChild(ta);
    toast('已复制 VRC 地址');
  }
}

async function switchIp() {
  const ip = document.getElementById('ipSelect').value;
  await api('/api/ip', { ip });
  pollState();
}

function resetPreviewForSwitch() {
  if (hlsPlayer) { hlsPlayer.destroy(); hlsPlayer = null; }
  const video = document.getElementById('previewVideo');
  if (video) { video.removeAttribute('src'); video.load(); }
  if (document.getElementById('previewBox').style.display !== 'none') {
    previewGen = -2; // 等待新流生成后自动挂载
  }
}

async function switchRoom(roomOverride) {
  const room = (roomOverride !== undefined ? String(roomOverride) : document.getElementById('roomInput').value).trim();
  if (!room) return toast('请输入房间号或链接');
  roomInputDirty = false;
  resetPreviewForSwitch();
  toast('正在切换直播间…');
  const res = await api('/api/room', { room });
  if (!res.ok) toast('切换失败: ' + (res.error || '未知错误'));
  else toast('已切换到 ' + (res.anchor ? res.anchor + ' (' + res.input + ')' : '房间 ' + res.rid));
  pollState();
}

async function saveFavorite() {
  const res = await api('/api/favorites/add', {});
  if (res.ok) toast('已收藏当前直播间');
  pollState();
}

async function removeFavorite(room, ev) {
  ev.stopPropagation();
  await api('/api/favorites/remove', { room });
  pollState();
}

async function selectRate(rate) {
  resetPreviewForSwitch();
  toast('正在切换清晰度…');
  const res = await api('/api/quality', { rate });
  if (!res.ok) toast(res.error || '切换失败');
  pollState();
}

async function switchCdn() {
  const cdn = document.getElementById('cdnSelect').value;
  resetPreviewForSwitch();
  toast('正在切换线路…');
  await api('/api/quality', { cdn });
  pollState();
}

async function refreshStream() {
  resetPreviewForSwitch();
  toast('正在重新拉流…');
  await api('/api/restart', {});
  pollState();
}

async function openBrowserLogin() {
  const res = await api('/api/auth/browser_login', {});
  const box = document.getElementById('loginAlert');
  box.style.display = 'block';
  box.className = 'alert ' + (res.ok ? 'ok' : 'err');
  box.textContent = res.message || '';
  if (res.ok) toast('已弹出斗鱼登录窗口，请完成登录');
}

async function autoReadBrowser() {
  toast('正在尝试读取浏览器登录态…');
  const res = await api('/api/auth/auto_read', {});
  const box = document.getElementById('loginAlert');
  box.style.display = 'block';
  box.className = 'alert ' + (res.ok ? 'ok' : '');
  box.textContent = res.message || '';
  pollState();
}

async function saveManualCookie() {
  const cookie = document.getElementById('cookieInput').value.trim();
  if (!cookie) return toast('请先粘贴 Cookie');
  const res = await api('/api/auth/cookie', { cookie });
  toast(res.message || (res.ok ? '已保存' : '保存失败'));
  if (res.ok) document.getElementById('cookieInput').value = '';
  pollState();
}

async function logoutCookie() {
  await api('/api/auth/logout', {});
  toast('已清除登录态');
  pollState();
}

async function toggleDanmaku() {
  const enabled = document.getElementById('dmToggle').checked;
  resetPreviewForSwitch();
  toast(enabled ? '开启弹幕叠加（GPU 硬件编码）…' : '关闭弹幕（切换零转码原画直出）…');
  await api('/api/danmaku/toggle', { enabled });
  pollState();
}

async function updateDmOptions() {
  await api('/api/danmaku/options', {
    dedupe_enabled: document.getElementById('chkDedupe').checked,
    show_gifts: document.getElementById('chkGifts').checked,
  });
}

function updateDmStyle() {
  const font_size = Number(document.getElementById('slFont').value);
  const opacity = Number(document.getElementById('slOpacity').value) / 100;
  const speed_scale = Number(document.getElementById('slSpeed').value) / 100;
  const area_ratio = Number(document.getElementById('slArea').value) / 100;
  document.getElementById('valFont').textContent = font_size + 'px';
  document.getElementById('valOpacity').textContent = Math.round(opacity * 100) + '%';
  document.getElementById('valSpeed').textContent = speed_scale.toFixed(1) + 'x';
  document.getElementById('valArea').textContent = Math.round(area_ratio * 100) + '%';
  clearTimeout(styleTimer);
  styleTimer = setTimeout(() => {
    api('/api/danmaku/style', { font_size, opacity, speed_scale, area_ratio });
  }, 150);
}

async function sendTestDanmaku() {
  await api('/api/danmaku/test', {});
  toast('已发送测试弹幕');
}

function togglePreview() {
  const box = document.getElementById('previewBox');
  if (box.style.display === 'none') {
    box.style.display = 'block';
    startPreview();
  } else {
    box.style.display = 'none';
    if (hlsPlayer) { hlsPlayer.destroy(); hlsPlayer = null; }
  }
}

function startPreview() {
  const video = document.getElementById('previewVideo');
  const src = '/m3u8?t=' + Date.now();
  if (lastState && lastState.stream) previewGen = lastState.stream.generation || 0;
  if (hlsPlayer) { hlsPlayer.destroy(); hlsPlayer = null; }
  if (window.Hls && Hls.isSupported()) {
    hlsPlayer = new Hls({ lowLatencyMode: false, liveSyncDurationCount: 2, liveMaxLatencyDurationCount: 5 });
    hlsPlayer.loadSource(src);
    hlsPlayer.attachMedia(video);
    hlsPlayer.on(Hls.Events.MANIFEST_PARSED, () => video.play().catch(() => {}));
  } else if (video.canPlayType('application/vnd.apple.mpegurl')) {
    video.src = src;
    video.play().catch(() => {});
  } else {
    toast('当前浏览器不支持 HLS 预览，请直接使用 VRChat 播放');
  }
}

function esc(t) {
  return String(t).replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
}

function renderState(s) {
  lastState = s;
  document.getElementById('vrcUrl').textContent = s.vrc_url;

  // Multi-IP selector
  const ipSel = document.getElementById('ipSelect');
  const ips = s.available_ips || [];
  const ipKey = ips.join(',') + '|' + s.selected_ip;
  if (ipSel._key !== ipKey) {
    ipSel._key = ipKey;
    ipSel.innerHTML = ips.map(ip => `<option value="${ip}" ${ip === s.selected_ip ? 'selected' : ''}>IP: ${ip}</option>`).join('');
  }

  // Stream badge
  const sb = document.getElementById('streamBadge');
  const st = s.stream.state;
  const ready = s.stream.m3u8_ready;
  if (st === 'running' && ready) {
    sb.className = 'pill ok';
    sb.innerHTML = '<span class="dot"></span>推流正常 · ' + esc(s.stream.stream_info.rate_name || '');
    document.getElementById('readyHint').textContent = 'HLS 切片已就绪，VRChat 可直接播放';
    const curGen = s.stream.generation || 0;
    if (document.getElementById('previewBox').style.display !== 'none' && previewGen !== -1 && curGen !== previewGen) {
      startPreview();
    }
  } else if (st === 'starting' || st === 'reconnecting' || (st === 'running' && !ready)) {
    sb.className = 'pill warn';
    sb.innerHTML = '<span class="dot"></span>正在拉流缓冲…';
    document.getElementById('readyHint').textContent = '正在生成首段 HLS 切片（约 2~4 秒）…';
  } else if (st === 'error') {
    sb.className = 'pill err';
    sb.innerHTML = '<span class="dot"></span>拉流异常';
    document.getElementById('readyHint').textContent = '请确认房间是否开播或查看下方提示';
  } else {
    sb.className = 'pill';
    sb.innerHTML = '<span class="dot"></span>待机';
  }

  document.getElementById('encoderBadge').textContent = '编码器: ' + (s.stream.encoder || '无');

  // Danmaku badge
  const db = document.getElementById('dmConnBadge');
  if (s.danmaku.connected) {
    db.className = 'pill ok';
    db.innerHTML = '<span class="dot"></span>弹幕已连接';
  } else {
    db.className = 'pill';
    db.innerHTML = '<span class="dot"></span>弹幕连接中';
  }
  document.getElementById('dmCount').textContent = '已收到 ' + s.danmaku.total_count + ' 条';

  // Room info
  if (!roomInputDirty && document.activeElement !== document.getElementById('roomInput')) {
    document.getElementById('roomInput').value = s.room.input || s.room.rid || '';
  }
  const meta = [s.room.anchor, s.room.title].filter(Boolean).join(' · ');
  document.getElementById('roomMeta').textContent = meta ? `${meta} (RID:${s.room.rid})` : `RID: ${s.room.rid}`;

  // Favorites
  const favBox = document.getElementById('favList');
  const favs = s.config.favorites || [];
  const favKey = JSON.stringify(favs);
  if (favBox._key !== favKey) {
    favBox._key = favKey;
    favBox.innerHTML = favs.map(f =>
      `<span class="fav-chip" onclick="switchRoom('${esc(f.room)}')">★ ${esc(f.label || f.room)}<span class="x" onclick="removeFavorite('${esc(f.room)}', event)">×</span></span>`
    ).join('');
  }

  // Rates
  const si = s.stream.stream_info || {};
  const mrs = si.multirates || [];
  const rateBox = document.getElementById('rateList');
  if (mrs.length) {
    rateBox.innerHTML = mrs.map(mr => {
      const active = Number(mr.rate) === Number(si.rate);
      const bitTxt = mr.bit ? (mr.bit >= 1000 ? (mr.bit / 1000).toFixed(1) + 'M' : mr.bit + 'K') : '';
      return `<button class="rate-btn ${active ? 'active' : ''}" onclick="selectRate(${mr.rate})">${esc(mr.name)}<span class="bit">${bitTxt}</span></button>`;
    }).join('');
  } else {
    rateBox.innerHTML = '<span class="sub">暂无可选清晰度（可能未开播或正在获取）</span>';
  }

  // Downgrade warning
  const dw = document.getElementById('downgradeWarn');
  if (si.downgraded && !s.auth.logged_in) {
    dw.style.display = 'block';
    dw.textContent = `当前请求的高画质被斗鱼降级为「${si.rate_name}」，因为尚未登录斗鱼账号。点击下方「打开浏览器登录斗鱼」即可解锁 2K / 原画！`;
  } else if (si.downgraded) {
    dw.style.display = 'block';
    dw.textContent = `斗鱼实际返回清晰度为「${si.rate_name}」（部分超高清档位可能需要大会员或主播端支持）。`;
  } else {
    dw.style.display = 'none';
  }

  // Stream error
  const se = document.getElementById('streamErr');
  if (s.stream.last_error) {
    se.style.display = 'block';
    se.textContent = s.stream.last_error;
  } else {
    se.style.display = 'none';
  }

  // CDNs
  const cdnSel = document.getElementById('cdnSelect');
  const cdns = si.cdns || [];
  const curCdn = s.config.cdn || '';
  const key = cdns.map(c => c.cdn).join(',') + '|' + curCdn;
  if (cdnSel._key !== key) {
    cdnSel._key = key;
    cdnSel.innerHTML = '<option value="">自动最优线路</option>' +
      cdns.map(c => `<option value="${esc(c.cdn)}" ${c.cdn === curCdn ? 'selected' : ''}>${esc(c.name)} (${esc(c.cdn)})</option>`).join('');
  }

  // Auth
  const lb = document.getElementById('loginBadge');
  const lm = document.getElementById('loginMsg');
  const loBtn = document.getElementById('logoutBtn');
  if (s.auth.logged_in) {
    lb.className = 'pill ok';
    lb.innerHTML = '<span class="dot"></span>已登录：' + esc(s.auth.nickname || s.auth.uid);
    lm.textContent = '登录态来源：' + (s.auth.source || '已保存') + '（已解锁登录画质）';
    loBtn.style.display = 'inline-block';
  } else {
    lb.className = 'pill warn';
    lb.innerHTML = '<span class="dot"></span>未登录';
    lm.textContent = '未登录时斗鱼会限制最高画质，登录账号后即可正常选择 2K / 原画。';
    loBtn.style.display = 'none';
  }
  if (s.auth.browser_login && s.auth.browser_login.status === 'waiting') {
    const la = document.getElementById('loginAlert');
    la.style.display = 'block';
    la.className = 'alert ok';
    la.textContent = s.auth.browser_login.message;
  }

  // Danmaku switch & options
  document.getElementById('dmToggle').checked = !!s.stream.danmaku_enabled;
  document.getElementById('dmModeDesc').textContent = s.stream.danmaku_enabled
    ? `已开启：${s.stream.encoder} 实时合成滚动弹幕到 VRC 画面`
    : '已关闭：零转码原画直出（几乎不占 CPU/GPU）';

  // Feed
  const feed = document.getElementById('dmFeed');
  const list = s.danmaku.recent || [];
  if (list.length) {
    const atBottom = feed.scrollTop + feed.clientHeight >= feed.scrollHeight - 28;
    feed.innerHTML = list.map(d => {
      const rgb = `rgb(${d.color[0]},${d.color[1]},${d.color[2]})`;
      const cls = d.kind === 'sc' ? 'dm-line dm-sc' : 'dm-line';
      return `<div class="${cls}"><span class="dm-time">${esc(d.time)}</span><span class="dm-user">${esc(d.user)}:</span><span style="color:${rgb}">${esc(d.text)}</span></div>`;
    }).join('');
    if (atBottom) feed.scrollTop = feed.scrollHeight;
  }
}

async function pollState() {
  try {
    const s = await api('/api/status');
    renderState(s);
  } catch (e) {}
}

api('/api/status').then(s => {
  renderState(s);
  const st = s.config.danmaku_style || {};
  if (st.font_size) { document.getElementById('slFont').value = st.font_size; document.getElementById('valFont').textContent = st.font_size + 'px'; }
  if (st.opacity) { document.getElementById('slOpacity').value = Math.round(st.opacity * 100); document.getElementById('valOpacity').textContent = Math.round(st.opacity * 100) + '%'; }
  if (st.speed_scale) { document.getElementById('slSpeed').value = Math.round(st.speed_scale * 100); document.getElementById('valSpeed').textContent = Number(st.speed_scale).toFixed(1) + 'x'; }
  if (st.area_ratio) { document.getElementById('slArea').value = Math.round(st.area_ratio * 100); document.getElementById('valArea').textContent = Math.round(st.area_ratio * 100) + '%'; }
  document.getElementById('chkDedupe').checked = s.config.dedupe_enabled !== false;
  document.getElementById('chkGifts').checked = !!s.config.show_gifts;
}).catch(() => {});

setInterval(pollState, 1500);
</script>
</body>
</html>
"""
