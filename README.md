# Douyu2VRC — 斗鱼直播间 → VRChat（2K60 原画 + 实时弹幕）

> 专为 VRChat 玩家打造的一键式斗鱼直播推流工具。**零基础小白友好、免安装任何环境、双击即用**，支持登录解锁 **2K60 / 原画** 清晰度，以及 **GPU 硬件加速实时滚动弹幕叠加**。

---

## 📸 效果展示

### VRChat 影厅内实机效果（2K 超高清 + 实时滚动弹幕）
![VRChat 影厅实机效果](assets/vrc_preview.jpg)

### Apple Liquid Glass 网页控制台（一键切画质 / 开关弹幕）
![Apple Liquid Glass 网页控制台](assets/webui_preview.png)

---

## ✨ 核心特性

- **开箱即用（小白零门槛）**：Release 整合包内置便携版 Python + FFmpeg + Node.js，解压后直接双击 `Start.bat`，自动打开浏览器控制台，**无需安装任何软件或配置环境变量**。
- **Apple Liquid Glass 网页控制台**：支持在浏览器中直接切房间（支持短号如 `6657`、真实号或任意斗鱼链接）、收藏常用直播间、切换清晰度与线路、多网卡 IP 选择、本机实时预览画面。
- **浏览器登录态同步，解锁 2K / 原画 60 帧**：
  - 一键弹出 Edge / Chrome 独立斗鱼登录窗口，扫码登录后自动同步 Cookie 并本地持久化（下次无需重登）；
  - 同时支持自动读取 Firefox 登录态或手动粘贴 Cookie。
- **实时弹幕叠加 + 自由开关**：
  - **关闭弹幕**：`-c copy` 零转码原画直出，几乎不占 CPU/GPU；
  - **开启弹幕**：直连斗鱼弹幕 WebSocket，基于 Windows 原生 GDI+ 渲染抗锯齿黑描边滚动弹幕，通过 GPU（NVENC / QSV / AMF，无独显自动回退 libx264）实时合成到 VRChat 画面；
  - 支持防刷屏去重、醒目留言高亮、字号/透明度/速度/显示区域实时滑块调节。
- **VRChat 流畅兼容**：标准 2 秒独立关键帧 HLS（`.m3u8` + `.ts`），自动归零时间戳并隔离每代切片，完美适配横屏 2K/1080p、9:16 竖屏、无音轨流，兼容 ProTV / VizVid / YamaPlayer 等主流 VRC 播放器。

---

## 🚀 小白三步上手（无需任何电脑基础）

1. **下载整合包**：前往右侧 **[Releases](../../releases)** 页面，下载最新的 **`Douyu2VRC-Windows-Portable.zip`** 并解压到任意文件夹（建议路径不含特殊符号）。
2. **双击启动**：进入解压后的文件夹，直接双击 **`Start.bat`**。
   - 程序会自动弹出一个黑色服务窗口（观看期间不要关闭它），并自动打开浏览器控制台 `http://127.0.0.1:8888/`。
3. **填进 VRChat**：
   - 在控制台点击 **「打开浏览器登录斗鱼」**（扫码登录一次即可解锁 2K / 原画清晰度）；
   - 输入你想看的房间号（如 `6657`），按需打开或关闭 **弹幕开关**；
   - 点击顶部 **「一键复制」**，把 `http://<你的局域网IP>:8888/m3u8` 粘贴到 VRChat 视频播放器即可观看！

---

## 💡 常见问题

- **Q：VRChat 里打不开 / 一直转圈，但本机预览正常？**  
  A：一般是 Windows 防火墙拦截了 `8888` 端口。首次启动弹窗请勾选「专用网络」并允许访问；如已误点取消，可用管理员身份运行 PowerShell 执行：
  ```powershell
  netsh advfirewall firewall add rule name=DouyuForVRC dir=in action=allow protocol=TCP localport=8888
  ```
- **Q：电脑开了代理/加速器/Tailscale，局域网设备连不上？**  
  A：控制台已自动过滤虚拟代理网卡并优先选中 `192.168.x.x` 局域网 IP；如需手动更换，直接在地址栏右侧的 `IP` 下拉框切换即可。
- **Q：为什么未开播的轮播间没有灰色“历史弹幕”？**  
  A：斗鱼弹幕服务器仅推送实时弹幕，开播期间所有实时弹幕及轮播期间水友新发弹幕均可正常显示。

---

## 🛠️ 开发者自行打包便携版

如果你从源码克隆仓库，可在准备好 `python/`、`tools/ffmpeg.exe`、`tools/node.exe` 后运行：

```powershell
powershell -ExecutionPolicy Bypass -File .\build_release.ps1
```

脚本会在 `dist/` 目录生成不含任何个人登录数据的纯净便携压缩包 `Douyu2VRC-Windows-Portable.zip`。

---

## ⚠️ 免责声明

本项目仅供学习交流与个人 VRChat 本地局域网观影使用，所有直播流与弹幕均来自斗鱼公开/用户自身登录态接口，请遵守相关平台服务条款。
