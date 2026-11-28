param(
    [string]$SourceRoot = 'D:\GraduationProject',
    [int]$Port = 9750,
    [switch]$NoBrowser
)

$ErrorActionPreference = 'Stop'
$taskPython = Join-Path $SourceRoot 'venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $taskPython)) {
    $taskPython = (Get-Command python -ErrorAction Stop).Source
}
$taskUrl = "http://127.0.0.1:$Port"
$taskRunning = $false
try {
    $taskStatus = Invoke-RestMethod "$taskUrl/api/status" -TimeoutSec 2
    $taskRunning = $taskStatus.service -eq 'graduation-project-graph'
    if (-not $taskRunning) { throw "Port $Port is used by another service." }
} catch {
    if ($_.Exception.Message -eq "Port $Port is used by another service.") { throw }
}

if (-not $taskRunning) {
    $taskServer = Join-Path $PSScriptRoot 'server.py'
    $taskArguments = @('-u', ('"' + $taskServer + '"'), '--source-root', ('"' + $SourceRoot + '"'), '--port', $Port)
    Start-Process -FilePath $taskPython -ArgumentList $taskArguments -WorkingDirectory $PSScriptRoot -WindowStyle Hidden `
        -RedirectStandardOutput (Join-Path $PSScriptRoot 'graph-server.log') `
        -RedirectStandardError (Join-Path $PSScriptRoot 'graph-server-error.log') | Out-Null
    for ($taskAttempt = 0; $taskAttempt -lt 20; $taskAttempt++) {
        try {
            $taskStatus = Invoke-RestMethod "$taskUrl/api/status" -TimeoutSec 1
            if ($taskStatus.service -eq 'graduation-project-graph') { $taskRunning = $true; break }
        } catch { }
        Start-Sleep -Milliseconds 250
    }
    if (-not $taskRunning) { throw 'The graph service did not start. Check graph-server-error.log.' }
}
if (-not $NoBrowser) { Start-Process "$taskUrl/index.html" }
Write-Output "Graph viewer is running at $taskUrl/index.html"
