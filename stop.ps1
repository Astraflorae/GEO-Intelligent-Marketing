$ErrorActionPreference = "Continue"
$ProgressPreference = "SilentlyContinue"
if (Get-Variable -Name PSNativeCommandUseErrorActionPreference -ErrorAction SilentlyContinue) {
    $PSNativeCommandUseErrorActionPreference = $false
}
try {
    $utf8 = New-Object System.Text.UTF8Encoding $false
    [Console]::InputEncoding = $utf8
    [Console]::OutputEncoding = $utf8
    $OutputEncoding = $utf8
    cmd.exe /c "chcp 65001 >nul"
} catch {
}

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$PgBin = Join-Path $Root ".local\pgsql\bin"
$PgData = Join-Path $Root ".local\pgdata"
$Run = Join-Path $Root ".local\run"
New-Item -ItemType Directory -Force -Path $Run | Out-Null
$failed = $false

function Get-Listener([int]$Port) {
    $line = netstat -ano | Select-String -Pattern ":$Port\s" | Select-String -Pattern "LISTENING" | Select-Object -First 1
    if (-not $line) { return $null }
    $pidValue = [int](($line.ToString() -split "\s+")[-1])
    $texts = @()
    $killPid = $pidValue
    $current = $pidValue
    $guard = 0
    while ($current -and $guard -lt 5) {
        $proc = Get-CimInstance Win32_Process -Filter "ProcessId=$current"
        if (-not $proc) { break }
        if ($proc.Name -match '^(explorer|cursor|Code)\.exe$') { break }
        $text = "$($proc.ExecutablePath) $($proc.CommandLine)"
        $texts += $text
        if ($text -match [regex]::Escape("GEO-Intelligent-Marketing")) { $killPid = $current }
        if ($proc.ParentProcessId -eq $current) { break }
        $current = [int]$proc.ParentProcessId
        $guard++
    }
    [pscustomobject]@{
        Pid = $pidValue
        KillPid = $killPid
        Text = ($texts -join " ")
    }
}

function Stop-ProjectListener([int]$Port, [string]$Marker, [string]$Label) {
    $listener = Get-Listener $Port
    if (-not $listener) {
        Write-Host "${Label}没有在运行。"
        return
    }
    $ours = $listener.Text -match [regex]::Escape("GEO-Intelligent-Marketing") -and $listener.Text -match $Marker
    if (-not $ours) {
        Write-Host "${Label}端口 $Port 由其他程序占用，已跳过，没有结束它。"
        Write-Host "进程 $($listener.Pid)："
        Write-Host $listener.Text
        return
    }
    & taskkill.exe /PID $listener.KillPid /T /F *> (Join-Path $Run "kill.txt")
    if ($LASTEXITCODE -ne 0) {
        Write-Host "结束${Label}失败。"
        Get-Content -LiteralPath (Join-Path $Run "kill.txt") -ErrorAction SilentlyContinue
        $script:failed = $true
        return
    }
    Write-Host "已关闭${Label}，进程 $($listener.Pid)。"
}

Write-Host "见引 GEO 停止"
Write-Host ""
Write-Host "只关闭本项目的前端、后端和这一份数据库，不按程序名结束其他进程。"
Write-Host ""

$pgctl = Join-Path $PgBin "pg_ctl.exe"
if (-not (Test-Path -LiteralPath $pgctl)) {
    Write-Host "失败：找不到本项目的 pg_ctl.exe，没有尝试关闭任何数据库。"
    Write-Host "期望路径：$pgctl"
    exit 1
}
if (-not (Test-Path -LiteralPath (Join-Path $PgData "PG_VERSION"))) {
    Write-Host "失败：找不到本项目的数据目录，没有尝试关闭任何数据库。"
    Write-Host "期望路径：$PgData"
    exit 1
}

Write-Host "[1/3] 关闭前端"
Stop-ProjectListener 5173 "vite" "前端"
Write-Host "[2/3] 关闭 FastAPI"
Stop-ProjectListener 8000 "uvicorn" "后端"
Write-Host "[3/3] 关闭 PostgreSQL"
& $pgctl -D $PgData status *> (Join-Path $Run "pg-status.txt")
$pgCode = $LASTEXITCODE
if ($pgCode -eq 0) {
    cmd.exe /c "`"$pgctl`" -D `"$PgData`" -w -t 40 -m fast stop > `"$Run\pg-stop.txt`" 2>&1"
    if ($LASTEXITCODE -ne 0) {
        Write-Host "失败：本项目的 PostgreSQL 没有停止。pg_ctl 输出："
        Get-Content -LiteralPath (Join-Path $Run "pg-stop.txt") -ErrorAction SilentlyContinue
        $failed = $true
    } else {
        Write-Host "PostgreSQL 已停止。"
    }
} elseif ($pgCode -eq 3) {
    Write-Host "PostgreSQL 没有在运行。"
} else {
    Write-Host "无法确认本项目数据库的状态，没有执行停止。pg_ctl 退出码 $pgCode。"
    Get-Content -LiteralPath (Join-Path $Run "pg-status.txt") -ErrorAction SilentlyContinue
    $failed = $true
}

Write-Host ""
if ($failed) {
    Write-Host "停止未完成。上面是前端、后端和数据库各自的结果。"
    [Environment]::Exit(1)
}
Write-Host "本项目的服务已停止。"
[Environment]::Exit(0)
