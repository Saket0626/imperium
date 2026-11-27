#Requires -Version 7.2
# Read-only helpers for the existing CurrentUser provider-secret DPAPI format.
# Dot-source only. No secret initialization, network access or process environment
# modification occurs here. Caller supplies a closed provider name/profile.
function Assert-VanceNotReparse([IO.FileSystemInfo]$Info) {
    $vanceAncestor = $Info
    while ($vanceAncestor) {
        if ($vanceAncestor.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Protected path has a reparse point' }
        $vanceAncestor = if ($vanceAncestor -is [IO.FileInfo]) { $vanceAncestor.Directory } else { $vanceAncestor.Parent }
    }
}
function Get-VanceProviderSecret([string]$Name, [string]$Root) {
    if ($Name -cnotmatch '^VANCE_[A-Z0-9_]{1,96}$') { throw 'Invalid protected value reference' }
    $vanceExisting = [Environment]::GetEnvironmentVariable($Name,'Process')
    if ($vanceExisting) {
        if ($vanceExisting.Length -gt 8192 -or $vanceExisting -match '[\x00-\x1f\x7f]') { throw 'Invalid protected value' }
        return $vanceExisting
    }
    $vanceFile = Get-Item -LiteralPath (Join-Path $Root ($Name.ToLowerInvariant() + '.dpapi')) -Force
    if ($vanceFile -isnot [IO.FileInfo] -or $vanceFile.Length -lt 1 -or $vanceFile.Length -gt 16384) { throw 'Invalid protected value file' }
    Assert-VanceNotReparse $vanceFile
    $vanceRaw = $null
    try {
        $vanceRaw = [Security.Cryptography.ProtectedData]::Unprotect(
            [IO.File]::ReadAllBytes($vanceFile.FullName),
            [Text.Encoding]::UTF8.GetBytes('VANCE provider secret v1'),
            [Security.Cryptography.DataProtectionScope]::CurrentUser)
        if ($vanceRaw.Length -lt 1 -or $vanceRaw.Length -gt 8192) { throw 'Invalid protected value' }
        $vanceResult = [Text.UTF8Encoding]::new($false,$true).GetString($vanceRaw)
        if ($vanceResult -match '[\x00-\x1f\x7f]') { throw 'Invalid protected value' }
        return $vanceResult
    } finally {
        if ($vanceRaw) { [Array]::Clear($vanceRaw,0,$vanceRaw.Length) }
    }
}
