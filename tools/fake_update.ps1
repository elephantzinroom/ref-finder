<#
DEVELOPER-ONLY (0.28.4): push a fake update to the INSTALLED app, no GitHub.

    .\tools\fake_update.ps1 -Version 0.29.0 [-Notes "text"]    # writes version.json, starts the local server (127.0.0.1) if it is not running, starts the installed app pointed at it
    .\tools\fake_update.ps1 -Version 0.28.4                    # the same version as the app: "up to date"
    .\tools\fake_update.ps1 -Stop                              # stops the server (the app then shows "couldn't check: no internet connection")

Running it again with another -Version is pushing a new update. The app asks the address in WRF_VERSION_URL (set only for the app this script starts).
Optional: -App "C:\path\WeaponReferenceFinder.exe" (default: the per-user install), -Port 8765.
#>
param(
    [string]$Version,
    [string]$Notes = "Fake update from tools\fake_update.ps1.",
    [switch]$Stop,
    [switch]$Serve,
    [string]$App = "",
    [int]$Port = 8765
)

$dir = Join-Path $env:TEMP "wrf-fake-update"
$pidFile = Join-Path $dir "server.pid"
$url = "http://127.0.0.1:$Port/version.json"
New-Item -ItemType Directory -Force -Path $dir | Out-Null

if ($Serve) {  # the hidden server process: serves the files of $dir on 127.0.0.1 only
    $listener = New-Object System.Net.HttpListener
    $listener.Prefixes.Add("http://127.0.0.1:$Port/")
    $listener.Start()
    while ($listener.IsListening) {
        $ctx = $listener.GetContext()
        $file = Join-Path $dir "version.json"
        if (Test-Path $file) {
            $bytes = [System.IO.File]::ReadAllBytes($file)
            $ctx.Response.ContentType = "application/json"
        } else {
            $ctx.Response.StatusCode = 404
            $bytes = [System.Text.Encoding]::UTF8.GetBytes("not found")
        }
        $ctx.Response.OutputStream.Write($bytes, 0, $bytes.Length)
        $ctx.Response.Close()
    }
    exit
}

function Stop-Server {
    if (Test-Path $pidFile) {
        $old = [int](Get-Content $pidFile)
        Stop-Process -Id $old -Force -ErrorAction SilentlyContinue
        Remove-Item $pidFile -Force -ErrorAction SilentlyContinue
        return $true
    }
    return $false
}

if ($Stop) {
    if (Stop-Server) { Write-Host "server stopped" } else { Write-Host "no server was running" }
    exit 0
}
if (-not $Version) { Write-Host "usage: .\tools\fake_update.ps1 -Version 0.29.0 [-Notes ""text""] | -Stop"; exit 1 }

# version.json in the real format
$json = [ordered]@{ version = $Version; date = (Get-Date -Format "yyyy-MM-dd"); whats_new = $Notes; url = "http://127.0.0.1/download"; changelog_url = "http://127.0.0.1/changelog" } | ConvertTo-Json
[System.IO.File]::WriteAllText((Join-Path $dir "version.json"), $json, (New-Object System.Text.UTF8Encoding($false)))

# the server: started once, left running (it reads version.json at every request)
$running = $false
if (Test-Path $pidFile) { $running = [bool](Get-Process -Id ([int](Get-Content $pidFile)) -ErrorAction SilentlyContinue) }
if (-not $running) {
    $p = Start-Process powershell -ArgumentList "-NoProfile", "-WindowStyle", "Hidden", "-ExecutionPolicy", "Bypass", "-File", "`"$PSCommandPath`"", "-Serve", "-Port", $Port -WindowStyle Hidden -PassThru
    Set-Content -Path $pidFile -Value $p.Id
    Start-Sleep -Seconds 1
}

# the installed app, pointed at the server (a running copy is closed first: one instance only)
if (-not $App) {
    $candidates = @((Join-Path $env:LOCALAPPDATA "Programs\Weapon Reference Finder\WeaponReferenceFinder.exe"), (Join-Path $env:LOCALAPPDATA "Programs\WeaponReferenceFinder\WeaponReferenceFinder.exe"),
                    (Join-Path $env:ProgramFiles "Weapon Reference Finder\WeaponReferenceFinder.exe"))
    $App = $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
}
if (-not $App -or -not (Test-Path $App)) { Write-Host "installed app not found: pass -App ""C:\path\WeaponReferenceFinder.exe"""; exit 1 }
Get-Process -Name "WeaponReferenceFinder" -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep -Milliseconds 800
$env:WRF_VERSION_URL = $url
Start-Process -FilePath $App
Write-Host "pushed version $Version at $url; started $App"
