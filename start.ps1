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
    cmd.exe /d /c "chcp 65001 >nul"
} catch {
}

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$PgBin = Join-Path $Root ".local\pgsql\bin"
$PgData = Join-Path $Root ".local\pgdata"
$Api = Join-Path $Root "apps\api"
$Venv = Join-Path $Api ".venv"
$Web = Join-Path $Root "apps\web"
$Run = Join-Path $Root ".local\run"
New-Item -ItemType Directory -Force -Path $Run | Out-Null

function Exit-Script([int]$Code) {
    [Environment]::Exit($Code)
}

function Fail([string]$Message) {
    Write-Host $Message
    Exit-Script 1
}

function Get-Listener([int]$Port) {
    $line = netstat -ano | Select-String -Pattern ":$Port\s" | Select-String -Pattern "LISTENING" | Select-Object -First 1
    if (-not $line) { return $null }
    $pidValue = [int](($line.ToString() -split "\s+")[-1])
    $texts = @()
    $current = $pidValue
    $guard = 0
    while ($current -and $guard -lt 5) {
        $proc = Get-CimInstance Win32_Process -Filter "ProcessId=$current"
        if (-not $proc) { break }
        if ($proc.Name -match '^(explorer|cursor|Code)\.exe$') { break }
        $texts += "$($proc.ExecutablePath) $($proc.CommandLine)"
        if ($proc.ParentProcessId -eq $current) { break }
        $current = [int]$proc.ParentProcessId
        $guard++
    }
    [pscustomobject]@{
        Pid = $pidValue
        Text = ($texts -join " ")
    }
}

function Test-Ours($Listener, [string]$Marker) {
    if (-not $Listener) { return $false }
    return ($Listener.Text -match [regex]::Escape("GEO-Intelligent-Marketing") -and $Listener.Text -match $Marker)
}

function Get-CurlExe {
    $system = Join-Path $env:SystemRoot "System32\curl.exe"
    if (Test-Path -LiteralPath $system) { return $system }
    $found = Get-Command curl.exe -ErrorAction SilentlyContinue
    if ($found) { return $found.Source }
    return $null
}

function Test-LocalHttp([string]$Url, [string]$Curl) {
    $previous = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    $raw = & $Curl --noproxy "*" --silent --connect-timeout 2 --max-time 3 --output NUL --write-out "%{http_code}" -- $Url 2>$null
    $exitCode = $LASTEXITCODE
    $ErrorActionPreference = $previous
    $text = ("$raw").Trim()
    $status = 0
    if ($text -match '^\d{3}$') { $status = [int]$text }
    [pscustomobject]@{
        Url = $Url
        Status = $status
        Exit = $exitCode
        Ok = ($exitCode -eq 0 -and $status -ge 200 -and $status -lt 500)
    }
}

function Wait-LocalHttp([string]$Url, [string]$Curl, [int]$Seconds) {
    $deadline = (Get-Date).AddSeconds($Seconds)
    $last = $null
    $attempt = 0
    while ((Get-Date) -lt $deadline) {
        $attempt++
        $last = Test-LocalHttp $Url $Curl
        if ($last.Ok) { return $last }
        if (($attempt % 5) -eq 0) {
            Write-Host ("仍在等待 {0} ，最近 HTTP {1} ，curl 退出码 {2}" -f $Url, $last.Status, $last.Exit)
        }
        Start-Sleep -Milliseconds 400
    }
    if (-not $last) { $last = Test-LocalHttp $Url $Curl }
    return $last
}

function Write-HttpResult([string]$Label, $Result) {
    $state = "失败"
    if ($Result.Ok) { $state = "就绪" }
    Write-Host ("{0}{1}：{2} HTTP {3} ，curl 退出码 {4}" -f $Label, $state, $Result.Url, $Result.Status, $Result.Exit)
}

function Get-FileLength([string]$Path) {
    if (-not (Test-Path -LiteralPath $Path)) { return 0 }
    return [int64](Get-Item -LiteralPath $Path).Length
}

function Show-NewLog([string]$Path, [int64]$Start) {
    if (-not (Test-Path -LiteralPath $Path)) {
        Write-Host "没有生成 $Path"
        return
    }
    $length = Get-FileLength $Path
    if ($length -le $Start) {
        Write-Host "这次启动没有向 $Path 写入新内容。"
        return
    }
    $stream = [System.IO.File]::Open($Path, [System.IO.FileMode]::Open, [System.IO.FileAccess]::Read, [System.IO.FileShare]::ReadWrite)
    try {
        $from = $Start
        if (($length - $Start) -gt 4000) { $from = $length - 4000 }
        [void]$stream.Seek($from, [System.IO.SeekOrigin]::Begin)
        $reader = New-Object System.IO.StreamReader($stream, [System.Text.Encoding]::UTF8)
        Write-Host ($reader.ReadToEnd())
        $reader.Dispose()
    } finally {
        $stream.Dispose()
    }
}

function Start-Detached([string]$LaunchFile, [string]$LogFile, [string]$WorkingDirectory) {
    $wrapper = "$LaunchFile.run.cmd"
    @(
        "@echo off",
        "cd /d `"$WorkingDirectory`"",
        "call `"$LaunchFile`" >> `"$LogFile`" 2>&1"
    ) | Set-Content -LiteralPath $wrapper -Encoding ascii
    Start-Process -FilePath $wrapper -WorkingDirectory $WorkingDirectory -WindowStyle Hidden | Out-Null
}

Write-Host "见引 GEO 启动"
Write-Host ""

$curl = Get-CurlExe
if (-not $curl) { Fail "失败：找不到 curl.exe，无法分别检测前端和后端。" }
Write-Host "健康检测使用 $curl --noproxy *"

$pgctl = Join-Path $PgBin "pg_ctl.exe"
$ready = Join-Path $PgBin "pg_isready.exe"
if (-not (Test-Path -LiteralPath $pgctl)) { Fail "失败：找不到 PostgreSQL 程序。期望路径：$pgctl" }
if (-not (Test-Path -LiteralPath (Join-Path $PgData "PG_VERSION"))) { Fail "失败：找不到本项目的数据库数据目录。期望路径：$PgData" }
if (-not (Test-Path -LiteralPath (Join-Path $Venv "Scripts\python.exe"))) { Fail "失败：找不到 Python 虚拟环境。期望路径：$Venv\Scripts\python.exe" }
if (-not (Test-Path -LiteralPath (Join-Path $Venv "Scripts\activate.bat"))) { Fail "失败：找不到虚拟环境激活脚本。期望路径：$Venv\Scripts\activate.bat" }
if (-not (Get-Command npm -ErrorAction SilentlyContinue)) { Fail "失败：没有找到 npm。请先安装 Node.js，并确认 npm 已加入系统 PATH。" }

Write-Host "[1/5] 检查 PostgreSQL"
& $pgctl -D $PgData status *> (Join-Path $Run "pg-status.txt")
$pgCode = $LASTEXITCODE
if ($pgCode -eq 0) {
    Write-Host "PostgreSQL 已在运行，不再重复启动。"
} elseif ($pgCode -eq 3) {
    Write-Host "正在启动 PostgreSQL..."
    $pgLog = Join-Path $Run "postgres.log"
    $pgStart = Join-Path $Run "pg-start.txt"
    cmd.exe /d /c "`"$pgctl`" -D `"$PgData`" -l `"$pgLog`" -w -t 40 start > `"$pgStart`" 2>&1"
    if ($LASTEXITCODE -ne 0) {
        Write-Host "数据库未就绪：pg_ctl 退出码 $LASTEXITCODE"
        Get-Content -LiteralPath $pgStart -ErrorAction SilentlyContinue
        if (Test-Path -LiteralPath $pgLog) {
            Write-Host "数据库日志："
            Get-Content -LiteralPath $pgLog -Tail 40
        }
        Exit-Script 1
    }
    Write-Host "PostgreSQL 已启动。"
} else {
    Write-Host "数据库未就绪：无法判断 PostgreSQL 状态，pg_ctl 退出码 $pgCode。"
    Get-Content -LiteralPath (Join-Path $Run "pg-status.txt") -ErrorAction SilentlyContinue
    Exit-Script 1
}

& $ready -h 127.0.0.1 -p 5432
if ($LASTEXITCODE -ne 0) { Fail "数据库未就绪：PostgreSQL 还不能在 127.0.0.1:5432 接受连接。pg_isready 退出码 $LASTEXITCODE" }
Write-Host "数据库就绪：127.0.0.1:5432"

Write-Host "[2/5] 激活并检查 Python 虚拟环境"
$py = Join-Path $Venv "Scripts\python.exe"
& $py -c "import uvicorn, fastapi" *> (Join-Path $Run "pycheck.txt")
if ($LASTEXITCODE -ne 0) {
    Write-Host "失败：虚拟环境里的 Python 无法导入后端依赖。"
    Get-Content -LiteralPath (Join-Path $Run "pycheck.txt")
    Exit-Script 1
}
Write-Host "已使用虚拟环境：$Venv"

$apiLog = Join-Path $Run "api.log"
$webLog = Join-Path $Run "web.log"
$apiLogStart = Get-FileLength $apiLog
$webLogStart = Get-FileLength $webLog

Write-Host "[3/5] 检查 FastAPI"
$apiListener = Get-Listener 8000
if ($apiListener) {
    if (-not (Test-Ours $apiListener "uvicorn")) {
        Write-Host "后端未启动：127.0.0.1:8000 已被其他程序占用，没有启动第二个后端。"
        Write-Host "占用进程 $($apiListener.Pid)："
        Write-Host $apiListener.Text
        Exit-Script 1
    }
    Write-Host "FastAPI 已在运行，不再重复启动。进程 $($apiListener.Pid)"
} else {
    Write-Host "正在后台启动 FastAPI..."
    $launch = Join-Path $Run "api-launch.cmd"
    @(
        "@echo off",
        "chcp 65001 >nul",
        "set PYTHONIOENCODING=utf-8",
        "set PYTHONUTF8=1",
        "cd /d `"$Api`"",
        "call `"$Venv\Scripts\activate.bat`"",
        "`"$Venv\Scripts\python.exe`" -m uvicorn app.main:app --host 127.0.0.1 --port 8000"
    ) | Set-Content -LiteralPath $launch -Encoding ascii
    Start-Detached $launch $apiLog $Api
}

Write-Host "[4/5] 检查 React 前端"
$webListener = Get-Listener 5173
if ($webListener) {
    if (-not (Test-Ours $webListener "vite")) {
        Write-Host "前端未启动：5173 端口已被其他程序占用，没有启动第二个前端。"
        Write-Host "占用进程 $($webListener.Pid)："
        Write-Host $webListener.Text
        Exit-Script 1
    }
    Write-Host "前端已在运行，不再重复启动。进程 $($webListener.Pid)"
} else {
    Write-Host "正在后台启动前端..."
    $launch = Join-Path $Run "web-launch.cmd"
    @(
        "@echo off",
        "chcp 65001 >nul",
        "cd /d `"$Web`"",
        "npm run dev"
    ) | Set-Content -LiteralPath $launch -Encoding ascii
    Start-Detached $launch $webLog $Web
}

Write-Host "[5/5] 分别检测前后端"
$apiUrl = "http://127.0.0.1:8000/api/health"
$webUrl = "http://127.0.0.1:5173/"
Write-Host "后端检测 $apiUrl"
$apiResult = Wait-LocalHttp $apiUrl $curl 40
Write-HttpResult "后端" $apiResult
if (-not $apiResult.Ok) {
    $docs = Test-LocalHttp "http://127.0.0.1:8000/docs" $curl
    Write-Host ("后端备用 /docs：HTTP {0} ，curl 退出码 {1}" -f $docs.Status, $docs.Exit)
    Write-Host "后端这次启动新增的日志："
    Show-NewLog $apiLog $apiLogStart
}

Write-Host "前端检测 $webUrl"
$webResult = Wait-LocalHttp $webUrl $curl 40
Write-HttpResult "前端" $webResult
if (-not $webResult.Ok) {
    Write-Host "前端这次启动新增的日志："
    Show-NewLog $webLog $webLogStart
}

if (-not $apiResult.Ok -or -not $webResult.Ok) {
    Write-Host "启动未完成。后端 HTTP $($apiResult.Status)，前端 HTTP $($webResult.Status)。"
    Exit-Script 1
}

Write-Host ""
Write-Host "服务已就绪。正在打开浏览器：$webUrl"
Start-Process $webUrl
Exit-Script 0
