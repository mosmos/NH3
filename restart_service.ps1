$ErrorActionPreference = 'Stop'

$pythonExe = 'C:\Program Files\ArcGIS\Pro\bin\Python\envs\arcgispro-py3\python.exe'
$port = 8009
$logDir = Join-Path $PSScriptRoot 'logs'

function Get-PortOwners {
    @(Get-NetTCPConnection -State Listen -ErrorAction Stop |
        Where-Object { $_.LocalPort -eq $port } |
        Select-Object -ExpandProperty OwningProcess -Unique)
}

function Show-BlockingPids($processIds) {
    foreach ($processId in $processIds) {
        Write-Host "Port $port is held by PID $processId."
    }
    Write-Host 'If appropriate, end the PID in Task Manager (Details tab), then run this script again.'
}

try {
    if (-not (Test-Path -LiteralPath $pythonExe -PathType Leaf)) {
        throw "Python interpreter not found: $pythonExe"
    }
    if (-not (Test-Path -LiteralPath $logDir -PathType Container)) {
        New-Item -ItemType Directory -Path $logDir -ErrorAction Stop | Out-Null
    }

    $owners = @(Get-PortOwners)
    if ($owners.Count -gt 1) {
        Show-BlockingPids $owners
        throw "More than one process is listening on port $port; none was stopped."
    }

    if ($owners.Count -eq 1) {
        $processId = [int]$owners[0]
        try {
            $processInfo = Get-CimInstance Win32_Process -Filter "ProcessId = $processId" -ErrorAction Stop
        } catch {
            Show-BlockingPids @($processId)
            throw "Could not inspect PID $processId. $($_.Exception.Message)"
        }
        if (-not $processInfo -or
            -not $processInfo.CreationDate -or
            $processInfo.ExecutablePath -ne $pythonExe -or
            $processInfo.CommandLine -notmatch '(^|\s)-m\s+uvicorn(\s|$)' -or
            $processInfo.CommandLine -notmatch '(^|\s)app:app(\s|$)' -or
            $processInfo.CommandLine -notmatch "(^|\s)--port(?:=|\s+)$port(\s|$)") {
            Show-BlockingPids @($processId)
            throw 'The listener could not be identified as the expected service; it was not stopped.'
        }

        Write-Host "PID $processId appears to be the service listening on port $port."
        Write-Host 'Restarting will interrupt any jobs currently being processed.'
        if ((Read-Host 'Type YES to stop this PID and restart') -cne 'YES') {
            Write-Host "Cancelled. PID $processId was not stopped."
            exit 1
        }

        $currentOwners = @(Get-PortOwners)
        try {
            $currentInfo = Get-CimInstance Win32_Process -Filter "ProcessId = $processId" -ErrorAction Stop
        } catch {
            Show-BlockingPids @($processId)
            throw "Could not recheck PID $processId. $($_.Exception.Message)"
        }
        if ($currentOwners.Count -ne 1 -or $currentOwners[0] -ne $processId -or
            -not $currentInfo -or $currentInfo.CreationDate -ne $processInfo.CreationDate) {
            Show-BlockingPids $currentOwners
            throw 'The port owner changed; no process was stopped.'
        }

        try {
            Stop-Process -Id $processId -ErrorAction Stop
            Wait-Process -Id $processId -Timeout 15 -ErrorAction Stop
        } catch {
            if (Get-Process -Id $processId -ErrorAction SilentlyContinue) {
                Show-BlockingPids @($processId)
                throw "Could not stop PID $processId. $($_.Exception.Message)"
            }
        }
    }

    $owners = @(Get-PortOwners)
    if ($owners.Count -gt 0) {
        Show-BlockingPids $owners
        throw "Port $port is still in use; the service was not started."
    }

    $logId = '{0}-{1}' -f (Get-Date -Format 'yyyyMMdd-HHmmss'), [guid]::NewGuid().ToString('N')
    $stdoutLog = Join-Path $logDir "service-$logId.out.log"
    $stderrLog = Join-Path $logDir "service-$logId.err.log"
    $started = Start-Process -FilePath $pythonExe `
        -ArgumentList @('-m', 'uvicorn', 'app:app', '--host', '0.0.0.0', '--port', "$port") `
        -WorkingDirectory $PSScriptRoot -RedirectStandardOutput $stdoutLog `
        -RedirectStandardError $stderrLog -PassThru -ErrorAction Stop

    Write-Host "Started PID $($started.Id). Waiting for the service to become ready..."
    Write-Host "Output log: $stdoutLog"
    Write-Host "Error log:  $stderrLog"

    $deadline = (Get-Date).AddSeconds(90)
    do {
        Start-Sleep -Seconds 2
        $running = Get-Process -Id $started.Id -ErrorAction SilentlyContinue
        if (-not $running) {
            throw "Service PID $($started.Id) exited. Check the error log: $stderrLog"
        }
        $owners = @(Get-PortOwners)
        if ($owners.Count -gt 0 -and $started.Id -notin $owners) {
            Show-BlockingPids $owners
            throw "Another process is using port $port. Service PID $($started.Id) was not stopped."
        }
        if ($started.Id -in $owners) {
            try {
                $health = Invoke-RestMethod -Uri "http://127.0.0.1:$port/health" -TimeoutSec 15
                if ($health.status -in @('ok', 'degraded') -and $health.checks) {
                    Write-Host "Service is responding on port $port (PID $($started.Id), health: $($health.status))."
                    if ($health.status -ne 'ok') {
                        Write-Warning 'The service is running, but a health dependency check failed.'
                    }
                    exit 0
                }
            } catch {
                Write-Host "Waiting for health response: $($_.Exception.Message)"
            }
        }
    } while ((Get-Date) -lt $deadline)

    throw "Service PID $($started.Id) did not become ready in 90 seconds. Check: $stderrLog"
} catch {
    Write-Host "ERROR: $($_.Exception.Message)"
    exit 1
}
