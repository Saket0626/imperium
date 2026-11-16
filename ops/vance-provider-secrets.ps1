#Requires -Version 7.2
<#
.SYNOPSIS
Save one provider credential with Windows CurrentUser DPAPI outside the checkout.
.DESCRIPTION
Enter secrets at the secure prompt, never as plaintext command arguments. No
provider request or persistent environment change occurs. Use -Rotate explicitly
to atomically replace a named existing secret after obtaining a replacement.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)]
    [ValidatePattern('^VANCE_[A-Z0-9_]{1,96}$')]
    [string]$Name,
    [Security.SecureString]$Secret,
    [ValidatePattern('^[A-Za-z0-9][A-Za-z0-9_-]{0,95}$')]
    [string]$KeyName,
    [switch]$Rotate
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$vanceCode = 1
$vanceRaw = $null
$vancePointer = [IntPtr]::Zero
$vanceTemporary = $null
try {
    if (-not $IsWindows) { throw 'Windows required' }
    if ($Name -in @('VANCE_LOCAL_MODEL_KEY', 'VANCE_GOOGLE_ENCRYPTION_KEY')) { throw 'Reserved secret' }
    if (-not $KeyName) { $KeyName = $Name.ToLowerInvariant() }
    $vanceRoot = [IO.Path]::GetFullPath((Join-Path (
        [Environment]::GetFolderPath([Environment+SpecialFolder]::LocalApplicationData)) 'Vance\secrets'))
    [void][IO.Directory]::CreateDirectory($vanceRoot)
    $vanceAncestor = Get-Item -LiteralPath $vanceRoot -Force
    while ($vanceAncestor) {
        if ($vanceAncestor.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Reparse path forbidden' }
        $vanceAncestor = $vanceAncestor.Parent
    }
    $vancePath = Join-Path $vanceRoot ($KeyName + '.dpapi')
    if ([IO.File]::Exists($vancePath) -and -not $Rotate) { throw 'Existing secret requires explicit rotation' }
    if (-not $Secret) { $Secret = Read-Host -Prompt ('Secret for ' + $Name) -AsSecureString }
    $vancePointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($Secret)
    $vanceValue = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($vancePointer)
    $vanceRaw = [Text.Encoding]::UTF8.GetBytes($vanceValue)
    if ($vanceRaw.Length -lt 1 -or $vanceRaw.Length -gt 8192 -or $vanceValue -match '[\x00-\x1f\x7f]') {
        throw 'Secret size or characters invalid'
    }
    $vanceProtected = [Security.Cryptography.ProtectedData]::Protect($vanceRaw,
        [Text.Encoding]::UTF8.GetBytes('VANCE provider secret v1'),
        [Security.Cryptography.DataProtectionScope]::CurrentUser)
    $vanceTemporary = Join-Path $vanceRoot ($KeyName + '.' + [Guid]::NewGuid().ToString('N') + '.tmp')
    $vanceStream = [IO.File]::Open($vanceTemporary, [IO.FileMode]::CreateNew,
        [IO.FileAccess]::Write, [IO.FileShare]::None)
    try { $vanceStream.Write($vanceProtected); $vanceStream.Flush($true) } finally { $vanceStream.Dispose() }
    # Move without overwrite refuses a concurrent create. Rotate is explicit.
    [IO.File]::Move($vanceTemporary, $vancePath, [bool]$Rotate)
    $vanceTemporary = $null
    Write-Output $vancePath
    $vanceCode = 0
} catch {
    [Console]::Error.WriteLine('vance-provider-secrets: save-failed; check name, path, input and rotation option')
} finally {
    if ($vanceRaw) { [Array]::Clear($vanceRaw, 0, $vanceRaw.Length) }
    if ($vancePointer -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($vancePointer) }
    $vanceValue = $null
    if ($vanceTemporary -and [IO.File]::Exists($vanceTemporary)) { [IO.File]::Delete($vanceTemporary) }
}
exit $vanceCode
