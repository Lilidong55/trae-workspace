param(
    [Parameter(Mandatory = $true)][string]$Prompt,
    [string]$Negative = "3d render, cgi, cartoon, anime, plastic skin, overly smooth, airbrushed, glossy, oversaturated, extra limbs, deformed hands, text, watermark, logo, blurry, low quality, jpeg artifacts",
    [string]$RefImage = "",
    [string]$OutPrefix = "qwen/img01",
    [int]$Width = 832,
    [int]$Height = 1472,
    [int]$Seed = 0,
    [int]$Steps = 20,
    [double]$Cfg = 3.0,
    [int]$Resolution = 1024,
    [string]$ComfyRoot = "D:\ComfyUI_windows_portable\ComfyUI",
    [string]$Server = "http://127.0.0.1:8188",
    [int]$TimeoutMin = 60,
    [string]$Template = "",
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"

if ([string]::IsNullOrWhiteSpace($Template)) {
    $Template = Join-Path $PSScriptRoot "qwen_image_t2i.json"
}
if (-not (Test-Path $Template)) { throw "template not found: $Template" }

if (($Width % 2) -ne 0 -or ($Height % 2) -ne 0) {
    throw "width/height must be even numbers: $Width x $Height"
}

Write-Host "[1/5] loading workflow template ..." -ForegroundColor Cyan
$raw = [System.IO.File]::ReadAllText($Template, [System.Text.Encoding]::UTF8)
$wf = $raw | ConvertFrom-Json

Write-Host "[2/5] checking models at $Server ..." -ForegroundColor Cyan
try {
    $unetInfo = Invoke-RestMethod -Uri "$Server/object_info/UNETLoader" -TimeoutSec 10
    $clipInfo = Invoke-RestMethod -Uri "$Server/object_info/CLIPLoader" -TimeoutSec 10
    $vaeInfo = Invoke-RestMethod -Uri "$Server/object_info/VAELoader" -TimeoutSec 10
}
catch {
    throw "cannot reach ComfyUI at $Server. Start ComfyUI first, or pass -Server http://127.0.0.1:PORT"
}

$unets = @($unetInfo.UNETLoader.input.required.unet_name[0])
$clips = @($clipInfo.CLIPLoader.input.required.clip_name[0])
$vaes = @($vaeInfo.VAELoader.input.required.vae_name[0])

$unet = [string]$wf.ckpt.inputs.unet_name
$clipName = [string]$wf.clip.inputs.clip_name
$vaeName = [string]$wf.vae.inputs.vae_name

if ($unets -notcontains $unet) { throw ("image unet not installed: " + $unet + "`navailable: " + ($unets -join " | ")) }
if ($clips -notcontains $clipName) { throw ("image text encoder not installed: " + $clipName + "`navailable: " + ($clips -join " | ")) }
if ($vaes -notcontains $vaeName) { throw ("image vae not installed: " + $vaeName + "`navailable: " + ($vaes -join " | ")) }
Write-Host ("      model: " + $unet + " | " + $clipName + " | " + $vaeName) -ForegroundColor DarkGray

if ($Seed -le 0) { $Seed = Get-Random -Minimum 1 -Maximum 2147480000 }

$wf.enc.inputs.prompt = $Prompt
$wf.enc.inputs.negative_prompt = $Negative
$wf.enc.inputs.resolution = $Resolution
$wf.up.inputs.width = [int]($Width / 2)
$wf.up.inputs.height = [int]($Height / 2)
$wf.ks.inputs.seed = $Seed
$wf.ks.inputs.steps = $Steps
$wf.ks.inputs.cfg = $Cfg
$wf.save.inputs.filename_prefix = $OutPrefix

$keep = @("ckpt", "clip", "vae", "enc", "up", "ks", "dec", "save")

if (-not [string]::IsNullOrWhiteSpace($RefImage)) {
    if (-not (Test-Path $RefImage)) { throw "reference image not found: $RefImage" }
    $inputDir = Join-Path $ComfyRoot "input"
    if (-not (Test-Path $inputDir)) { New-Item -ItemType Directory -Path $inputDir -Force | Out-Null }
    $refName = "qwen_ref" + [System.IO.Path]::GetExtension($RefImage).ToLower()
    $refDest = Join-Path $inputDir $refName
    if ((Resolve-Path $RefImage).Path -ne $refDest) {
        [System.IO.File]::Copy((Resolve-Path $RefImage).Path, $refDest, $true)
    }
    $wf | Add-Member -NotePropertyName img -NotePropertyValue ([pscustomobject]@{ class_type = "LoadImage"; inputs = [pscustomobject]@{ image = $refName } }) -Force
    $wf.enc.inputs | Add-Member -NotePropertyName images -NotePropertyValue ([pscustomobject]@{ image_1 = @("img", 0) }) -Force
    $keep += "img"
    Write-Host ("      reference image: " + $refDest) -ForegroundColor DarkGray
}

$out = [ordered]@{}
foreach ($k in $keep) { $out[$k] = $wf.$k }

Write-Host ("[3/5] queueing image (" + $Width + "x" + $Height + ", seed " + $Seed + ", " + $Steps + " steps) ...") -ForegroundColor Cyan

if ($DryRun) {
    $out | ConvertTo-Json -Depth 20 | Write-Host
    Write-Host "dry run: nothing submitted" -ForegroundColor Yellow
    return
}

$body = [ordered]@{
    prompt    = $out
    client_id = [guid]::NewGuid().ToString()
} | ConvertTo-Json -Depth 20 -Compress

$bytes = [System.Text.Encoding]::UTF8.GetBytes($body)
try {
    $resp = Invoke-RestMethod -Uri "$Server/prompt" -Method Post -Body $bytes -ContentType "application/json; charset=utf-8" -TimeoutSec 30
}
catch {
    $msg = $_.Exception.Message
    if ($_.ErrorDetails.Message) { $msg = $_.ErrorDetails.Message }
    throw "submit failed: $msg"
}

if ($resp.node_errors -and $resp.node_errors.PSObject.Properties.Count -gt 0) {
    throw "node_errors: " + ($resp.node_errors | ConvertTo-Json -Depth 6)
}

$promptId = $resp.prompt_id
Write-Host "      prompt_id: $promptId" -ForegroundColor DarkGray

Write-Host "[4/5] waiting for generation ..." -ForegroundColor Cyan
$maxLoops = [int](($TimeoutMin * 60) / 3)
$done = $false
for ($i = 0; $i -lt $maxLoops; $i++) {
    Start-Sleep -Seconds 3
    try { $hist = Invoke-RestMethod -Uri "$Server/history/$promptId" -TimeoutSec 10 }
    catch { continue }
    if ($hist.PSObject.Properties.Name -contains $promptId) { $done = $true; break }
    if (($i % 10) -eq 0) { Write-Host ("      ... " + (($i + 1) * 3) + "s") -ForegroundColor DarkGray }
}

if (-not $done) { throw "timeout: image not finished within $TimeoutMin minutes, check ComfyUI console" }

Write-Host "[5/5] finished. output files:" -ForegroundColor Green
$entry = $hist.PSObject.Properties[$promptId].Value
$n = 0
foreach ($node in $entry.outputs.PSObject.Properties) {
    foreach ($img in $node.Value.images) {
        $n++
        Write-Host ("      " + $ComfyRoot + "\output\" + $img.subfolder + "\" + $img.filename) -ForegroundColor Gray
    }
}
Write-Host ("      total images: " + $n + " | seed: " + $Seed) -ForegroundColor Green
