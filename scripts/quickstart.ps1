param(
    [string]$Vault = ".tmp\agentvault-quickstart",
    [string]$CodexSessions = "",
    [switch]$SkipInstall
)

$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

function Find-Python {
    $candidates = @(
        @("python"),
        @("py", "-3"),
        @("python3")
    )

    foreach ($candidate in $candidates) {
        $exe = $candidate[0]
        $args = @()
        if ($candidate.Count -gt 1) {
            $args = $candidate[1..($candidate.Count - 1)]
        }
        try {
            & $exe @args -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)" *> $null
            if ($LASTEXITCODE -eq 0) {
                return @{ Exe = $exe; Args = $args }
            }
        } catch {
        }
    }

    throw "Python 3.11+ was not found. Install Python from https://www.python.org/downloads/ and reopen PowerShell."
}

Write-Host "AgentVault quickstart"
Write-Host "Project: $ProjectRoot"
Write-Host "Vault:   $Vault"

$python = Find-Python
$pythonArgs = @($python.Args)

if (-not $SkipInstall) {
    if (-not (Test-Path ".venv\Scripts\python.exe")) {
        Write-Host "Creating .venv ..."
        & $python.Exe @pythonArgs -m venv .venv
    }

    Write-Host "Installing AgentVault in editable mode ..."
    & ".\.venv\Scripts\python.exe" -m pip install --upgrade pip
    & ".\.venv\Scripts\python.exe" -m pip install -e .
}

$agentvault = ".\.venv\Scripts\agentvault.exe"
if (-not (Test-Path $agentvault)) {
    throw "AgentVault command was not found. Re-run without -SkipInstall."
}

Write-Host "Running doctor ..."
& $agentvault --vault $Vault doctor

Write-Host "Importing sanitized fixture ..."
& $agentvault --vault $Vault import-codex tests\fixtures

Write-Host "Listing sessions ..."
& $agentvault --vault $Vault sessions

Write-Host "Searching fixture memory ..."
& $agentvault --vault $Vault search sensor

Write-Host "Building context pack ..."
& $agentvault --vault $Vault context --query sensor --output ".tmp\agentvault-context.md"

if ($CodexSessions) {
    Write-Host "Importing provided Codex sessions ..."
    & $agentvault --vault $Vault import-codex $CodexSessions
}

Write-Host ""
Write-Host "Quickstart completed."
Write-Host "Try: .\.venv\Scripts\agentvault.exe --vault $Vault search sensor"
Write-Host "Context pack: .tmp\agentvault-context.md"
