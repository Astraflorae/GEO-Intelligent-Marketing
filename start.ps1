$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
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
$Api = Join-Path $Root "apps\api"
$Venv = Join-Path $Api ".venv"
$Web = Join-Path $Root "apps\web"
$Run = Join-Path $Root ".local\run"
New-Item -ItemType Directory -Force -Path $Run | Out-Null

function Fail([string]$Message) {
    Write-Host $Message
    exit 1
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

function Wait-Url([string]$Url, [int]$Seconds = 40, [switch]$Quiet) {
    $deadline = (Get-Date).AddSeconds($Seconds)
    $attempt = 0
    while ((Get-Date) -lt $deadline) {
        $attempt++
        try {
            $request = [System.Net.HttpWebRequest]::Create($Url)
            $request.Method = "GET"
            $request.Timeout = 2000
            $request.ReadWriteTimeout = 2000
            $request.KeepAlive = $false
            $request.AllowAutoRedirect = $true
            $request.Proxy = [System.Net.GlobalProxySelection]::GetEmptyWebProxy()
            $response = $request.GetResponse()
            $code = [int]$response.StatusCode
            $response.Close()
            if ($code -ge 200 -and $code -lt 500) { return $true }
        } catch [System.Net.WebException] {
            $httpResponse = $_.Exception.Response
            if ($httpResponse) {
                $code = [int]$httpResponse.StatusCode
                $httpResponse.Close()
                if ($code -ge 200 -and $code -lt 500) { return $true }
            }
        } catch {
        }
        if (-not $Quiet -and ($attempt % 5) -eq 0) {
            Write-Host "仍在等待 $Url ..."
        }
        Start-Sleep -Milliseconds 500
    }
    return $false
}

function Start-HiddenCmd([string]$LaunchFile, [string]$LogFile, [string]$WorkingDirectory) {
    $info = New-Object System.Diagnostics.ProcessStartInfo
    $info.FileName = "cmd.exe"
    $info.Arguments = "/c `"$LaunchFile`" >> `"$LogFile`" 2>&1"
    $info.WorkingDirectory = $WorkingDirectory
    $info.WindowStyle = [System.Diagnostics.ProcessWindowStyle]::Hidden
    $info.CreateNoWindow = $true
    $info.UseShellExecute = $true
    [void][System.Diagnostics.Process]::Start($info)
}

function Wait-AnyUrl([string[]]$Urls, [int]$Seconds = 40) {
    $deadline = (Get-Date).AddSeconds($Seconds)
    $attempt = 0
    Write-Host ("探测 " + ($Urls -join " 或 "))
    while ((Get-Date) -lt $deadline) {
        foreach ($url in $Urls) {
            if (Wait-Url $url -Seconds 1 -Quiet) { return $url }
        }
        $attempt++
        if (($attempt % 5) -eq 0) {
            Write-Host "仍在等待后端就绪 ..."
        }
    }
    return $null
}

Write-Host "见引 GEO 启动"
Write-Host ""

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
    cmd.exe /c "`"$pgctl`" -D `"$PgData`" -l `"$pgLog`" -w -t 40 start > `"$pgStart`" 2>&1"
    if ($LASTEXITCODE -ne 0) {
        Write-Host "失败：PostgreSQL 没有启动。pg_ctl 输出："
        Get-Content -LiteralPath $pgStart -ErrorAction SilentlyContinue
        if (Test-Path -LiteralPath $pgLog) {
            Write-Host "数据库日志："
            Get-Content -LiteralPath $pgLog -Tail 40
        }
        exit 1
    }
    Write-Host "PostgreSQL 已启动。"
} else {
    Write-Host "失败：无法判断 PostgreSQL 状态，pg_ctl 退出码 $pgCode。"
    Get-Content -LiteralPath (Join-Path $Run "pg-status.txt") -ErrorAction SilentlyContinue
    exit 1
}

& $ready -h 127.0.0.1 -p 5432
if ($LASTEXITCODE -ne 0) { Fail "失败：本项目的 PostgreSQL 还不能在 127.0.0.1:5432 接受连接。" }

Write-Host "[2/5] 激活并检查 Python 虚拟环境"
$py = Join-Path $Venv "Scripts\python.exe"
& $py -c "import uvicorn, fastapi" *> (Join-Path $Run "pycheck.txt")
if ($LASTEXITCODE -ne 0) {
    Write-Host "失败：虚拟环境里的 Python 无法导入后端依赖。"
    Get-Content -LiteralPath (Join-Path $Run "pycheck.txt")
    exit 1
}
Write-Host "已使用虚拟环境：$Venv"

Write-Host "[3/5] 检查 FastAPI"
$apiListener = Get-Listener 8000
if ($apiListener) {
    if (-not (Test-Ours $apiListener "uvicorn")) {
        Write-Host "失败：127.0.0.1:8000 已被其他程序占用，没有启动第二个后端。"
        Write-Host "占用进程 $($apiListener.Pid)："
        Write-Host $apiListener.Text
        exit 1
    }
    Write-Host "FastAPI 已在运行，不再重复启动。"
} else {
    Write-Host "正在启动 FastAPI..."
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
    Start-HiddenCmd $launch (Join-Path $Run "api.log") $Api
}

Write-Host "[4/5] 检查 React 前端"
$webListener = Get-Listener 5173
if ($webListener) {
    if (-not (Test-Ours $webListener "vite")) {
        Write-Host "失败：5173 端口已被其他程序占用，没有启动第二个前端。"
        Write-Host "占用进程 $($webListener.Pid)："
        Write-Host $webListener.Text
        exit 1
    }
    Write-Host "前端已在运行，不再重复启动。"
} else {
    Write-Host "正在启动前端..."
    $launch = Join-Path $Run "web-launch.cmd"
    @(
        "@echo off",
        "chcp 65001 >nul",
        "cd /d `"$Web`"",
        "npm run dev"
    ) | Set-Content -LiteralPath $launch -Encoding ascii
    Start-HiddenCmd $launch (Join-Path $Run "web.log") $Web
}

Write-Host "[5/5] 等待服务就绪"
$readyApi = Wait-AnyUrl @("http://127.0.0.1:8000/api/health", "http://127.0.0.1:8000/docs") 40
if (-not $readyApi) {
    Write-Host "失败：FastAPI 在 40 秒内没有就绪（已探测 /api/health 与 /docs）。最近的后端日志："
    $log = Join-Path $Run "api.log"
    if (Test-Path -LiteralPath $log) { Get-Content -LiteralPath $log -Tail 40 } else { Write-Host "没有生成 $log。" }
    exit 1
}
Write-Host "后端就绪：$readyApi"

$webUrl = "http://127.0.0.1:5173/"
Write-Host "探测 $webUrl"
if (-not (Wait-Url $webUrl 40)) {
    Write-Host "失败：前端在 40 秒内没有就绪（http://127.0.0.1:5173/）。最近的前端日志："
    $log = Join-Path $Run "web.log"
    if (Test-Path -LiteralPath $log) { Get-Content -LiteralPath $log -Tail 40 } else { Write-Host "没有生成 $log。" }
    exit 1
}

Write-Host ""
Write-Host "服务已就绪。正在打开浏览器：$webUrl"
Start-Process $webUrl
exit 0
