#Requires -Version 7.2
# Future authenticated Discord owner admission host only.
# Dot-source performs no access. This helper only configures an unstarted
# ProcessStartInfo; it does not start a setup command/relay or install a bot.
function Set-VanceDiscordReadSetupEnvironment {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory)] [Diagnostics.ProcessStartInfo]$Child,
        [Parameter(Mandatory)] [Collections.IDictionary]$Config,
        [Parameter(Mandatory)] [string]$SecretDirectory,
        [Parameter(Mandatory)] [string]$Repository,
        [Parameter(Mandatory)] [string]$StateDirectory
    )
    $ErrorActionPreference = 'Stop'
    $vanceDiscordKey = $null
    $vanceDiscordToken = $null
    $vanceDiscordKeyRef = $null
    $vanceDiscordTokenRef = $null
    try {
        if (-not $IsWindows -or $Child.UseShellExecute -or $Config['version'] -ne 1 -or
            $Config['discord'] -isnot [Collections.IDictionary]) { throw 'Invalid setup boundary' }
        $vanceDiscordProfile = $Config['discord']
        if ($vanceDiscordProfile['enabled'] -isnot [bool] -or -not $vanceDiscordProfile['enabled']) { throw 'Profile unavailable' }
        $vanceDiscordOps = @($vanceDiscordProfile['operations'])
        if ($vanceDiscordOps.Count -lt 1 -or $vanceDiscordOps.Count -gt 2 -or
            @($vanceDiscordOps | Where-Object { $_ -cnotin @('discord.channel.get','discord.messages.list') }).Count -or
            @($vanceDiscordOps | Select-Object -Unique).Count -ne $vanceDiscordOps.Count) { throw 'Read-only profile required' }
        foreach ($vanceDiscordRaw in @('token','access_token','bot_token','secret','encryption_key')) {
            if ($vanceDiscordProfile.Contains($vanceDiscordRaw)) { throw 'Protected references required' }
        }
        $vanceDiscordKeyRef = $vanceDiscordProfile['encryption_key_env']
        $vanceDiscordTokenRef = $vanceDiscordProfile['bot_token_env']
        if ($vanceDiscordKeyRef -cnotmatch '^VANCE_DISCORD_[A-Z0-9_]*ENCRYPTION_KEY$' -or
            $vanceDiscordTokenRef -cnotmatch '^VANCE_DISCORD_[A-Z0-9_]*BOT_TOKEN$') { throw 'Separate dedicated references required' }
        foreach ($vanceDiscordPeerName in $Config.Keys) {
            if ($vanceDiscordPeerName -eq 'discord' -or $Config[$vanceDiscordPeerName] -isnot [Collections.IDictionary]) { continue }
            $vanceDiscordPeer = $Config[$vanceDiscordPeerName]
            foreach ($vanceDiscordPeerField in $vanceDiscordPeer.Keys) {
                if ($vanceDiscordPeerField -like '*_env' -and $vanceDiscordPeer[$vanceDiscordPeerField] -cin @($vanceDiscordKeyRef,$vanceDiscordTokenRef)) { throw 'Peer reference collision' }
            }
        }
        $vanceDiscordRoot = [IO.Path]::GetFullPath($SecretDirectory)
        $vanceDiscordRepo = [IO.Path]::GetFullPath($Repository)
        $vanceDiscordState = [IO.Path]::GetFullPath($StateDirectory)
        foreach ($vanceDiscordBase in @($vanceDiscordRepo,$vanceDiscordState)) {
            $vanceDiscordPrefix = $vanceDiscordBase.TrimEnd('\','/') + [IO.Path]::DirectorySeparatorChar
            if ($vanceDiscordRoot.Equals($vanceDiscordBase,[StringComparison]::OrdinalIgnoreCase) -or
                $vanceDiscordRoot.StartsWith($vanceDiscordPrefix,[StringComparison]::OrdinalIgnoreCase)) { throw 'Secret directory outside checkout/state required' }
        }
        . (Join-Path $PSScriptRoot 'vance-provider-secret-reader.ps1')
        if (Test-Path -LiteralPath $vanceDiscordRoot) {
            $vanceDiscordRootItem = Get-Item -LiteralPath $vanceDiscordRoot -Force
            if ($vanceDiscordRootItem -isnot [IO.DirectoryInfo]) { throw 'Protected secret directory required' }
            Assert-VanceNotReparse $vanceDiscordRootItem
        }
        $vanceDiscordKey = Get-VanceProviderSecret $vanceDiscordKeyRef $vanceDiscordRoot
        $vanceDiscordToken = Get-VanceProviderSecret $vanceDiscordTokenRef $vanceDiscordRoot
        if ($vanceDiscordKey -cnotmatch '^[A-Za-z0-9_-]{43}=$' -or $vanceDiscordToken -cnotmatch '^[A-Za-z0-9_.-]{24,512}$') { throw 'Invalid protected values' }
        $Child.Environment.Clear()
        foreach ($vanceDiscordName in @('SystemRoot','WINDIR','PATH','TEMP','TMP','USERPROFILE','LOCALAPPDATA','APPDATA','COMSPEC','HOMEDRIVE','HOMEPATH','PROGRAMFILES','PROGRAMDATA','PATHEXT')) {
            $vanceDiscordValue = [Environment]::GetEnvironmentVariable($vanceDiscordName,'Process')
            if ($vanceDiscordValue) { $Child.Environment[$vanceDiscordName] = $vanceDiscordValue }
        }
        $Child.Environment['PYTHONPATH'] = Join-Path $vanceDiscordRepo 'prototype'
        $Child.Environment['PYTHONNOUSERSITE'] = '1'
        $Child.Environment[$vanceDiscordKeyRef] = $vanceDiscordKey
        $Child.Environment[$vanceDiscordTokenRef] = $vanceDiscordToken
    } catch {
        # Do not leave inherited peer credentials or partially loaded values
        # on a failed child descriptor, and never print provider values.
        $Child.Environment.Clear()
        throw 'discord-read-setup-protected-environment-unavailable'
    } finally {
        $vanceDiscordKey = $null
        $vanceDiscordToken = $null
    }
}
