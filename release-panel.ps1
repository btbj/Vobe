#Requires -Version 5.1
<#
.SYNOPSIS
  VOBE 三端发版 · 实时进度面板（PowerShell 控制台）。

.DESCRIPTION
  由 release.ps1 在三端发版后自动在新 PowerShell 窗口打开，也可独立运行。
  每 IntervalSec 秒轮询 GitHub Actions API，实时展示 release.yml 的 9 个 job：
    1 解析版本 prepare        2 质量门禁 test
    3 构建 Windows x64        4 构建 Linux x64
    5 构建 macOS arm64        6 构建 macOS x64
    7 发布 GitHub Release     8 码云镜像 mirror
    9 汇总 summary
  运行中显示当前步骤与耗时，完成后显示三端产物清单、校验说明与链接。

  凭据解析顺序：环境变量 GITHUB_TOKEN / GH_TOKEN -> git credential helper（github.com）
  -> 匿名（仅公共仓库、易限流）。令牌只在内存中使用，不落盘、不打印。

.PARAMETER Repo
  GitHub 仓库，默认 btbj/Vobe。

.PARAMETER Tag
  版本标签（如 v1.4.1），用于展示与完成后查询 Release 产物。

.PARAMETER Sha
  触发流水线的提交 SHA（tag 指向的提交），用于精确定位对应的 run。

.PARAMETER RunId
  直接指定 Actions run id；不指定时自动按 Sha / Tag / 最新一次 release 流水线定位。

.PARAMETER IntervalSec
  刷新间隔秒数，默认 4。

.PARAMETER TimeoutMin
  最长等待分钟数，默认 45。

.PARAMETER Once
  只渲染一次当前快照后退出（便于脚本/日志/排障）。

.PARAMETER PauseOnExit
  结束后暂停，按任意键关闭窗口（release.ps1 新开窗口时使用）。

.EXAMPLE
  pwsh -NoProfile -File .\release-panel.ps1
.EXAMPLE
  pwsh -NoProfile -File .\release-panel.ps1 -Tag v1.4.1 -Sha 47257dc
.EXAMPLE
  pwsh -NoProfile -File .\release-panel.ps1 -RunId 53102893165 -Once
#>
[CmdletBinding()]
param(
    [string]$Repo = "btbj/Vobe",
    [string]$Tag = "",
    [string]$Sha = "",
    [long]$RunId = 0,
    [int]$IntervalSec = 4,
    [int]$TimeoutMin = 45,
    [string]$Workflow = "release.yml",
    [switch]$Once,
    [switch]$PauseOnExit
)

$ErrorActionPreference = "Stop"
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch {}
$OutputEncoding = [System.Text.Encoding]::UTF8

$script:Interactive = $false
try { $script:Interactive = (-not [Console]::IsOutputRedirected) -and ($Host.Name -eq "ConsoleHost") } catch { $script:Interactive = $false }

# ---------------- 基础工具 ----------------
function Get-Git {
    $cmd = Get-Command git -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $fallback = "C:\Program Files\Git\cmd\git.exe"
    if (Test-Path -LiteralPath $fallback) { return $fallback }
    return $null
}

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

$script:GhHeaders = @{ "User-Agent" = "vobe-release-panel"; Accept = "application/vnd.github+json" }
if (Get-GitHubToken) { $script:GhHeaders["Authorization"] = "Bearer $(Get-GitHubToken)" }

function Invoke-GhApi {
    param([string]$Uri)
    return Invoke-RestMethod -Uri $Uri -Headers $script:GhHeaders -TimeoutSec 20
}

function Get-DispWidth([string]$s) {
    if ($null -eq $s) { return 0 }
    $w = 0
    foreach ($ch in $s.ToCharArray()) {
        $c = [int]$ch
        if (($c -ge 0x1100 -and $c -le 0x115F) -or ($c -ge 0x2E80 -and $c -le 0xA4CF) -or
            ($c -ge 0xAC00 -and $c -le 0xD7A3) -or ($c -ge 0xF900 -and $c -le 0xFAFF) -or
            ($c -ge 0xFE30 -and $c -le 0xFE4F) -or ($c -ge 0xFF00 -and $c -le 0xFF60) -or
            ($c -ge 0xFFE0 -and $c -le 0xFFE6) -or ($c -ge 0x20000)) { $w += 2 } else { $w += 1 }
    }
    return $w
}

function Pad-Disp([string]$s, [int]$len) {
    $d = $len - (Get-DispWidth $s)
    if ($d -gt 0) { return $s + (" " * $d) }
    return $s
}

function Format-Duration([double]$seconds) {
    if ($seconds -lt 0) { $seconds = 0 }
    $t = [int][math]::Round($seconds)
    if ($t -ge 3600) { return ("{0}:{1:00}:{2:00}" -f [int]($t / 3600), [int](($t % 3600) / 60), ($t % 60)) }
    return ("{0:00}:{1:00}" -f [int]($t / 60), ($t % 60))
}

function Convert-ToLocalDate($v) {
    if ($null -eq $v) { return $null }
    if ($v -is [datetime]) { return $v.ToLocalTime() }
    $s = [string]$v
    if (-not $s) { return $null }
    try { return ([datetimeoffset]::Parse($s)).LocalDateTime } catch { return $null }
}

function Get-JobDurationSeconds($job, [datetime]$now) {
    $st = Convert-ToLocalDate $job.started_at
    if (-not $st) { return $null }
    $ct = Convert-ToLocalDate $job.completed_at
    if (-not $ct) { $ct = $now }
    return ($ct - $st).TotalSeconds
}

# ---------------- 阶段定义 ----------------
$script:ExpectedJobs = @(
    @{ Name = "prepare version";         Label = "1  解析版本 prepare" },
    @{ Name = "test (gate)";             Label = "2  质量门禁 test" },
    @{ Name = "build windows-x64";       Label = "3  构建 Windows x64" },
    @{ Name = "build linux-x64";         Label = "4  构建 Linux x64" },
    @{ Name = "build macos-arm64";       Label = "5  构建 macOS arm64" },
    @{ Name = "build macos-x64";         Label = "6  构建 macOS x64" },
    @{ Name = "publish GitHub Release";  Label = "7  发布 GitHub Release" },
    @{ Name = "mirror to gitee";         Label = "8  码云镜像 mirror" },
    @{ Name = "summary";                 Label = "9  汇总 summary" }
)
$script:TotalJobs = $script:ExpectedJobs.Count

function Get-RunStatusText([string]$status, [string]$conclusion) {
    if ($status -eq "completed") {
        switch ($conclusion) {
            "success"   { return "成功" }
            "failure"   { return "失败" }
            "cancelled" { return "已取消" }
            "skipped"   { return "已跳过" }
            "timed_out" { return "超时" }
            default     { if ($conclusion) { return $conclusion } else { return "已完成" } }
        }
    }
    switch ($status) {
        "queued"      { return "排队中" }
        "in_progress" { return "运行中" }
        "waiting"     { return "等待中" }
        "requested"   { return "已请求" }
        "pending"     { return "排队中" }
        default       { if ($status) { return $status } else { return "未知" } }
    }
}

function Find-ReleaseRun {
    $uri = "https://api.github.com/repos/$Repo/actions/workflows/$Workflow/runs?per_page=30"
    $runs = @()
    try { $runs = @((Invoke-GhApi -Uri $uri).workflow_runs) } catch { return $null }
    if ($runs.Count -eq 0) { return $null }
    if ($Sha) {
        $hit = $runs | Where-Object { $_.head_sha -like "$Sha*" } | Select-Object -First 1
        if ($hit) { return $hit }
    }
    if ($Tag) {
        $hit = $runs | Where-Object { $_.head_branch -eq $Tag } | Select-Object -First 1
        if ($hit) { return $hit }
    }
    return $runs | Select-Object -First 1
}

# ---------------- 渲染 ----------------
function Write-Header([datetime]$now) {
    Write-Host ""
    Write-Host "  VOBE 三端发版 · 实时进度面板" -ForegroundColor White -NoNewline
    Write-Host ("   {0}" -f $(if ($Tag) { $Tag } else { "" })) -ForegroundColor Cyan
    Write-Host ("  " + ("-" * 84)) -ForegroundColor DarkGray
    Write-Host ("  刷新时间 {0}   仓库 {1}   每 {2}s 刷新   Ctrl+C 退出（云端构建不受影响）" -f $now.ToString("HH:mm:ss"), $Repo, $IntervalSec) -ForegroundColor DarkGray
}

function Write-RunInfo($run, [datetime]$now) {
    $created = Convert-ToLocalDate $run.created_at
    $updated = Convert-ToLocalDate $run.updated_at
    $end = $now
    if ($run.status -eq "completed" -and $updated) { $end = $updated }
    $elapsed = if ($created) { Format-Duration ($end - $created).TotalSeconds } else { "--:--" }
    $statusText = Get-RunStatusText $run.status $run.conclusion
    $statusColor = "Cyan"
    if ($run.status -eq "completed") {
        if ($run.conclusion -eq "success") { $statusColor = "Green" }
        elseif ($run.conclusion -eq "skipped") { $statusColor = "DarkGray" }
        else { $statusColor = "Red" }
    } elseif ($run.status -eq "queued") { $statusColor = "Yellow" }
    $branch = if ($run.head_branch) { $run.head_branch } else { "-" }
    $sha = if ($run.head_sha) { $run.head_sha.Substring(0, [Math]::Min(7, $run.head_sha.Length)) } else { "-" }
    $title = if ($run.display_title) { $run.display_title } else { "" }
    Write-Host ("  Run #{0}   触发 {1}   引用 {2}   提交 {3}   结果 " -f $run.run_number, $run.event, $branch, $sha) -ForegroundColor Gray -NoNewline
    Write-Host $statusText -ForegroundColor $statusColor -NoNewline
    Write-Host ("   已用时 {0}" -f $elapsed) -ForegroundColor Gray
    if ($title) { Write-Host ("  标题/说明: {0}" -f $title) -ForegroundColor DarkGray }
}

function Write-ProgressBar([int]$done, [int]$total, [string]$runStatus) {
    if ($total -le 0) { $total = 1 }
    $width = 28
    $ratio = [Math]::Min(1.0, [Math]::Max(0.0, ($done / [double]$total)))
    $filled = [int][math]::Round($width * $ratio)
    $bar = ("#" * $filled) + ("-" * ($width - $filled))
    $color = "Cyan"
    if ($done -ge $total) { $color = "Green" }
    elseif ($runStatus -eq "queued") { $color = "Yellow" }
    Write-Host ("  总体进度 [") -ForegroundColor Gray -NoNewline
    Write-Host $bar -ForegroundColor $color -NoNewline
    Write-Host ("] {0}/{1} ({2}%)" -f $done, $total, [int]($ratio * 100)) -ForegroundColor Gray
}

function Write-JobRow($spec, $job, [datetime]$now, [int]$spinTick) {
    $spinners = @("|", "/", "-", "\")
    if ($null -eq $job) {
        $badge = "WAIT"; $badgeColor = "DarkGray"
        $detail = "等待前置阶段完成"; $detailColor = "DarkGray"; $dur = "--:--"
    } else {
        $st = $job.status
        $con = $job.conclusion
        $durSec = Get-JobDurationSeconds $job $now
        $dur = if ($null -ne $durSec) { Format-Duration $durSec } else { "--:--" }
        if ($st -eq "completed") {
            switch ($con) {
                "success"   {
                    $badge = " OK "; $badgeColor = "Green"; $detail = "完成"; $detailColor = "Gray"
                    if ($job.name -eq "mirror to gitee") {
                        $skippedSteps = @($job.steps | Where-Object { $_.conclusion -eq "skipped" }).Count
                        if ($skippedSteps -gt 0) { $detail = "完成（未配置 GITEE_TOKEN，码云同步步骤已跳过）"; $detailColor = "DarkGray" }
                    }
                }
                "failure"   { $badge = "FAIL"; $badgeColor = "Red";    $detail = "失败"; $detailColor = "Red" }
                "cancelled" { $badge = "CANC"; $badgeColor = "Yellow"; $detail = "已取消"; $detailColor = "Yellow" }
                "skipped"   {
                    $badge = "SKIP"; $badgeColor = "DarkGray"; $detailColor = "DarkGray"
                    if ($job.name -eq "mirror to gitee") { $detail = "已跳过（未配置 GITEE_TOKEN 或前置未成功）" }
                    else { $detail = "已跳过" }
                }
                "timed_out" { $badge = "TIME"; $badgeColor = "Red"; $detail = "超时"; $detailColor = "Red" }
                default     { $badge = "DONE"; $badgeColor = "Gray"; $detail = if ($con) { $con } else { "完成" }; $detailColor = "Gray" }
            }
            if ($con -eq "failure" -or $con -eq "timed_out") {
                $badStep = @($job.steps | Where-Object { $_.conclusion -and $_.conclusion -notin @("success", "skipped") }) | Select-Object -First 1
                if ($badStep) { $detail = "失败于步骤: " + $badStep.name }
            }
        } elseif ($st -eq "in_progress") {
            $badge = "RUN"; $badgeColor = "Cyan"
            $detailColor = "Cyan"
            $cur = @($job.steps | Where-Object { $_.status -eq "in_progress" }) | Select-Object -First 1
            if ($cur) {
                $detail = "执行中: " + $cur.name
                if ($cur.number) { $detail = ("步骤 {0}  {1}" -f $cur.number, $cur.name) }
            } else {
                $detail = "已分配 runner，正在初始化…"
            }
        } elseif ($st -eq "queued" -or $st -eq "waiting" -or $st -eq "pending") {
            $badge = "WAIT"; $badgeColor = "Yellow"; $detail = "排队等待中"; $detailColor = "Yellow"
        } else {
            $badge = " .. "; $badgeColor = "Gray"; $detail = $st; $detailColor = "Gray"
        }
    }
    $label = Pad-Disp $spec.Label 26
    Write-Host ("  ") -NoNewline
    Write-Host ("[{0}]" -f $badge) -ForegroundColor $badgeColor -NoNewline
    Write-Host ("  {0}  {1}  " -f $label, $dur) -ForegroundColor Gray -NoNewline
    Write-Host $detail -ForegroundColor $detailColor
}

function Get-JobsSnapshot($runId) {
    $jobs = @()
    try {
        $resp = Invoke-GhApi -Uri "https://api.github.com/repos/$Repo/actions/runs/$runId/jobs?per_page=100"
        $jobs = @($resp.jobs)
    } catch { $jobs = @() }
    return ,$jobs
}

function Get-ReleaseAssets([string]$tagName) {
    if (-not $tagName) { return $null }
    try {
        $rel = Invoke-GhApi -Uri "https://api.github.com/repos/$Repo/releases/tags/$tagName"
        return $rel
    } catch { return $null }
}

function Write-ReleaseAssets($rel) {
    if ($null -eq $rel) {
        Write-Host "  Release 尚未可查询（可能正在生成或需要 GITHUB_TOKEN）" -ForegroundColor Yellow
        return
    }
    Write-Host ("  GitHub Release: {0}   发布: {1}" -f $rel.tag_name, $rel.published_at) -ForegroundColor Green
    foreach ($a in @($rel.assets)) {
        $sizeText = if ($a.size -ge 1MB) { "{0,8:N2} MB" -f ($a.size / 1MB) } else { "{0,8:N0} B " -f $a.size }
        Write-Host ("    - {0,-30} {1}" -f $a.name, $sizeText) -ForegroundColor Gray
    }
    if ($rel.html_url) { Write-Host ("  下载页: {0}" -f $rel.html_url) -ForegroundColor Cyan }
}

function Render-Panel($run, $jobs, [datetime]$now, [int]$spinTick, [string]$waitMsg) {
    if ($script:Interactive -and -not $Once) {
        try { Clear-Host } catch { }
    } elseif (-not $Once) {
        Write-Host ""
    }
    Write-Header $now
    if ($null -eq $run) {
        Write-Host ""
        Write-Host ("  {0}" -f $waitMsg) -ForegroundColor Yellow
        Write-Host ("  正在定位 release.yml 运行记录…（最多等待 {0} 分钟，Ctrl+C 退出）" -f $TimeoutMin) -ForegroundColor DarkGray
        return
    }

    Write-RunInfo $run $now
    Write-Host ""

    # 汇总每个 job
    $map = @{}
    foreach ($j in $jobs) { $map[$j.name] = $j }
    $done = 0
    $total = $script:TotalJobs
    $rows = @()
    foreach ($spec in $script:ExpectedJobs) {
        $job = $map[$spec.Name]
        if ($null -ne $job) {
            if ($job.status -eq "completed") { $done++ }
        }
        $rows += ,@{ Spec = $spec; Job = $job }
    }
    # 未知额外 job（如矩阵改名）追加展示
    $known = @($script:ExpectedJobs | ForEach-Object { $_.Name })
    foreach ($j in $jobs) {
        if ($j.name -notin $known) {
            $total++
            if ($j.status -eq "completed") { $done++ }
            $rows += ,@{ Spec = @{ Name = $j.name; Label = "   " + $j.name }; Job = $j }
        }
    }

    Write-ProgressBar $done $total $run.status
    Write-Host ""
    Write-Host ("  {0}  {1}  {2}  {3}" -f (Pad-Disp "状态" 6), (Pad-Disp "阶段" 26), (Pad-Disp "耗时" 8), "当前步骤 / 说明") -ForegroundColor DarkGray
    Write-Host ("  " + ("-" * 84)) -ForegroundColor DarkGray
    foreach ($r in $rows) { Write-JobRow $r.Spec $r.Job $now $spinTick }

    # 失败诊断
    $failed = @($jobs | Where-Object { $_.conclusion -in @("failure", "timed_out") })
    if ($failed.Count -gt 0) {
        Write-Host ""
        Write-Host "  失败诊断" -ForegroundColor Red
        foreach ($j in $failed) {
            Write-Host ("    - {0}（{1}）" -f $j.name, $j.conclusion) -ForegroundColor Red
            $badSteps = @($j.steps | Where-Object { $_.conclusion -and $_.conclusion -notin @("success", "skipped") })
            foreach ($s in $badSteps) {
                Write-Host ("        失败步骤: {0} -> {1}" -f $s.name, $s.conclusion) -ForegroundColor Red
            }
            if ($j.html_url) { Write-Host ("        日志: {0}" -f $j.html_url) -ForegroundColor DarkYellow }
        }
    }

    Write-Host ""
    $runUrl = "https://github.com/$Repo/actions/runs/$($run.id)"
    Write-Host ("  Actions: {0}" -f $runUrl) -ForegroundColor DarkGray
    if ($Tag) { Write-Host ("  Release: https://github.com/$Repo/releases/tag/{0}" -f $Tag) -ForegroundColor DarkGray }
}

# ---------------- 完成态输出 ----------------
function Write-Final($run, $jobs, [datetime]$now) {
    Write-Host ""
    Write-Host ("  " + ("=" * 84)) -ForegroundColor DarkGray
    $ok = ($run.conclusion -eq "success")
    $statusText = Get-RunStatusText $run.status $run.conclusion
    if ($ok) {
        Write-Host ("  三端发版完成：{0}   结果 {1}" -f $(if ($Tag) { $Tag } else { $run.head_branch }), $statusText) -ForegroundColor Green
    } else {
        Write-Host ("  三端发版未成功：{0}   结果 {1}" -f $(if ($Tag) { $Tag } else { $run.head_branch }), $statusText) -ForegroundColor Red
    }
    $created = Convert-ToLocalDate $run.created_at
    $updated = Convert-ToLocalDate $run.updated_at
    if ($created -and $updated) {
        Write-Host ("  总耗时: {0}" -f (Format-Duration ($updated - $created).TotalSeconds)) -ForegroundColor Gray
    }

    # 成功：展示 Release 产物（刚完成时给 3 次重试机会）
    if ($ok) {
        $rel = $null
        $tagName = $Tag
        if (-not $tagName) {
            try {
                $latest = Invoke-GhApi -Uri "https://api.github.com/repos/$Repo/releases/latest"
                $tagName = $latest.tag_name
            } catch { $tagName = "" }
        }
        $tries = if ($Once) { 1 } else { 4 }
        for ($i = 0; $i -lt $tries; $i++) {
            $rel = Get-ReleaseAssets $tagName
            if ($rel) { break }
            if ($i -lt ($tries - 1)) { Start-Sleep -Seconds 3; Write-Host "  等待 Release 产物索引更新…" -ForegroundColor DarkGray }
        }
        if ($rel) {
            Write-ReleaseAssets $rel
        } elseif ($tagName) {
            Write-Host ("  Release 已触发但产物索引尚未刷新，稍后可打开：https://github.com/{0}/releases/tag/{1}" -f $Repo, $tagName) -ForegroundColor Yellow
        }
    } else {
        $failed = @($jobs | Where-Object { $_.conclusion -in @("failure", "timed_out") })
        if ($failed.Count -gt 0) {
            Write-Host "  失败阶段:" -ForegroundColor Red
            foreach ($j in $failed) {
                Write-Host ("    - {0}" -f $j.name) -ForegroundColor Red
                $badSteps = @($j.steps | Where-Object { $_.conclusion -and $_.conclusion -notin @("success", "skipped") })
                foreach ($s in $badSteps) { Write-Host ("        失败步骤: {0} -> {1}" -f $s.name, $s.conclusion) -ForegroundColor Red }
                if ($j.html_url) { Write-Host ("        日志: {0}" -f $j.html_url) -ForegroundColor DarkYellow }
            }
        }
    }
    Write-Host ("  Actions 运行页: https://github.com/{0}/actions/runs/{1}" -f $Repo, $run.id) -ForegroundColor Cyan
    Write-Host ("  " + ("=" * 84)) -ForegroundColor DarkGray
}

# ---------------- 主循环 ----------------
$exitCode = 0
$spinTick = 0
$deadline = (Get-Date).AddMinutes($TimeoutMin)
$lastRun = $null
$lastJobs = @()
$cursorHidden = $false
try {
    if ($script:Interactive -and -not $Once) {
        try { [Console]::CursorVisible = $false; $cursorHidden = $true } catch { }
    }
    while ($true) {
        $now = Get-Date
        try {
            if (-not $RunId) {
                $found = Find-ReleaseRun
                if ($found) { $RunId = [long]$found.id }
            }
            $run = $null
            $jobs = @()
            if ($RunId) {
                $run = Invoke-GhApi -Uri "https://api.github.com/repos/$Repo/actions/runs/$RunId"
                $jobs = Get-JobsSnapshot $RunId
            }
            $lastRun = $run
            $lastJobs = $jobs
            $spinTick++
            Render-Panel $run $jobs $now $spinTick "尚未找到 release.yml 的运行记录（推送 tag 后通常几秒内出现）"

            if ($null -ne $run -and $run.status -eq "completed") {
                if ($Once) {
                    Write-Final $run $jobs $now
                } else {
                    # 清屏后给一份干净的完成态报告
                    if ($script:Interactive) { try { Clear-Host } catch { } }
                    Write-Header $now
                    Write-RunInfo $run $now
                    Write-Host ""
                    $done = @($jobs | Where-Object { $_.status -eq "completed" }).Count
                    $total = [Math]::Max($script:TotalJobs, $jobs.Count)
                    Write-ProgressBar $done $total $run.status
                    Write-Host ""
                    foreach ($spec in $script:ExpectedJobs) {
                        $job = @($jobs | Where-Object { $_.name -eq $spec.Name }) | Select-Object -First 1
                        Write-JobRow $spec $job $now $spinTick
                    }
                    Write-Final $run $jobs $now
                }
                if ($run.conclusion -ne "success") { $exitCode = 1 }
                break
            }
            if ($Once) { break }
            if ($now -ge $deadline) {
                Write-Host ""
                Write-Host ("  等待超时（{0} 分钟），云端流水线可能仍在继续，请打开 Actions 页面查看。" -f $TimeoutMin) -ForegroundColor Red
                $exitCode = 2
                break
            }
        } catch {
            if ($Once) {
                Write-Host ("  [查询失败] {0}" -f $_.Exception.Message) -ForegroundColor Red
                $exitCode = 3
                break
            }
            if ($script:Interactive) { try { Clear-Host } catch { } }
            Write-Header $now
            Write-Host ("  查询 GitHub API 暂时失败：{0}" -f $_.Exception.Message) -ForegroundColor Yellow
            Write-Host ("  将在 {0} 秒后自动重试…（如需鉴权请设置 GITHUB_TOKEN 或确认 git 凭据已保存）" -f $IntervalSec) -ForegroundColor DarkGray
            if ($now -ge $deadline) { $exitCode = 2; break }
        }
        Start-Sleep -Seconds $IntervalSec
    }
} finally {
    if ($cursorHidden) { try { [Console]::CursorVisible = $true } catch { } }
}

if ($PauseOnExit -and $script:Interactive -and -not $Once) {
    Write-Host ""
    Write-Host "  按任意键关闭面板…" -ForegroundColor DarkGray
    try { [void]$Host.UI.RawUI.ReadKey("NoEcho,IncludeKeyDown") } catch { }
}
exit $exitCode
