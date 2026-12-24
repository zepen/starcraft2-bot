# 启动一局实时观战对局（镜头跟随 bot 视角）
# 用法: .\scripts\run_realtime.ps1 [地图] [难度] [录像名]
# 例:   .\scripts\run_realtime.ps1 AcropolisLE Medium cam_game.SC2Replay

param(
    [string]$MapName = "AcropolisLE",
    [string]$DifficultyName = "Medium",
    [string]$ReplayName = "leadbot_cam_medium.SC2Replay"
)

$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$root = Split-Path -Parent $here

# 选 Python：优先环境变量 PYTHON，其次 py/python 命令，最后常见安装路径
$pyArgs = @()
if ($env:PYTHON -and (Test-Path $env:PYTHON)) {
    $py = $env:PYTHON
} elseif (Get-Command py -ErrorAction SilentlyContinue) {
    $py = (Get-Command py).Source
    $pyArgs = @("-3")
} elseif (Get-Command python -ErrorAction SilentlyContinue) {
    $py = (Get-Command python).Source
} elseif (Test-Path "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe") {
    $py = "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"
} else {
    throw "找不到 Python，请安装 Python 3 或设置 PYTHON 环境变量"
}

# 让 Python 找到本项目的模块和可选的本地依赖目录
$paths = @($root)
$localLibs = Join-Path $root ".pylibs"
if (Test-Path $localLibs) { $paths += $localLibs }
$env:PYTHONPATH = $paths -join ";"
$env:PYTHONIOENCODING = "utf-8"

# 未设置 SC2PATH 时，尝试本机常见安装位置
if (-not $env:SC2PATH) {
    foreach ($candidate in @("D:\StarCraft II", "C:\Program Files (x86)\StarCraft II", "C:\Program Files\StarCraft II")) {
        if (Test-Path $candidate) { $env:SC2PATH = $candidate; break }
    }
}

# 确保没有残留的游戏实例（等它彻底释放图形设备）
$left = Get-Process SC2_x64 -ErrorAction SilentlyContinue
if ($left) {
    Write-Host "发现残留游戏进程，先结束并等待 15 秒 ..." -ForegroundColor Yellow
    $left | Stop-Process -Force -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 15
}

Write-Host "启动对局: 地图=$MapName 难度=$DifficultyName 实时=是" -ForegroundColor Cyan
& $py @pyArgs (Join-Path $root "bots\marine_push.py") $MapName $DifficultyName $ReplayName true
