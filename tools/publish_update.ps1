<#
Publish an update notice to the secret GitHub Gist the app reads (version.json + CHANGELOG.md). Nothing else goes there: the installer is only on Gumroad.

    .\tools\publish_update.ps1 -Version 0.29.0 -Notes "One line about what's new"
    .\tools\publish_update.ps1 -Version 0.29.0 -Notes "..." -DryRun     # writes the files in tools\update_gist\ and shows them, uploads nothing

Needs the GitHub CLI signed in (gh auth login). The first run creates the secret Gist and saves its id in tools\update_gist\gist.json; later runs update the same Gist.
The data versions (gun table, site list, blocklist) are read from src\wrf\data\data_versions.json. The Notes line is also added at the top of tools\update_gist\CHANGELOG.md.
The app reads: https://gist.githubusercontent.com/<owner>/<id>/raw/version.json  (no revision hash in the address, so it always gets the newest file; GitHub caches it a few minutes).
#>
param(
    [Parameter(Mandatory = $true)][string]$Version,
    [string]$Notes = "",
    [string]$Url = "https://gumroad.com/library",
    [string]$Description = "ref-finder updates",
    # (2026-11-14, the user: buyers must never be sent to GitHub) empty = the app opens its own CHANGELOG_URL (the Gumroad product page)
    [string]$ChangelogUrl = "",
    [switch]$DryRun
)
$ErrorActionPreference = "Stop"
if ($Version -notmatch '^\d+\.\d+\.\d+$') { throw "Version must look like 0.29.0" }
$root = Split-Path $PSScriptRoot -Parent
$dir = Join-Path $PSScriptRoot "update_gist"
$gistFile = Join-Path $dir "gist.json"
$logFile = Join-Path $dir "CHANGELOG.md"
$verFile = Join-Path $dir "version.json"
$utf8 = New-Object System.Text.UTF8Encoding $false
$date = Get-Date -Format "yyyy-MM-dd"
$Notes = ($Notes -replace '\s+', ' ').Trim()
if ($Notes.Length -gt 200) { throw "Notes must be 200 characters or fewer (the app shows one line)" }

# CHANGELOG.md: a new entry at the top, unless this version already has one
$log = if (Test-Path $logFile) { [IO.File]::ReadAllText($logFile) } else { "# Changelog`n" }
if ($log -notmatch ("(?m)^## " + [regex]::Escape($Version) + " ")) {
    $line = if ($Notes) { $Notes } else { "Bug fixes and improvements." }
    $entry = "## $Version ($date)`n`n- $line`n`n"
    $log = $log -replace '^(# Changelog\s*\n)', ('$1' + "`n" + $entry.Replace('$', '$$'))
    $log = ($log -replace "`r", "") -replace "\n{3,}", "`n`n"
}
[IO.File]::WriteAllText($logFile, $log, $utf8)

if (-not $DryRun -and -not (Get-Command gh -ErrorAction SilentlyContinue)) { throw "The GitHub CLI (gh) is not installed. Install it with: winget install GitHub.cli" }

function Send-Gist([string]$method, [string]$path, $body) {
    $tmp = Join-Path $env:TEMP "wrf-gist-body.json"
    [IO.File]::WriteAllText($tmp, ($body | ConvertTo-Json -Depth 6), $utf8)
    $out = gh api -X $method $path --input $tmp
    if ($LASTEXITCODE -ne 0) { throw "gh api $method $path failed" }
    Remove-Item $tmp -Force -ErrorAction SilentlyContinue
    return ($out | Out-String | ConvertFrom-Json)
}

# first run: create the SECRET gist (public = false) and remember its id
if (-not (Test-Path $gistFile)) {
    if ($DryRun) { $gist = [pscustomobject]@{ id = "<gist-id>"; owner = "<owner>" } }
    else {
        $made = Send-Gist "POST" "gists" ([ordered]@{ description = $Description; public = $false; files = @{ "version.json" = @{ content = '{"version": "0.0.0"}' }; "CHANGELOG.md" = @{ content = "# Changelog`n" } } })
        $gist = [pscustomobject]@{ id = $made.id; owner = $made.owner.login }
        [IO.File]::WriteAllText($gistFile, ($gist | ConvertTo-Json), $utf8)
        Write-Host "Created the secret Gist $($gist.id)"
    }
} else { $gist = [IO.File]::ReadAllText($gistFile) | ConvertFrom-Json }

$data = [IO.File]::ReadAllText((Join-Path $root "src\wrf\data\data_versions.json")) | ConvertFrom-Json
$json = [ordered]@{
    version       = $Version
    date          = $date
    whats_new     = $Notes
    url           = $Url
    data          = [ordered]@{ gun_table = $data.gun_table; site_list = $data.site_list; blocklist = $data.blocklist }
}
if ($ChangelogUrl) { $json["changelog_url"] = $ChangelogUrl }
$json = $json | ConvertTo-Json -Depth 3
[IO.File]::WriteAllText($verFile, $json, $utf8)
$raw = "https://gist.githubusercontent.com/$($gist.owner)/$($gist.id)/raw/version.json"

if ($DryRun) { Write-Host $json; Write-Host "`n(dry run: nothing uploaded)"; exit 0 }
Send-Gist "PATCH" "gists/$($gist.id)" @{ files = @{ "version.json" = @{ content = $json }; "CHANGELOG.md" = @{ content = $log } } } | Out-Null
Write-Host "Published $Version."
Write-Host "The app's address (VERSION_URL): $raw"
Write-Host "Check in a few minutes (GitHub caches it): Invoke-RestMethod $raw"
