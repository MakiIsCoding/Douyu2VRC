# 一键构建零依赖 Windows 便携发布包（绝不包含 data/ 个人登录态）
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$distDir = Join-Path $root "dist"
$stageDir = Join-Path $distDir "Douyu2VRC"
$zipPath = Join-Path $distDir "Douyu2VRC-Windows-Portable.zip"

if (Test-Path $stageDir) { Remove-Item -Recurse -Force $stageDir }
if (Test-Path $zipPath) { Remove-Item -Force $zipPath }
New-Item -ItemType Directory -Force -Path $stageDir, (Join-Path $stageDir "tools") | Out-Null

# 1. 复制纯净源码与启动脚本
$files = @(
    "Start.bat", "vrc_play.py", "douyu_api.py", "browser_auth.py",
    "danmaku.py", "streamer.py", "web_ui.py", "README.md", "LICENSE", "使用说明.txt"
)
foreach ($f in $files) {
    Copy-Item (Join-Path $root $f) (Join-Path $stageDir $f)
}
Copy-Item (Join-Path $root "tools\launcher.ps1") (Join-Path $stageDir "tools\launcher.ps1")

# 2. 复制内置便携 Python
Copy-Item -Recurse (Join-Path $root "python") (Join-Path $stageDir "python")

# 3. 复制静态 FFmpeg（单文件，含 NVENC + libx264，无外部 DLL 依赖）
$ffmpegSrc = @(
    (Join-Path $root "tools\ffmpeg.exe"),
    "D:\oopz\ffmpeg.exe"
) | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $ffmpegSrc) { throw "未找到静态 ffmpeg.exe，请先放入 tools\ffmpeg.exe" }
Copy-Item $ffmpegSrc (Join-Path $stageDir "tools\ffmpeg.exe")

# 4. 复制便携 Node.exe（用于斗鱼高画质签名）
$nodeSrc = @(
    (Join-Path $root "tools\node.exe"),
    "D:\ENV\nodejks\node.exe",
    (Get-Command node.exe -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty Source)
) | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
if (-not $nodeSrc) { throw "未找到 node.exe，请先放入 tools\node.exe" }
Copy-Item $nodeSrc (Join-Path $stageDir "tools\node.exe")

# 5. 安全校验：确认绝无个人 data / cookies / __pycache__
if (Test-Path (Join-Path $stageDir "data")) { throw "安全检查失败：打包目录包含 data/" }
Get-ChildItem -Path $stageDir -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force

# 6. 压缩生成单文件 ZIP
Write-Host "正在打包 $zipPath ..."
Compress-Archive -Path $stageDir -DestinationPath $zipPath -CompressionLevel Optimal
$sizeMB = [math]::Round((Get-Item $zipPath).Length / 1MB, 1)
Write-Host "打包完成: $zipPath ($sizeMB MB)"
