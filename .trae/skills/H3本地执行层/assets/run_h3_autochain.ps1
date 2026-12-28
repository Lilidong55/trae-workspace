# H3 自动续接长视频生成脚本（通用版）
# 基于 assets/h3_autochain.json 模板：按 chunk_seconds 分块自动续接，逐块生成并自动拼接成完整长视频
# 本机 RTX 4070 12GB 显存安全值：chunk_seconds = 10；单次提交过长任务会触发显存不足导致 ComfyUI 崩溃
# 用法示例（6 块 x 10s = 60s 长视频）：
#   powershell -File run_h3_autochain.ps1 -ChainId "myproj_60s" -InitialImage "D:\imgs\first.png" `
#     -StylePrompt "<全局风格锁：固定角色特征+场景+质感+负向约束>" `
#     -ClipPrompts "[1] 第一块提示词...`n[2] 第二块提示词...`n[3] ..." -EndClip 6
param(
    [Parameter(Mandatory=$true)][string]$ChainId,       # 任务 ID，同时是输出文件名前缀
    [Parameter(Mandatory=$true)][string]$InitialImage,  # 开场首帧图
    [Parameter(Mandatory=$true)][string]$StylePrompt,   # 全局风格锁（含固定角色特征与负向约束）
    [Parameter(Mandatory=$true)][string]$ClipPrompts,   # 分块提示词，格式 "[1] ...\n[2] ...\n[3] ..."
    [int]$StartClip = 1,
    [int]$EndClip = 0,            # 0 = 自动按 ClipPrompts 中的 [N] 数量推断
    [double]$ChunkSeconds = 10.0,
    [double]$TimerSeconds = 0,    # 计时 wav 时长；0 = ChunkSeconds × 块数。末块需落在 H3 17 帧网格上时用它精确指定
    [int]$Fps = 24,
    [int]$TrimFrames = 22,
    [int]$FinalTailFrames = 24,
    [int]$Width = 480,
    [int]$Height = 832,
    [int]$Steps = 20,
    [int]$Seed = 20261219,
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
$wfPath = Join-Path $base "h3_autochain.json"
if (-not (Test-Path $wfPath)) { throw "workflow template not found: $wfPath" }
if (-not (Test-Path $InitialImage)) { throw "initial image not found: $InitialImage" }
$inputDir = Join-Path $ComfyRoot "input"
if (-not (Test-Path $inputDir)) { throw "comfyui input dir not found: $inputDir" }

# 统计分块数
$matches2 = [regex]::Matches($ClipPrompts, "\[(\d+)\]")
if ($matches2.Count -lt 1) { throw "ClipPrompts must contain [1] ... [N] segments" }
if ($EndClip -le 0) { $EndClip = ($matches2 | ForEach-Object { [int]$_.Groups[1].Value } | Measure-Object -Maximum).Maximum }
if ($EndClip -lt $StartClip) { throw "EndClip($EndClip) < StartClip($StartClip)" }
$clipCount = $EndClip - $StartClip + 1
$totalSeconds = $ChunkSeconds * $clipCount
if ($TimerSeconds -gt 0) { $totalSeconds = $TimerSeconds }
Write-Host ("chain: " + $clipCount + " clips x " + $ChunkSeconds + "s = " + $totalSeconds + "s target") -ForegroundColor Cyan

# 生成计时用静音 wav（驱动链的总时长）
$timerName = $ChainId + "_timer.wav"
$timerPath = Join-Path $inputDir $timerName
ffmpeg -y -hide_banner -loglevel error -f lavfi -i "anullsrc=r=44100:cl=stereo" -t $totalSeconds $timerPath
if (-not (Test-Path $timerPath)) { throw "ffmpeg failed to create timer wav: $timerPath" }

# 拷贝开场首帧
$imgName = $ChainId + "_first.png"
Copy-Item $InitialImage (Join-Path $inputDir $imgName) -Force

Write-Host "[1/2] building and queueing auto chain ..." -ForegroundColor Cyan
$wf = [System.IO.File]::ReadAllText($wfPath, [System.Text.Encoding]::UTF8) | ConvertFrom-Json
$wf.timer.inputs.audio = $timerName
$wf.chain.inputs.chain_id = $ChainId
$wf.chain.inputs.chunk_seconds = $ChunkSeconds
$wf.chain.inputs.fps = $Fps
$wf.chain.inputs.trim_frames = $TrimFrames
$wf.chain.inputs.final_tail_frames = $FinalTailFrames
$wf.chain.inputs.style_prompt = $StylePrompt
$wf.chain.inputs.clip_prompts = $ClipPrompts
$wf.chain.inputs.start_clip = $StartClip
$wf.chain.inputs.end_clip = $EndClip
$wf.ckpt.inputs.unet_name = $Unet
$wf.clip.inputs.clip_name = $ClipName
$wf.clip.inputs.type = $ClipType
$wf.vae.inputs.vae_name = $VaeName
$wf.avae.inputs.vae_name = $AudioVae
$wf.ms.inputs.shift_video = $ShiftVideo
$wf.ms.inputs.shift_audio = $ShiftAudio
$wf.img1.inputs.image = $imgName
$wf.enc.inputs.width = $Width
$wf.enc.inputs.height = $Height
$wf.sigmas.inputs.steps = $Steps
$wf.noise.inputs.noise_seed = $Seed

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
Write-Host ("prompt_id: " + $resp.prompt_id)
Write-Host ("automatic chain submitted: " + $clipCount + " clips, " + $totalSeconds + " seconds target")

Write-Host "[2/2] waiting for final video ..." -ForegroundColor Cyan
$videoDir = Join-Path $ComfyRoot "output\video"
$finalPath = Join-Path $videoDir ($ChainId + "-final.mp4")
$started = Get-Date
$sw = [Diagnostics.Stopwatch]::StartNew()
$offline = 0
for ($i = 0; $i -lt 1440; $i++) {
    Start-Sleep -Seconds 15
    if ((Test-Path $finalPath) -and ((Get-Item $finalPath).LastWriteTime -ge $started)) {
        Write-Host ("FINAL=" + $finalPath) -ForegroundColor Green
        Write-Host ("finished in " + [int]$sw.Elapsed.TotalSeconds + "s") -ForegroundColor Green
        break
    }
    try {
        $q = Invoke-RestMethod -Uri "$Server/queue" -TimeoutSec 5
        $offline = 0
        if (($i % 4) -eq 0) {
            $clips = @(Get-ChildItem $videoDir -Filter ($ChainId + "_clip_*.mp4") -ErrorAction SilentlyContinue).Count
            Write-Host ("elapsed " + [int]$sw.Elapsed.TotalSeconds + "s; clips=" + $clips + "; running=" + $q.queue_running.Count + "; pending=" + $q.queue_pending.Count) -ForegroundColor DarkGray
        }
    }
    catch {
        $offline++
        if ($offline -ge 20) { Write-Host "ComfyUI status is temporarily unavailable; keep waiting for output files" -ForegroundColor Yellow }
    }
    if ($i -eq 1439) { throw "automatic chain did not finish within 6 hours" }
}
