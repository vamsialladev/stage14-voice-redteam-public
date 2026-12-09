# Switches .env to live mode for ONE live run (L1, L2, L3 or reserve), or back to mock. It prints names only.
# Usage (from the repository folder):
#   powershell -ExecutionPolicy Bypass -File scripts\env_set_live.ps1 -Run L1             # hidden prompt for the key
#   powershell -ExecutionPolicy Bypass -File scripts\env_set_live.ps1 -Run L2 -KeepKey    # next run, same key
#   powershell -ExecutionPolicy Bypass -File scripts\env_set_live.ps1 -Run L3 -CapUsd 1   # a lower cap than committed
#   powershell -ExecutionPolicy Bypass -File scripts\env_set_live.ps1 -Off                # back to mock, key emptied
#
# What it sets (on):  GV_MODE=live, GV_LIVE_CAP_USD=<the run's committed cap from eval/live-runs.toml, or -CapUsd if
#                     lower>, ANTHROPIC_API_KEY (unless -KeepKey). Anthropic only: the hosted speech-to-text test is
#                     not run (no provider account), so OPENAI_API_KEY is never set here.
# What it sets (off): GV_MODE=mock, GV_LIVE_CAP_USD= (empty), ANTHROPIC_API_KEY= (empty), OPENAI_API_KEY= (empty).
#
# Safety:
# - The key is typed or pasted at a hidden prompt. There is no parameter for it, so it can't end up in a command
#   line, the shell history or a log. -KeyFromStdin reads it from standard input instead (tests, password managers).
# - A key with the wrong shape, an unknown run or a cap above the committed one is refused and nothing is changed.
# - Only these lines change. Every other line of .env is kept as it is, in order. A missing .env is created (it is
#   git-ignored and docker-ignored).
# - No backup copy is written: a copy of .env would be a second file of secrets.
# - Setting the cap spends nothing. scripts/live_run.py still checks everything again, and runs only after the owner
#   says "machine is free". Check without spending: python scripts/live_run.py --run L1 --dry-run
param(
    [ValidateSet("L1", "L2", "L3", "reserve")]
    [string]$Run = "",
    [double]$CapUsd = 0,
    [switch]$Off,
    [switch]$KeepKey,
    [switch]$KeyFromStdin,
    [string]$EnvFile = ".env"
)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)
$invariant = [Globalization.CultureInfo]::InvariantCulture
$keyShape = '^sk-ant-[A-Za-z0-9_\-]{20,}$'

function Stop-Refused([string]$why) {
    Write-Host "Refused: $why Nothing was changed."
    exit 2
}

if ($Off -and $Run) { Stop-Refused "give -Run or -Off, not both." }
if (-not $Off -and -not $Run) { Stop-Refused "give -Run L1, L2, L3 or reserve (or -Off)." }

$wanted = [ordered]@{}
if ($Off) {
    $wanted["GV_MODE"] = "mock"
    $wanted["GV_LIVE_CAP_USD"] = ""
    $wanted["ANTHROPIC_API_KEY"] = ""
    $wanted["OPENAI_API_KEY"] = ""
}
else {
    # The run's committed cap, read from the committed configuration (registration 002, section 7).
    $committed = $null
    $section = ""
    foreach ($line in @(Get-Content "eval/live-runs.toml" -Encoding UTF8)) {
        if ($line -match '^\s*\[([^\]]+)\]\s*$') { $section = $Matches[1] }
        elseif ($section -eq "runs.$Run" -and $line -match '^\s*cap_usd\s*=\s*([0-9]+(\.[0-9]+)?)\s*$') {
            $committed = [double]::Parse($Matches[1], $invariant)
        }
    }
    if ($null -eq $committed) { Stop-Refused "eval/live-runs.toml has no cap_usd for run $Run." }
    $cap = $committed
    if ($PSBoundParameters.ContainsKey("CapUsd")) {
        if (-not ($CapUsd -gt 0)) { Stop-Refused "-CapUsd must be above 0." }
        if ($CapUsd -gt $committed) {
            Stop-Refused ("-CapUsd is above run {0}'s committed cap of {1}." -f $Run, $committed.ToString("0.00", $invariant))
        }
        $cap = $CapUsd
    }

    if ($KeepKey) {
        $current = ""
        if (Test-Path $EnvFile) {
            foreach ($line in @(Get-Content $EnvFile -Encoding UTF8)) {
                if ($line -cmatch '^\s*(export\s+)?ANTHROPIC_API_KEY\s*=(.*)$') { $current = $Matches[2].Trim().Trim('"').Trim("'") }
            }
        }
        if ($current -cnotmatch $keyShape) { Stop-Refused "-KeepKey, but $EnvFile has no Anthropic key of the right shape." }
        $current = $null
    }
    else {
        if ($KeyFromStdin) {
            $key = [Console]::In.ReadLine()
        }
        else {
            $secure = Read-Host "Paste the Anthropic API key for Stage 14 (hidden; nothing is shown)" -AsSecureString
            $pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
            try { $key = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer) }
            finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer) }
        }
        if ($null -eq $key) { $key = "" }
        $key = $key.Trim()
        if ($key -cnotmatch $keyShape) {
            Stop-Refused "that is not the shape of an Anthropic API key (it starts with sk-ant-)."
        }
    }
    $wanted["GV_MODE"] = "live"
    $wanted["GV_LIVE_CAP_USD"] = $cap.ToString("0.00", $invariant)
    if (-not $KeepKey) { $wanted["ANTHROPIC_API_KEY"] = $key }
}

$created = $false
if (-not (Test-Path $EnvFile)) {
    New-Item -ItemType File -Path $EnvFile | Out-Null
    $created = $true
}
$existing = @(Get-Content $EnvFile -Encoding UTF8)
$seen = New-Object System.Collections.Generic.List[string]
$lines = New-Object System.Collections.Generic.List[string]
foreach ($line in $existing) {
    $hit = $null
    foreach ($name in $wanted.Keys) {
        if ($line -cmatch "^\s*(export\s+)?$name\s*=") { $hit = $name }
    }
    if ($hit) {
        if (-not $seen.Contains($hit)) { $lines.Add($hit + "=" + $wanted[$hit]); $seen.Add($hit) }  # a repeated name is written once
    }
    else { $lines.Add($line) }
}
foreach ($name in $wanted.Keys) {
    if (-not $seen.Contains($name)) { $lines.Add($name + "=" + $wanted[$name]); $seen.Add($name) }
}
# UTF-8 without a byte-order mark, so scripts/live_run.py and Docker Compose read the first name correctly.
$utf8 = New-Object System.Text.UTF8Encoding $false
[System.IO.File]::WriteAllLines((Resolve-Path $EnvFile).Path, $lines, $utf8)
$key = $null
$names = (@($wanted.Keys) | Sort-Object) -join ", "
if ($created) { Write-Host "Created $EnvFile (git-ignored)." }
if ($Off) {
    Write-Host ("Back to mock in {0}: {1}. The keys were emptied." -f $EnvFile, $names)
}
else {
    $which = "the committed cap"
    if ($cap -lt $committed) { $which = "a lower cap than the committed one" }
    Write-Host ("Set for live run {0} in {1}: {2}. The cap is {3}." -f $Run, $EnvFile, $names, $which)
    if ($KeepKey) { Write-Host "The key already in $EnvFile was kept." }
}
Write-Host "No value was printed. Nothing was sent. Check it with: python scripts/live_run.py --run <run> --dry-run"
exit 0
