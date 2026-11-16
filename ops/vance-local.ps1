#Requires -Version 7.2
<#
.SYNOPSIS
Run the local pilot with a Google token-encryption key protected by Windows DPAPI.
.DESCRIPTION
Uses an existing secret environment variable when supplied. Otherwise, loads a
CurrentUser-protected key outside the checkout and runtime state. Initialization
is explicit and never replaces an existing key or a missing key for an existing
Google database. No provider access, billing, public listener or service is set up.
#>
[CmdletBinding()]
param(
    [string]$Config = (Join-Path $PSScriptRoot '..\pilot.local.json'),
    [switch]$InitializeGoogleKey,
    [ValidatePattern('^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$')]
    [string]$KeyName = 'google-token-key',
    [string[]]$PilotArguments = @('doctor')
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$vanceFailure = 'configuration-invalid'
$vanceExitCode = 1
$vanceRawKey = $null
$vanceKey = $null
$vanceProcess = $null
$vanceStart = $null

function Test-VancePathWithin([string]$Candidate, [string]$Directory) {
    $vanceRoot = [IO.Path]::GetFullPath($Directory).TrimEnd('\', '/')
    return $Candidate.Equals($vanceRoot, [StringComparison]::OrdinalIgnoreCase) -or
        $Candidate.StartsWith($vanceRoot + [IO.Path]::DirectorySeparatorChar,
            [StringComparison]::OrdinalIgnoreCase)
}

try {
    if (-not $IsWindows) { throw 'Windows required' }
    $vanceRepo = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
    $vanceConfigPath = [IO.Path]::GetFullPath($Config, $vanceRepo)
    $vanceSettings = Get-Content -LiteralPath $vanceConfigPath -Raw | ConvertFrom-Json -AsHashtable
    if ($vanceSettings.version -ne 1) { throw 'Unsupported configuration' }
    $vancePython = Join-Path $vanceRepo '.venv\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $vancePython -PathType Leaf)) { throw 'Python environment missing' }
    if (-not $PilotArguments -or $PilotArguments[0] -cnotmatch '^[a-z][a-z0-9-]*$') {
        throw 'A pilot subcommand is required; use Config for the configuration path'
    }
    $vanceKeyEnv = $null
    if ($vanceSettings.ContainsKey('google')) {
        if ($vanceSettings['google'] -isnot [Collections.IDictionary]) { throw 'Google configuration invalid' }
        $vanceKeyEnv = $vanceSettings['google']['encryption_key_env']
    }
    if ($InitializeGoogleKey -and -not $vanceKeyEnv) { throw 'Google key environment name missing' }

    if ($vanceKeyEnv) {
        # Keep configuration from targeting Python or standard system variables.
        if ($vanceKeyEnv -cnotmatch '^VANCE_[A-Z0-9_]+$') { throw 'Vance secret environment name required' }
        $vanceKey = [Environment]::GetEnvironmentVariable($vanceKeyEnv, 'Process')
        if (-not $vanceKey) {
            $vanceLocalData = [Environment]::GetFolderPath([Environment+SpecialFolder]::LocalApplicationData)
            $vanceKeyDirectory = [IO.Path]::GetFullPath((Join-Path $vanceLocalData 'Vance\secrets'))
            $vanceKeyFile = Join-Path $vanceKeyDirectory ($KeyName + '.dpapi')
            $vanceStateSetting = $vanceSettings['state_directory']
            if (-not $vanceStateSetting) { $vanceStateSetting = '.vance' }
            $vanceState = [IO.Path]::GetFullPath($vanceStateSetting, (Split-Path $vanceConfigPath))
            if ((Test-VancePathWithin $vanceKeyDirectory $vanceRepo) -or
                (Test-VancePathWithin $vanceKeyDirectory $vanceState)) {
                throw 'Key directory must be outside checkout and runtime state'
            }
            $vanceScope = [Security.Cryptography.DataProtectionScope]::CurrentUser
            $vanceEntropy = [Text.Encoding]::UTF8.GetBytes('VANCE Google token encryption key v1')
            if (-not (Test-Path -LiteralPath $vanceKeyFile)) {
                $vanceFailure = 'google-key-missing-use-InitializeGoogleKey'
                if (-not $InitializeGoogleKey) { throw 'Initialization required' }
                $vanceFailure = 'existing-google-state-requires-original-key'
                $vanceGoogleDirectory = Join-Path $vanceState 'google'
                if ((Test-Path -LiteralPath $vanceGoogleDirectory) -and
                    @(Get-ChildItem -LiteralPath $vanceGoogleDirectory -Filter 'google.sqlite*' -Force).Count) {
                    throw 'Refusing to strand encrypted tokens or operation receipts'
                }
                $vanceFailure = 'google-key-create-failed'
                $vanceRawKey = [Security.Cryptography.RandomNumberGenerator]::GetBytes(32)
                $vanceProtected = [Security.Cryptography.ProtectedData]::Protect(
                    $vanceRawKey, $vanceEntropy, $vanceScope)
                [void][IO.Directory]::CreateDirectory($vanceKeyDirectory)
                # CreateNew refuses concurrent replacement; incomplete files fail closed on load.
                $vanceStream = [IO.File]::Open($vanceKeyFile, [IO.FileMode]::CreateNew,
                    [IO.FileAccess]::Write, [IO.FileShare]::None)
                try {
                    $vanceStream.Write($vanceProtected)
                    $vanceStream.Flush($true)
                } finally { $vanceStream.Dispose() }
                [Array]::Clear($vanceRawKey, 0, $vanceRawKey.Length)
            }
            $vanceFailure = 'google-key-unreadable-restore-original-key'
            $vanceKeyInfo = Get-Item -LiteralPath $vanceKeyFile
            if ($vanceKeyInfo.Length -lt 1 -or $vanceKeyInfo.Length -gt 16384) { throw 'Invalid key file' }
            $vanceRawKey = [Security.Cryptography.ProtectedData]::Unprotect(
                [IO.File]::ReadAllBytes($vanceKeyFile), $vanceEntropy, $vanceScope)
            if ($vanceRawKey.Length -ne 32) { throw 'Invalid key length' }
            $vanceKey = [Convert]::ToBase64String($vanceRawKey).Replace('+', '-').Replace('/', '_')
        } else {
            $vanceFailure = 'google-key-environment-invalid'
            if ($vanceKey -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Invalid key encoding' }
            $vanceRawKey = [Convert]::FromBase64String($vanceKey.Replace('-', '+').Replace('_', '/'))
            if ($vanceRawKey.Length -ne 32) { throw 'Invalid key length' }
        }
    }

    $vanceFailure = 'pilot-launch-failed'
    $vanceStart = [Diagnostics.ProcessStartInfo]::new($vancePython)
    $vanceStart.UseShellExecute = $false
    $vanceStart.CreateNoWindow = $true
    $vanceStart.WorkingDirectory = $vanceRepo
    foreach ($vanceArgument in (@('-m', 'imperium.pilot.cli', '--config', $vanceConfigPath) + $PilotArguments)) {
        $vanceStart.ArgumentList.Add($vanceArgument)
    }
    if ($vanceKeyEnv) { $vanceStart.Environment[$vanceKeyEnv] = $vanceKey }
    $vanceProcess = [Diagnostics.Process]::Start($vanceStart)
    $vanceProcess.WaitForExit()
    $vanceExitCode = $vanceProcess.ExitCode
} catch {
    # Never include raw configuration, secret values or exception text in diagnostics.
    [Console]::Error.WriteLine('vance-local: ' + $vanceFailure)
} finally {
    if ($vanceProcess) {
        if (-not $vanceProcess.HasExited) { $vanceProcess.Kill($true) }
        $vanceProcess.Dispose()
    }
    if ($vanceStart -and $vanceKeyEnv) { [void]$vanceStart.Environment.Remove($vanceKeyEnv) }
    if ($vanceRawKey) { [Array]::Clear($vanceRawKey, 0, $vanceRawKey.Length) }
    $vanceKey = $null
}
exit $vanceExitCode
