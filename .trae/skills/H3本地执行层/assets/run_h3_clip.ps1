# H3 单镜首尾帧视频生成脚本（通用版）
# 基于 assets/h3_first_last.json 模板，通过 ComfyUI API 提交并等待完成
# 用法示例：
#   powershell -File run_h3_clip.ps1 -Prompt "画面描述..." -FirstFrame "D:\imgs\first.png" -LastFrame "D:\imgs\last.png" -OutPrefix "myproj/shot01"
#   仅首帧模式：powershell -File run_h3_clip.ps1 -Prompt "..." -FirstFrame "D:\imgs\first.png" -NoLastFrame
param(
    [Parameter(Mandatory=$true)][string]$Prompt,
    [Parameter(Mandatory=$true)][string]$FirstFrame,
    [string]$LastFrame = "",
    [switch]$NoLastFrame,
    [int]$Length = 124,          # 帧数；124 帧 ≈ 5.2s @24fps；本机安全上限 144 帧（6s）
    [int]$Width = 480,
    [int]$Height = 832,          # 480x832 竖屏；横屏用 832x480
    [int]$Steps = 20,
    [double]$Cfg = 1.0,          # 1.0 时负向提示不生效（negative 与 positive 同源）
    [int]$Seed = 0,              # 0 = 随机
    [double]$Fps = 24,
    [string]$OutPrefix = "h3_clip/clip01",
    [string]$Unet = "minimax_h3_fl2va_pruned_int8_convrot.safetensors",
    [string]$ClipName = "qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors",
    [string]$ClipType = "minimax",
    [string]$VaeName = "minimax_h3_video_vae_fp16.safetensors",
    [string]$AudioVae = "minimax_h3_audio_vae_fp32.safetensors",
    [double]$ShiftVideo = 12.0,
    [double]$ShiftAudio = 3.0,
    [string]$ComfyRoot = "D:\ComfyUI_windows_portable\ComfyUI",
    [string]$Server = "http://127.0.0.1:8188"
)

$ErrorActionPreference = "Stop"
$base = $PSScriptRoot
$wfPath = Join-Path $base "h3_first_last.json"
if (-not (Test-Path $wfPath)) { throw "workflow template not found: $wfPath" }
if (-not (Test-Path $FirstFrame)) { throw "first frame not found: $FirstFrame" }
$inputDir = Join-Path $ComfyRoot "input"
if (-not (Test-Path $inputDir)) { throw "comfyui input dir not found: $inputDir" }

if (-not $NoLastFrame -and [string]::IsNullOrWhiteSpace($LastFrame)) {
    Write-Host "      no last frame given, run without last frame" -ForegroundColor Yellow
    $NoLastFrame = $true
}

$firstCopy = "h3_clip_first.png"
Copy-Item $FirstFrame (Join-Path $inputDir $firstCopy) -Force
$lastCopy = ""
if (-not $NoLastFrame) {
    $lastCopy = "h3_clip_last.png"
    Copy-Item $LastFrame (Join-Path $inputDir $lastCopy) -Force
}

if ($Seed -le 0) { $Seed = Get-Random -Maximum 2147483647 }

Write-Host "[1/4] building graph ..." -ForegroundColor Cyan
$wf = [System.IO.File]::ReadAllText($wfPath, [System.Text.Encoding]::UTF8) | ConvertFrom-Json
$wf.ckpt.inputs.unet_name = $Unet
$wf.clip.inputs.clip_name = $ClipName
$wf.clip.inputs.type = $ClipType
$wf.vae.inputs.vae_name = $VaeName
$wf.avae.inputs.vae_name = $AudioVae
$wf.ms.inputs.shift_video = $ShiftVideo
$wf.ms.inputs.shift_audio = $ShiftAudio
$wf.enc.inputs.width = $Width
$wf.enc.inputs.height = $Height
$wf.enc.inputs.length = $Length
$wf.enc.inputs.prompt = $Prompt
$wf.img1.inputs.image = $firstCopy
$wf.sigmas.inputs.steps = $Steps
$wf.guider.inputs.cfg = $Cfg
$wf.noise.inputs.noise_seed = $Seed
$wf.cvid.inputs.fps = $Fps
$wf.save.inputs.filename_prefix = $OutPrefix

if ($NoLastFrame) {
    $wf.enc.inputs.PSObject.Properties.Remove("last_frame")
    $wf.PSObject.Properties.Remove("img2")
    Write-Host "      mode: first frame only" -ForegroundColor DarkGray
}
else {
    $wf.img2.inputs.image = $lastCopy
    Write-Host ("      frames: " + $firstCopy + " -> " + $lastCopy) -ForegroundColor DarkGray
}

Write-Host "[2/4] queueing video ..." -ForegroundColor Cyan
$body = [ordered]@{ prompt = $wf; client_id = [guid]::NewGuid().ToString() } | ConvertTo-Json -Depth 20 -Compress
try {
    $resp = Invoke-RestMethod -Uri "$Server/prompt" -Method Post -Body ([System.Text.Encoding]::UTF8.GetBytes($body)) -ContentType "application/json; charset=utf-8" -TimeoutSec 60
}
catch {
    $msg = $_.Exception.Message
    if ($_.ErrorDetails.Message) { $msg = $_.ErrorDetails.Message }
    throw "submit failed: $msg"
}
if ($resp.node_errors -and $resp.node_errors.PSObject.Properties.Count -gt 0) {
    throw "node_errors: " + ($resp.node_errors | ConvertTo-Json -Depth 8)
}
$promptId = $resp.prompt_id
Write-Host "      prompt_id: $promptId (seed $Seed)" -ForegroundColor DarkGray

Write-Host "[3/4] rendering (this takes a while) ..." -ForegroundColor Cyan
$sw = [Diagnostics.Stopwatch]::StartNew()
$done = $false
$hist = $null
for ($i = 0; $i -lt 1200; $i++) {
    Start-Sleep -Seconds 5
    try { $hist = Invoke-RestMethod -Uri "$Server/history/$promptId" -TimeoutSec 10 } catch { continue }
    if ($hist.PSObject.Properties.Name -contains $promptId) { $done = $true; break }
    if (($i % 12) -eq 0) { Write-Host ("      ... " + [int]$sw.Elapsed.TotalSeconds + "s") -ForegroundColor DarkGray }
}
if (-not $done) { throw "timeout after 100 minutes" }

Write-Host ("[4/4] done in " + [int]$sw.Elapsed.TotalSeconds + "s") -ForegroundColor Green
$entry = $hist.PSObject.Properties[$promptId].Value
Write-Host ($entry.outputs | ConvertTo-Json -Depth 6) -ForegroundColor Gray
