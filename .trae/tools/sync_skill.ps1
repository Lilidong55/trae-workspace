# 技能镜像同步脚本：全局技能目录 <-> 工作区镜像
# 用法：
#   powershell -File .trae\tools\sync_skill.ps1                       # 全局 -> 工作区（默认）
#   powershell -File .trae\tools\sync_skill.ps1 -Check                # 只比对，不写入
#   powershell -File .trae\tools\sync_skill.ps1 -Direction restore    # 工作区 -> 全局
#   powershell -File .trae\tools\sync_skill.ps1 -Prune                # 额外删除目标端多余文件
param(
    [string]$Skill = "AI漫剧全流程制作",
    [ValidateSet("mirror", "restore")]
    [string]$Direction = "mirror",
    [switch]$Check,
    [switch]$Prune,
    [string]$GlobalRoot = "C:\Users\lilid\.trae-cn\skills",
    [string]$WorkspaceRoot = "F:\工作空间\.trae\skills"
)

$ErrorActionPreference = "Stop"

function Resolve-Dir([string]$path, [string]$label) {
    if ([string]::IsNullOrWhiteSpace($path)) { throw "$label 路径为空" }
    $full = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($path)
    $full = [System.IO.Path]::GetFullPath($full)
    if ($full -eq [System.IO.Path]::GetPathRoot($full)) { throw "$label 不能是磁盘根目录：$full" }
    if (-not $full.ToLower().Contains("\skills\")) { throw "$label 必须位于 skills 目录下：$full" }
    return $full
}

$globalDir = Resolve-Dir (Join-Path $GlobalRoot $Skill) "全局技能"
$workDir = Resolve-Dir (Join-Path $WorkspaceRoot $Skill) "工作区镜像"

if ($Direction -eq "mirror") { $src = $globalDir; $dst = $workDir; $srcLabel = "全局"; $dstLabel = "工作区" }
else { $src = $workDir; $dst = $globalDir; $srcLabel = "工作区"; $dstLabel = "全局" }

if (-not (Test-Path -LiteralPath $src)) { throw "源目录不存在：$src" }
if ((Test-Path -LiteralPath $dst) -and ($src -eq $dst)) { throw "源与目标相同，拒绝执行" }

function Get-Manifest([string]$root) {
    $map = @{}
    if (-not (Test-Path -LiteralPath $root)) { return $map }
    Get-ChildItem -LiteralPath $root -Recurse -File -Force | ForEach-Object {
        $rel = $_.FullName.Substring($root.Length).TrimStart('\')
        $map[$rel] = (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash
    }
    return $map
}

$srcManifest = Get-Manifest $src
$dstManifest = Get-Manifest $dst

$added = @(); $changed = @(); $same = 0
foreach ($rel in $srcManifest.Keys) {
    if (-not $dstManifest.ContainsKey($rel)) { $added += $rel }
    elseif ($dstManifest[$rel] -ne $srcManifest[$rel]) { $changed += $rel }
    else { $same++ }
}
$extra = @($dstManifest.Keys | Where-Object { -not $srcManifest.ContainsKey($_) })

Write-Host "同步方向：$srcLabel -> $dstLabel"
Write-Host "  源：$src"
Write-Host "  目标：$dst"
Write-Host ("  文件数：源 {0} / 目标 {1}" -f $srcManifest.Count, $dstManifest.Count)
Write-Host ("  新增 {0} / 更新 {1} / 一致 {2} / 目标多余 {3}" -f $added.Count, $changed.Count, $same, $extra.Count)
if ($added.Count) { $added | ForEach-Object { Write-Host "  + $_" -ForegroundColor Green } }
if ($changed.Count) { $changed | ForEach-Object { Write-Host "  ~ $_" -ForegroundColor Yellow } }
if ($extra.Count) { $extra | ForEach-Object { Write-Host "  - $_" -ForegroundColor DarkYellow } }

if ($Check) {
    Write-Host "只比对模式，未写入任何文件。" -ForegroundColor Cyan
    if (($added.Count + $changed.Count + $extra.Count) -gt 0) { exit 1 } else { exit 0 }
}

New-Item -ItemType Directory -Force -Path $dst | Out-Null
foreach ($rel in @($added + $changed)) {
    $from = Join-Path $src $rel
    $to = Join-Path $dst $rel
    $parent = Split-Path $to -Parent
    if (-not (Test-Path -LiteralPath $parent)) { New-Item -ItemType Directory -Force -Path $parent | Out-Null }
    Copy-Item -LiteralPath $from -Destination $to -Force
}

$pruned = 0
if ($Prune -and $extra.Count -gt 0) {
    foreach ($rel in $extra) {
        $path = Join-Path $dst $rel
        if ((Test-Path -LiteralPath $path) -and ($path.Length -gt $dst.Length)) {
            Remove-Item -LiteralPath $path -Force
            $pruned++
        }
    }
    Write-Host "  已删除目标端多余文件：$pruned" -ForegroundColor DarkYellow
}

$srcAfter = Get-Manifest $src
$dstAfter = Get-Manifest $dst
$diff = 0
foreach ($rel in $srcAfter.Keys) {
    if (-not $dstAfter.ContainsKey($rel) -or $dstAfter[$rel] -ne $srcAfter[$rel]) { $diff++ }
}
Write-Host ("同步完成：复制 {0} 个，删除 {1} 个，剩余差异 {2} 个" -f ($added.Count + $changed.Count), $pruned, $diff) -ForegroundColor Cyan
if ($diff -gt 0) { exit 1 } else { exit 0 }
