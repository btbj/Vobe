<#
.SYNOPSIS
  VOBE 三端发版一键脚本 —— 语音口令「三端发版」的执行入口（方案 A：助手执行本脚本）。

.DESCRIPTION
  流程：
    1. 校验工作区（允许运行期改写的 config.json 为脏）、当前分支 main、未落后远端
    2. 本地单测门禁：python -m unittest discover -s tests -q
    3. 计算版本号（-Version 指定，或在 src/version.py 的 APP_VERSION 上补丁号 +1）
    4. 写入 src/version.py，并同步更新 README.md / README.zh-CN.md 当前版本信息块 -> 提交 -> 打 tag v<version>
    5. 推送到 GitHub（github）与码云（origin）两个远程
    6. GitHub Actions 的 release.yml 自动构建 Windows / Linux / macOS(arm64+x64)
       并发布 GitHub Release（三端产物仅托管在 GitHub Release，不再镜像附件到码云）
    7. 默认推送成功后立即退出并输出 Actions 进度链接，不阻塞等待；需要终端轮询时再显式加 -Watch

  注意：版本提交信息不能带 [skip ci]。GitHub 会读取 push 携带提交信息里的
  skip 指令来跳过所有 push 触发的工作流（包括 tag 推送），会导致 release.yml
  根本不启动。仅 release.yml 内机器人回写 main 的提交保留 [skip ci]。

.PARAMETER Version
  指定版本号 x.y.z；留空则自动补丁号 +1。

.PARAMETER Prerelease
  标记为预发版（Release 标为 Pre-release，不占用最新正式版）。

.PARAMETER DryRun
  只做检查并打印将要执行的步骤，不修改文件、不提交、不推送。

.PARAMETER Watch
  推送后轮询 GitHub Release，直到三端产物出现或超时（20 分钟）；默认不等待，直接返回 Actions 链接。

.PARAMETER Status
  只查询最近一次 GitHub Release 与最近一次 release 流水线运行结果。

.EXAMPLE
  .\release.ps1                  # 口令「三端发版」默认动作：补丁号 +1 正式发布
.EXAMPLE
  .\release.ps1 -Version 1.5.0
.EXAMPLE
  .\release.ps1 -Prerelease -DryRun
.EXAMPLE
  .\release.ps1 -Status
#>
[CmdletBinding()]
param(
    [string]$Version = "",
    [switch]$Prerelease,
    [switch]$DryRun,
    [switch]$Watch,
    [switch]$Status
)

$ErrorActionPreference = "Stop"
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch {}

$Repo = $PSScriptRoot
$RepoGithub = "btbj/Vobe"
$RemoteGitee = "origin"    # https://gitee.com/btbj/vobe.git
$RemoteGithub = "github"   # https://github.com/btbj/Vobe.git
Set-Location -LiteralPath $Repo

function Write-Step([string]$msg) { Write-Host "==> $msg" -ForegroundColor Cyan }
function Write-Ok([string]$msg) { Write-Host "  OK  $msg" -ForegroundColor Green }
function Write-Warn([string]$msg) { Write-Host "  !!  $msg" -ForegroundColor Yellow }
function Fail([string]$msg) { Write-Host "  XX  $msg" -ForegroundColor Red; exit 1 }

function Get-Git {
    $cmd = Get-Command git -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $fallback = "C:\Program Files\Git\cmd\git.exe"
    if (Test-Path -LiteralPath $fallback) { return $fallback }
    return $null
}

function Get-VobePython {
    $cands = @()
    if ($env:VOBE_PYTHON) { $cands += ,@($env:VOBE_PYTHON) }
    $default = Join-Path $env:LOCALAPPDATA "Python\pythoncore-3.15-64\python.exe"
    if (Test-Path -LiteralPath $default) { $cands += ,@($default) }
    $pyCmd = Get-Command python -ErrorAction SilentlyContinue
    if ($pyCmd) { $cands += ,@($pyCmd.Source) }
    $pyLauncher = Get-Command py -ErrorAction SilentlyContinue
    if ($pyLauncher) { $cands += ,@($pyLauncher.Source, "-3") }
    foreach ($c in $cands) {
        $exe = $c[0]
        $pre = @()
        if ($c.Count -gt 1) { $pre = @($c[1..($c.Count - 1)]) }
        try {
            $out = & $exe @pre -c "import tkinter, aiohttp; print('ok')" 2>$null
            if ($LASTEXITCODE -eq 0 -and ($out -join "") -match "ok") { return ,@($c) }
        } catch { }
    }
    return $null
}

function Get-GitHubProxy {
    # 优先显式环境变量；否则探测本机常用代理端口，代理可用时用于 GitHub 推送，避免直连卡住。
    $candidates = @()
    foreach ($name in @("VOBE_GITHUB_PROXY", "HTTPS_PROXY", "https_proxy")) {
        $val = [Environment]::GetEnvironmentVariable($name)
        if ($val) { $candidates += $val }
    }
    $candidates += "http://127.0.0.1:10808"
    foreach ($p in $candidates) {
        try {
            $u = [Uri]$p
            $client = New-Object System.Net.Sockets.TcpClient
            $iar = $client.BeginConnect($u.Host, $u.Port, $null, $null)
            $ok = $iar.AsyncWaitHandle.WaitOne(300)
            $connected = $ok -and $client.Connected
            $client.Close()
            if ($connected) { return $p }
        } catch { }
    }
    return ""
}

# ---------------- GitHub 凭据 ----------------
# 令牌解析顺序：环境变量 GITHUB_TOKEN / GH_TOKEN -> git credential helper（本机推送 GitHub 已保存的凭据）
# 只在本进程内存中使用，不落盘、不打印。
function Get-GitHubToken {
    if ($script:GhTokenResolved) { return $script:GhToken }
    $script:GhTokenResolved = $true
    $script:GhToken = ""
    if ($env:GITHUB_TOKEN) { $script:GhToken = $env:GITHUB_TOKEN; return $script:GhToken }
    if ($env:GH_TOKEN) { $script:GhToken = $env:GH_TOKEN; return $script:GhToken }
    $g = Get-Git
    if ($g) {
        try {
            $out = ("protocol=https`nhost=github.com`n`n" | & $g credential fill 2>$null)
            $line = @($out | Where-Object { $_ -match '^password=' }) | Select-Object -First 1
            if ($line) { $script:GhToken = ($line -replace '^password=', '').Trim() }
        } catch { }
    }
    return $script:GhToken
}

# ---------------- 状态查询 ----------------
function Get-GitHubHeaders {
    $h = @{ "User-Agent" = "vobe-release-script"; Accept = "application/vnd.github+json" }
    $token = Get-GitHubToken
    if ($token) { $h["Authorization"] = "Bearer $token" }
    return $h
}

function Show-Status {
    Write-Step "查询 VOBE 最近发布状态"
    if (-not (Get-GitHubToken)) {
        Write-Warn "未找到 GitHub 凭据（未设 GITHUB_TOKEN/GH_TOKEN，git credential 也没有）：私有仓库可能返回 404 或触发匿名限流"
    }
    try {
        $rel = Invoke-RestMethod -Uri "https://api.github.com/repos/$RepoGithub/releases/latest" `
            -Headers (Get-GitHubHeaders) -TimeoutSec 20
        Write-Host ("  最新 Release: {0}  发布时间: {1}" -f $rel.tag_name, $rel.published_at)
    } catch {
        Write-Warn "未取到最新 Release（可能尚未发布过，或仓库为私有需设置 GITHUB_TOKEN）：$($_.Exception.Message)"
    }
    try {
        $runs = Invoke-RestMethod -Uri "https://api.github.com/repos/$RepoGithub/actions/workflows/release.yml/runs?per_page=5" `
            -Headers (Get-GitHubHeaders) -TimeoutSec 20
        if ($runs.workflow_runs.Count -eq 0) { Write-Host "  暂无 release.yml 运行记录" }
        foreach ($r in $runs.workflow_runs) {
            Write-Host ("  run #{0}  [{1}]  {2}  {3}" -f $r.run_number, $r.status, $r.conclusion, $r.html_url)
        }
    } catch {
        Write-Warn "未取到流水线运行记录：$($_.Exception.Message)"
    }
    exit 0
}

if ($Status) { Show-Status }

$git = Get-Git
if (-not $git) { Fail "未找到 git，请先安装 Git 并加入 PATH。" }

# ---------------- 1. 工作区与分支检查 ----------------
Write-Step "检查仓库状态"
$branch = (& $git rev-parse --abbrev-ref HEAD).Trim()
if ($branch -ne "main") { Fail "当前分支为 $branch，发版只允许在 main 上执行。" }

# config.json 会被运行中的看板重写（展开状态等），不算开发改动；其余任何未提交改动都拦截。
$dirty = @(& $git status --porcelain | Where-Object { $_ -and ($_ -notmatch ' config\.json$') })
if ($dirty.Count -gt 0) {
    $dirty | ForEach-Object { Write-Host "    $_" }
    Fail "工作区存在未提交改动，请先提交或还原后再三端发版。"
}
Write-Ok "工作区干净（忽略运行期 config.json）"

if (Test-Path -LiteralPath ".git\refs\remotes\origin") {
    & $git fetch origin --quiet 2>$null
    $behind = [int](& $git rev-list --count "HEAD..origin/main" 2>$null)
    if ($behind -gt 0) { Fail "本地 main 落后 origin/main $behind 个提交，请先 git pull 再发版。" }
    Write-Ok "本地 main 与 origin/main 同步"
}

# ---------------- 2. Python 与单测门禁 ----------------
Write-Step "定位 Python 并运行单测门禁"
$pySpec = Get-VobePython
if (-not $pySpec) { Fail "未找到同时具备 tkinter 与 aiohttp 的 Python 解释器（可用环境变量 VOBE_PYTHON 指定）。" }
$pyExe = $pySpec[0]
$pyPre = @()
if ($pySpec.Count -gt 1) { $pyPre = @($pySpec[1..($pySpec.Count - 1)]) }
Write-Ok ("Python: {0} {1}" -f $pyExe, ($pyPre -join " "))

& $pyExe @pyPre -m unittest discover -s tests -q
if ($LASTEXITCODE -ne 0) { Fail "单元测试未通过，已终止发版。" }
Write-Ok "单元测试通过"

# ---------------- 3. 版本号 ----------------
Write-Step "计算版本号"
$verFile = Join-Path $Repo "src\version.py"
$verText = Get-Content -LiteralPath $verFile -Raw -Encoding UTF8
if ($verText -notmatch 'APP_VERSION\s*=\s*"(\d+\.\d+\.\d+)"') { Fail "src/version.py 中未找到 APP_VERSION。" }
$current = $Matches[1]
if ($Version) {
    $newVersion = ($Version.Trim() -replace '^[vV]', '')
} else {
    $parts = $current.Split(".")
    $newVersion = "{0}.{1}.{2}" -f $parts[0], $parts[1], ([int]$parts[2] + 1)
}
if ($newVersion -notmatch '^\d+\.\d+\.\d+$') { Fail "版本号格式非法：$newVersion（需为 x.y.z）。" }
$tag = "v$newVersion"
Write-Ok "当前版本 $current -> 目标版本 $newVersion（tag: $tag，预发版: $([bool]$Prerelease)）"

& $git rev-parse -q --verify "refs/tags/$tag" *> $null
if ($LASTEXITCODE -eq 0) { Fail "tag $tag 已存在，请换一个版本号（如 -Version x.y.z）。" }

if ($DryRun) {
    Write-Step "DryRun 模式：以下动作不会真正执行"
    Write-Host "  1) python tools/set_version.py $newVersion"
    Write-Host "  2) python tools/update_readme_release.py $newVersion（同步更新 README.md 与 README.zh-CN.md）"
    Write-Host "  3) git add src/version.py README.md README.zh-CN.md && git commit -m `"chore(release): $tag`"（不带 [skip ci]）"
    Write-Host "  4) git tag $tag"
    Write-Host "  5) git push $RemoteGitee main + tag；git push $RemoteGithub main + tag"
    Write-Host "  6) GitHub Actions release.yml 自动打包三平台并发布 GitHub Release"
    Write-Ok "DryRun 检查全部通过"
    exit 0
}

# ---------------- 4. 写版本号 / 更新 README / 提交 / 打 tag ----------------
Write-Step "写入版本号并同步更新 README"
& $pyExe @pyPre (Join-Path $Repo "tools\set_version.py") $newVersion
if ($LASTEXITCODE -ne 0) { Fail "写入 src/version.py 失败。" }
& $pyExe @pyPre (Join-Path $Repo "tools\update_readme_release.py") $newVersion
if ($LASTEXITCODE -ne 0) { Fail "更新 README 失败。" }
& $git add src/version.py README.md README.zh-CN.md
& $git diff --cached --quiet
if ($LASTEXITCODE -ne 0) {
    # 不能带 [skip ci]：skip 指令会连带跳过指向该提交的 tag 推送，导致 release.yml 不启动
    & $git -c user.name="Vobe Developer" -c user.email="vobe@localhost" commit -m "chore(release): $tag" | Out-Null
    Write-Ok "已提交 src/version.py 与两个 README -> $newVersion"
} else {
    Write-Ok "src/version.py 与两个 README 已是 $newVersion，无需新提交"
}

& $git tag $tag
if ($LASTEXITCODE -ne 0) { Fail "创建 tag $tag 失败。" }
Write-Ok "已创建 tag $tag"

# ---------------- 5. 推送双远程 ----------------
Write-Step "推送到码云（$RemoteGitee）"
& $git push $RemoteGitee main 2>&1 | ForEach-Object { Write-Host "    $_" }
$giteeMainOk = ($LASTEXITCODE -eq 0)
& $git push $RemoteGitee "refs/tags/$tag" 2>&1 | ForEach-Object { Write-Host "    $_" }
$giteeTagOk = ($LASTEXITCODE -eq 0)
if ($giteeMainOk -and $giteeTagOk) { Write-Ok "码云代码仓库已同步 main 与 $tag（三端安装包仅发布到 GitHub Release）" } else { Write-Warn "码云代码同步部分失败（不影响 GitHub 构建与发布）；稍后可执行：git push $RemoteGitee main; git push $RemoteGitee refs/tags/$tag" }

Write-Step "推送到 GitHub（$RemoteGithub）"
$ghProxy = Get-GitHubProxy
$ghGitArgs = @("-c", "http.https://github.com.proxy=$ghProxy")
if ($ghProxy) {
    $ghGitArgs += @("-c", "http.proxy=$ghProxy")
    Write-Ok "检测到可用代理 $ghProxy，通过代理推送 GitHub"
} else {
    Write-Host "    未检测到本机代理，尝试直连 GitHub"
}
& $git @ghGitArgs push $RemoteGithub main 2>&1 | ForEach-Object { Write-Host "    $_" }
$githubMainOk = ($LASTEXITCODE -eq 0)
& $git @ghGitArgs push $RemoteGithub "refs/tags/$tag" 2>&1 | ForEach-Object { Write-Host "    $_" }
$githubTagOk = ($LASTEXITCODE -eq 0)

if (-not $githubTagOk) {
    Write-Warn "tag $tag 未推送到 GitHub，云端流水线不会启动。"
    Write-Host "    可重试：git $($ghGitArgs -join ' ') push $RemoteGithub refs/tags/$tag"
    exit 2
}
Write-Ok "GitHub 已收到 $tag，release.yml 已触发"

$releaseUrl = "https://github.com/$RepoGithub/releases/tag/$tag"
$actionsUrl = "https://github.com/$RepoGithub/actions/workflows/release.yml"

# ---------------- 6. 可选：等待发布完成 ----------------
if ($Watch) {
    Write-Step "等待 GitHub Actions 三端构建与 Release 发布（最多 20 分钟）"
    $deadline = (Get-Date).AddMinutes(20)
    $published = $false
    while ((Get-Date) -lt $deadline) {
        Start-Sleep -Seconds 20
        try {
            $rel = Invoke-RestMethod -Uri "https://api.github.com/repos/$RepoGithub/releases/tags/$tag" `
                -Headers (Get-GitHubHeaders) -TimeoutSec 20
            $names = @($rel.assets | ForEach-Object { $_.name })
            Write-Host ("    Release 已发布：{0}，产物 {1} 个" -f $rel.tag_name, $names.Count)
            if ($names -contains "VOBE-windows-x64.zip") { $published = $true; break }
        } catch {
            Write-Host "    构建/发布进行中…（$(Get-Date -Format 'HH:mm:ss')）"
        }
    }
    if ($published) { Write-Ok "三端发布完成：$releaseUrl" } else { Write-Warn "等待超时，请到 Actions 页面查看：$actionsUrl" }
}

Write-Host ""
Write-Host "三端发版已提交：$tag" -ForegroundColor Green
Write-Host "  流水线进度（自行打开查看，无需等待）：$actionsUrl"
Write-Host "  发布下载页（构建完成后可用）：$releaseUrl"
if (-not $Watch) {
    Write-Host "  提示：本脚本默认不等待构建完成；如需在终端轮询可加 -Watch，查看最近状态可用 -Status。" -ForegroundColor DarkGray
}
