#Requires -Version 7.2
<#
.SYNOPSIS
Explicit private Telegram fallback pair, run or revoke for an existing owner.
.DESCRIPTION
Pair and revoke never acquire a model. Run only leases an already-started
matching warm local Qwen host. No public ingress, SMS/RCS or automatic retry.
The owner must register a free dedicated bot and consent before actual pairing.
No provider token enters a command line, output, model host or shared config.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)] [ValidateSet('pair','run','revoke')] [string]$Command,
    [Parameter(Mandatory)] [ValidatePattern('^[A-Za-z0-9_-]{1,64}$')] [string]$Account,
    [string]$Config = (Join-Path $PSScriptRoot '..\pilot.local.json'),
    [ValidateRange(1,4503599627370495)] [long]$BotId,
    [ValidateRange(1,30)] [int]$Days = 7,
    [switch]$Replace,
    [switch]$SaveBotToken,
    [switch]$InitializeEncryptionKey,
    [ValidateRange(1,30)] [int]$Minutes = 15,
    [ValidateRange(1,16)] [int]$Threads = 6,
    [ValidateSet(2048,4096,8192)] [int]$ContextSize = 4096,
    [ValidateSet('cpu','vulkan')] [string]$Device = 'cpu',
    [ValidatePattern('^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$')] [string]$GoogleKeyName = 'google-token-key',
    [string]$SecretDirectory
)
Set-StrictMode -Version Latest
$ErrorActionPreference='Stop'
$vanceChild=$null
$vanceProcess=$null
$vanceValues=@{}
$vanceKeyBytes=$null
$vanceSecure=$null
$vanceFailure='invalid-telegram-launch-configuration'
$vanceExitCode=1

function New-TelegramChild([string]$Python,[string]$Repo) {
    $value=[Diagnostics.ProcessStartInfo]::new($Python)
    $value.UseShellExecute=$false
    $value.CreateNoWindow=$false
    $value.WorkingDirectory=$Repo
    $value.Environment.Clear()
    foreach($name in @('SystemRoot','WINDIR','SYSTEMDRIVE','PATH','TEMP','TMP','USERPROFILE','LOCALAPPDATA','APPDATA','COMSPEC','HOMEDRIVE','HOMEPATH','PROGRAMFILES','PROGRAMFILES(X86)','PROGRAMDATA','PATHEXT')) {
        $entry=[Environment]::GetEnvironmentVariable($name,'Process')
        if($entry){$value.Environment[$name]=$entry}
    }
    $value.Environment['PYTHONPATH']=Join-Path $Repo 'prototype'
    $value.Environment['PYTHONNOUSERSITE']='1'
    return $value
}

try {
    if(-not $IsWindows){throw 'Windows required'}
    $Command=$Command.ToLowerInvariant()
    $vanceBound=$PSBoundParameters
    $vanceModelSelected=@(@('Minutes','Threads','ContextSize','Device','GoogleKeyName') | Where-Object {$vanceBound.ContainsKey($_)}).Count -gt 0
    if($Command -eq 'pair') {
        if(-not $BotId){throw 'Exact dedicated bot ID required'}
        if($vanceModelSelected){throw 'Model options only valid for run'}
    } else {
        if($BotId -or $Replace -or $SaveBotToken -or $InitializeEncryptionKey -or $PSBoundParameters.ContainsKey('Days')){throw 'Pair options only valid for pair'}
        if($Command -eq 'revoke' -and $vanceModelSelected){throw 'Model options only valid for run'}
    }
    . (Join-Path $PSScriptRoot 'vance-provider-secret-reader.ps1')
    $vanceRepo=[IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
    $vancePath=[IO.Path]::GetFullPath($Config,$vanceRepo)
    $vanceConfig=Get-Content -LiteralPath $vancePath -Raw | ConvertFrom-Json -AsHashtable
    if($vanceConfig.version -ne 1){throw 'Existing owner config required'}
    $vanceStateValue=if($vanceConfig['state_directory']){[string]$vanceConfig['state_directory']}else{'.vance'}
    $vanceState=[IO.Path]::GetFullPath($vanceStateValue,[IO.Path]::GetDirectoryName($vancePath))
    $vanceDatabase=Join-Path $vanceState 'pilot.sqlite3'
    if(-not(Test-Path -LiteralPath $vanceDatabase -PathType Leaf)){throw 'Existing owner DB required'}
    Assert-VanceNotReparse (Get-Item -LiteralPath $vanceDatabase -Force)
    $vanceDefaultRoot=[IO.Path]::GetFullPath((Join-Path ([Environment]::GetFolderPath([Environment+SpecialFolder]::LocalApplicationData)) 'Vance\secrets'))
    $vanceRoot=if($SecretDirectory){[IO.Path]::GetFullPath($SecretDirectory)}else{$vanceDefaultRoot}
    foreach($base in @($vanceRepo,$vanceState)) {
        $prefix=$base.TrimEnd('\','/')+[IO.Path]::DirectorySeparatorChar
        if($vanceRoot.Equals($base,[StringComparison]::OrdinalIgnoreCase) -or $vanceRoot.StartsWith($prefix,[StringComparison]::OrdinalIgnoreCase)){throw 'Protected secrets outside checkout/state'}
    }
    if(Test-Path -LiteralPath $vanceRoot){Assert-VanceNotReparse (Get-Item -LiteralPath $vanceRoot -Force)}
    $vancePython=Join-Path $vanceRepo '.vance\activity-env\Scripts\python.exe'
    if(-not(Test-Path -LiteralPath $vancePython -PathType Leaf)){$vancePython=Join-Path $vanceRepo '.venv\Scripts\python.exe'}
    if(-not(Test-Path -LiteralPath $vancePython -PathType Leaf)){throw 'Existing VANCE Python required'}
    $vanceGrantRef='VANCE_TELEGRAM_ENCRYPTION_KEY'
    $vanceTokenRef='VANCE_TELEGRAM_BOT_TOKEN'
    if($InitializeEncryptionKey -or $SaveBotToken) {
        $vanceFailure='telegram-new-protected-value-refused'
        if(-not $vanceRoot.Equals($vanceDefaultRoot,[StringComparison]::OrdinalIgnoreCase)){throw 'Existing helper uses default root'}
        $vanceSave=Join-Path $PSScriptRoot 'vance-provider-secrets.ps1'
        if(-not(Test-Path -LiteralPath $vanceSave -PathType Leaf)){throw 'Protected save helper unavailable'}
        # Explicit first-key path requires a read-only account/empty grant check.
        # Never regenerate a lost key next to an existing Telegram grant.
        if($InitializeEncryptionKey) {
            if([Environment]::GetEnvironmentVariable($vanceGrantRef,'Process') -or (Test-Path -LiteralPath (Join-Path $vanceRoot ($vanceGrantRef.ToLowerInvariant()+'.dpapi')))){throw 'Existing key; cannot initialize'}
            $preflight=New-TelegramChild $vancePython $vanceRepo
            foreach($arg in @('ops/run_telegram_owner.py','--config',$vancePath,'--account',$Account,'--check-new-key')){$preflight.ArgumentList.Add($arg)}
            $vanceProcess=[Diagnostics.Process]::Start($preflight)
            $vanceProcess.WaitForExit()
            $preflightCode=$vanceProcess.ExitCode
            $vanceProcess.Dispose();$vanceProcess=$null
            if($preflightCode -ne 0){throw 'Existing route or ineligible owner'}
            $vanceKeyBytes=[byte[]]::new(32)
            [Security.Cryptography.RandomNumberGenerator]::Fill($vanceKeyBytes)
            $vanceSecure=ConvertTo-SecureString ([Convert]::ToBase64String($vanceKeyBytes).Replace('+','-').Replace('/','_')) -AsPlainText -Force
            & $vanceSave -Name $vanceGrantRef -Secret $vanceSecure | Out-Null
            if($LASTEXITCODE -ne 0){throw 'Protected key save failed'}
            $vanceSecure.Dispose();$vanceSecure=$null
            [Array]::Clear($vanceKeyBytes,0,$vanceKeyBytes.Length);$vanceKeyBytes=$null
        }
        if($SaveBotToken) {
            if([Environment]::GetEnvironmentVariable($vanceTokenRef,'Process') -or (Test-Path -LiteralPath (Join-Path $vanceRoot ($vanceTokenRef.ToLowerInvariant()+'.dpapi')))){throw 'Existing token; no implicit rotation'}
            $vanceSecure=Read-Host -Prompt 'BotFather token for the exact dedicated bot' -AsSecureString
            $vancePointer=[IntPtr]::Zero
            try {
                $vancePointer=[Runtime.InteropServices.Marshal]::SecureStringToBSTR($vanceSecure)
                $vancePlain=[Runtime.InteropServices.Marshal]::PtrToStringBSTR($vancePointer)
                if($vancePlain -cnotmatch '^[1-9][0-9]{0,15}:[A-Za-z0-9_-]{20,128}$' -or [long]($vancePlain.Split(':',2)[0]) -ne $BotId){throw 'Invalid dedicated bot token'}
            } finally {
                $vancePlain=$null
                if($vancePointer -ne [IntPtr]::Zero){[Runtime.InteropServices.Marshal]::ZeroFreeBSTR($vancePointer)}
            }
            & $vanceSave -Name $vanceTokenRef -Secret $vanceSecure | Out-Null
            if($LASTEXITCODE -ne 0){throw 'Protected token save failed'}
            $vanceSecure.Dispose();$vanceSecure=$null
        }
    }
    $vanceFailure='telegram-existing-protected-values-unavailable'
    $vanceValues[$vanceGrantRef]=Get-VanceProviderSecret $vanceGrantRef $vanceRoot
    if($vanceValues[$vanceGrantRef] -cnotmatch '^[A-Za-z0-9_-]{43}=$'){throw 'Independent Fernet key required'}
    if($Command -ne 'revoke') {
        $vanceValues[$vanceTokenRef]=Get-VanceProviderSecret $vanceTokenRef $vanceRoot
        if($vanceValues[$vanceTokenRef] -cnotmatch '^[1-9][0-9]{0,15}:[A-Za-z0-9_-]{20,128}$'){throw 'Dedicated bot credential required'}
        if($Command -eq 'pair' -and [long]($vanceValues[$vanceTokenRef].Split(':',2)[0]) -ne $BotId){throw 'Bot identity mismatch'}
    }
    if($Command -eq 'run') {
        # Match the normal owner Studio's closed provider key references. Never
        # load setup OAuth client secrets, carrier credentials or other keys.
        $vanceFailure='telegram-reviewed-provider-keys-unavailable'
        foreach($provider in @('google','canvas','google_workspace','github','notion','microsoft_todo')) {
            $profile=$vanceConfig[$provider]
            if($profile -isnot [Collections.IDictionary] -or ($provider -eq 'google' -and -not $profile.Count) -or ($provider -ne 'google' -and $profile['enabled'] -ne $true)){continue}
            $ref=$profile['encryption_key_env']
            $prefix=switch($provider){'google_workspace'{'WORKSPACE'} default{$provider.ToUpperInvariant()}}
            $pattern=if($provider -eq 'google_workspace'){'^VANCE_WORKSPACE_(?:[A-Z0-9_]*ENCRYPTION_KEY|KEY)$'}else{'^VANCE_'+$prefix+'_[A-Z0-9_]*ENCRYPTION_KEY$'}
            if($ref -cnotmatch $pattern -or $vanceValues.ContainsKey($ref)){throw 'Invalid or duplicate provider key reference'}
            if($provider -in @('notion','microsoft_todo')){$value=Get-VanceProviderSecret $ref $vanceRoot}
            elseif($provider -eq 'google') {
                $value=[Environment]::GetEnvironmentVariable($ref,'Process')
                if(-not $value) {
                    # Legacy Google uses its separate original raw-key DPAPI format.
                    $file=Get-Item -LiteralPath (Join-Path $vanceRoot ($GoogleKeyName+'.dpapi')) -Force
                    if($file -isnot [IO.FileInfo] -or $file.Length -lt 1 -or $file.Length -gt 16384){throw 'Invalid legacy key'}
                    Assert-VanceNotReparse $file
                    $vanceKeyBytes=[Security.Cryptography.ProtectedData]::Unprotect([IO.File]::ReadAllBytes($file.FullName),[Text.Encoding]::UTF8.GetBytes('VANCE Google token encryption key v1'),[Security.Cryptography.DataProtectionScope]::CurrentUser)
                    if($vanceKeyBytes.Length -ne 32){throw 'Invalid legacy key'}
                    $value=[Convert]::ToBase64String($vanceKeyBytes).Replace('+','-').Replace('/','_')
                    [Array]::Clear($vanceKeyBytes,0,$vanceKeyBytes.Length);$vanceKeyBytes=$null
                }
            } else {$value=[Environment]::GetEnvironmentVariable($ref,'Process')}
            if($value -cnotmatch '^[A-Za-z0-9_-]{43}=$' -or $vanceValues.Values -ccontains $value){throw 'Independent provider key required'}
            $vanceValues[$ref]=$value
        }
        if($vanceValues.Count -le 2){throw 'Existing reviewed provider profile required'}
    }
    $vanceFailure='telegram-child-launch-failed'
    $vanceChild=New-TelegramChild $vancePython $vanceRepo
    foreach($ref in $vanceValues.Keys){$vanceChild.Environment[$ref]=$vanceValues[$ref]}
    if($Command -eq 'run') {
        $argsList=@('ops/run_telegram_owner.py','--config',$vancePath,'--account',$Account,'--minutes',[string]$Minutes,'--threads',[string]$Threads,'--context-size',[string]$ContextSize,'--device',$Device)
    } else {
        $argsList=@('-m','imperium.pilot.telegram_setup','--config',$vancePath,'--account',$Account,$Command)
        if($Command -eq 'pair'){$argsList+=@('--bot-id',[string]$BotId,'--days',[string]$Days);if($Replace){$argsList+='--replace'}}
    }
    foreach($arg in $argsList){$vanceChild.ArgumentList.Add($arg)}
    $vanceProcess=[Diagnostics.Process]::Start($vanceChild)
    $vanceProcess.WaitForExit()
    $vanceExitCode=$vanceProcess.ExitCode
} catch {
    [Console]::Error.WriteLine('vance-telegram: '+$vanceFailure)
} finally {
    if($vanceProcess){if(-not $vanceProcess.HasExited){$vanceProcess.Kill($true)};$vanceProcess.Dispose()}
    if($vanceChild){foreach($ref in $vanceValues.Keys){[void]$vanceChild.Environment.Remove($ref)}}
    $vanceValues.Clear();$value=$null
    if($vanceKeyBytes){[Array]::Clear($vanceKeyBytes,0,$vanceKeyBytes.Length)}
    if($vanceSecure){$vanceSecure.Dispose()}
}
exit $vanceExitCode
