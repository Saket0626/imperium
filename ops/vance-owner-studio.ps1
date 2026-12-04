#Requires -Version 7.2
<#
.SYNOPSIS
Start private shared VANCE Studio with exact local owner reviews or offline mode.
.DESCRIPTION
Unlocks the existing CurrentUser-protected Google encryption key when configured.
Configured Notion, Microsoft To Do, Slack, Google Sheets, Contacts, Tasks read and separate Tasks create, Outlook Mail, Outlook Contacts, Discord and Dropbox
use their existing independent CurrentUser DPAPI encryption keys (or the exact process key). Other provider key mechanisms
are unchanged. No OAuth credentials or unrelated secrets enter Studio. Offline
mode loads no provider keys. Does not initialize keys or grants, enable
an account, load carrier secrets, run a provider worker or approve external work.
Keep the private local link private; use the displayed stop file to close it.
WarmModel explicitly leases an already-running matching local model host.
It does not start, stop or change that model-only supervisor.
PreferWarmModel opts into the existing matching idle warm host when verified,
otherwise cold only when no warm host is held; no automatic warm startup.
QuantizeSpeech explicitly selects a local Pocket int8 listening trial.
Omit it to restore default speech; no provider or review policy changes.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)] [ValidatePattern('^[A-Za-z0-9_-]{1,64}$')] [string]$Account,
    [string]$Config = (Join-Path $PSScriptRoot '..\pilot.local.json'),
    [ValidateRange(1,30)] [int]$Minutes = 30,
    [ValidateRange(1,16)] [int]$Threads = 6,
    [ValidateSet(2048,4096,8192)] [int]$ContextSize = 4096,
    [ValidateSet('cpu','vulkan')] [string]$Device = 'cpu',
    [switch]$OpenBrowser,
    [switch]$ReconnectGoogle,
    [switch]$Offline,
    [switch]$RecognitionReview,
    [switch]$QuantizeSpeech,
    [switch]$WarmModel,
    [switch]$PreferWarmModel,
    [ValidatePattern('^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$')] [string]$KeyName = 'google-token-key',
    [string]$ReportFile,
    [string]$UrlFile,
    [string]$StopFile,
    [string]$ProviderSecretDirectory
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$vanceKeyBytes = $null
$vanceKey = $null
$vanceKeyEnv = $null
$vanceProviderKeys = @{}
$vanceStart = $null
$vanceProcess = $null
$vanceFailure = 'invalid-owner-studio-configuration'
$vanceExitCode = 1
try {
    if (-not $IsWindows) { throw 'Windows required' }
    $vanceRepo = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
    $vanceConfigPath = [IO.Path]::GetFullPath($Config, $vanceRepo)
    $vanceConfig = Get-Content -LiteralPath $vanceConfigPath -Raw | ConvertFrom-Json -AsHashtable
    if ($vanceConfig.version -ne 1) { throw 'Owner configuration required' }
    if ($Offline -and $ReconnectGoogle) { throw 'Offline and provider reconnect are mutually exclusive' }
    if ($WarmModel -and $PreferWarmModel) { $vanceFailure = 'owner-studio-model-mode-conflict'; throw 'WarmModel and PreferWarmModel are mutually exclusive' }
    $vanceGoogleConfigured = -not $Offline -and $vanceConfig['google'] -is [Collections.IDictionary] -and $vanceConfig['google'].Count -gt 0
    $vanceCanvasConfigured = -not $Offline -and $vanceConfig['canvas'] -is [Collections.IDictionary] -and $vanceConfig['canvas']['enabled'] -eq $true
    $vanceWorkspaceConfigured = -not $Offline -and $vanceConfig['google_workspace'] -is [Collections.IDictionary] -and $vanceConfig['google_workspace']['enabled'] -eq $true
    $vanceGitHubConfigured = -not $Offline -and $vanceConfig['github'] -is [Collections.IDictionary] -and $vanceConfig['github']['enabled'] -eq $true
    $vanceNotionConfigured = -not $Offline -and $vanceConfig['notion'] -is [Collections.IDictionary] -and $vanceConfig['notion']['enabled'] -eq $true
    $vanceTodoConfigured = -not $Offline -and $vanceConfig['microsoft_todo'] -is [Collections.IDictionary] -and $vanceConfig['microsoft_todo']['enabled'] -eq $true
    $vanceSlackConfigured = -not $Offline -and $vanceConfig['slack'] -is [Collections.IDictionary] -and $vanceConfig['slack']['enabled'] -eq $true
    $vanceSheetsConfigured = -not $Offline -and $vanceConfig['google_sheets'] -is [Collections.IDictionary] -and $vanceConfig['google_sheets']['enabled'] -eq $true
    $vanceContactsConfigured = -not $Offline -and $vanceConfig['google_contacts'] -is [Collections.IDictionary] -and $vanceConfig['google_contacts']['enabled'] -eq $true
    $vanceTasksConfigured = -not $Offline -and $vanceConfig['google_tasks'] -is [Collections.IDictionary] -and $vanceConfig['google_tasks']['enabled'] -eq $true
    $vanceTasksCreateConfigured = $false
    $vanceTasksCreateEnv = $null
    if (-not $Offline) {
        if ($vanceConfig.Contains('google_tasks_create')) {
            $vanceCreateProfile = $vanceConfig['google_tasks_create']
            if ($vanceCreateProfile -isnot [Collections.IDictionary] -or $vanceCreateProfile['enabled'] -isnot [bool]) { throw 'Invalid Tasks create profile' }
            foreach ($vanceField in $vanceCreateProfile.Keys) {
                if ($vanceField -cnotin @('enabled','operations','encryption_key_env','client_id','client_secrets_file')) { throw 'Invalid Tasks create profile field' }
            }
            $vanceTasksCreateConfigured = $vanceCreateProfile['enabled'] -eq $true
            if ($vanceTasksCreateConfigured) {
                $vanceCreateOperations = $vanceCreateProfile['operations']
                $vanceTasksCreateEnv = $vanceCreateProfile['encryption_key_env']
                if ($vanceCreateOperations -isnot [Collections.IList] -or $vanceCreateOperations.Count -ne 1 -or $vanceCreateOperations[0] -cne 'tasks.task.create' -or $vanceTasksCreateEnv -isnot [string] -or $vanceTasksCreateEnv -cnotmatch '^VANCE_GOOGLE_TASKS_CREATE_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Exact Tasks create capability and key required' }
            }
        }
        # The read and general Google patterns are broader. Never let another
        # provider reuse a reserved create-key reference, even if create is off.
        foreach ($vancePeerName in $vanceConfig.Keys) {
            $vancePeer = $vanceConfig[$vancePeerName]
            if ($vancePeerName -ceq 'google_tasks_create' -or $vancePeer -isnot [Collections.IDictionary]) { continue }
            $vancePeerRef = $vancePeer['encryption_key_env']
            if ($vancePeerRef -is [string] -and $vancePeerRef -match '^VANCE_GOOGLE_TASKS_CREATE_') { throw 'Tasks create key reference must be independent' }
        }
    }
    $vanceTodoCreateConfigured = $false
    $vanceTodoCreateEnv = $null
    if (-not $Offline) {
        $vanceGuidPattern = '^[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}$'
        if ($vanceConfig.Contains('microsoft_todo_create')) {
            $vanceTodoCreateProfile = $vanceConfig['microsoft_todo_create']
            if ($vanceTodoCreateProfile -isnot [Collections.IDictionary] -or $vanceTodoCreateProfile.Count -ne 6 -or $vanceTodoCreateProfile['enabled'] -isnot [bool] -or -not $vanceTodoCreateProfile['enabled']) { throw 'Invalid To Do create profile' }
            foreach ($vanceField in $vanceTodoCreateProfile.Keys) {
                if ($vanceField -cnotin @('enabled','operations','encryption_key_env','client_id','tenant_id','expected_subject')) { throw 'Invalid To Do create profile field' }
            }
            $vanceTodoCreateOperations = $vanceTodoCreateProfile['operations']
            $vanceTodoCreateEnv = $vanceTodoCreateProfile['encryption_key_env']
            if ($vanceTodoCreateOperations -isnot [Collections.IList] -or $vanceTodoCreateOperations.Count -ne 1 -or $vanceTodoCreateOperations[0] -cne 'microsoft.todo.task.create' -or $vanceTodoCreateEnv -isnot [string] -or $vanceTodoCreateEnv -cnotmatch '^VANCE_MICROSOFT_TODO_CREATE_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Exact To Do create capability and key required' }
            foreach ($vanceGuidField in @('client_id','tenant_id','expected_subject')) {
                $vanceGuidValue = $vanceTodoCreateProfile[$vanceGuidField]
                if ($vanceGuidValue -isnot [string] -or $vanceGuidValue -notmatch $vanceGuidPattern -or $vanceGuidValue -eq [Guid]::Empty.ToString()) { throw 'Exact To Do create identity required' }
            }
            foreach ($vancePeerName in @('microsoft_todo','outlook_mail','outlook_calendar','outlook_contacts','onedrive','microsoft_onenote','microsoft_teams')) {
                if (-not $vanceConfig.Contains($vancePeerName)) { continue }
                $vancePeer = $vanceConfig[$vancePeerName]
                if ($vancePeer -isnot [Collections.IDictionary]) { throw 'Invalid Microsoft peer profile' }
                $vancePeerClient = $vancePeer['client_id']
                if (($vancePeer['enabled'] -eq $true -and -not $vancePeerClient) -or ($null -ne $vancePeerClient -and ($vancePeerClient -isnot [string] -or $vancePeerClient -notmatch $vanceGuidPattern -or $vancePeerClient -eq [Guid]::Empty.ToString() -or $vancePeerClient -ieq $vanceTodoCreateProfile['client_id']))) { throw 'Independent Microsoft client required' }
            }
            $vanceTodoCreateConfigured = $true
        }
        foreach ($vancePeerName in $vanceConfig.Keys) {
            $vancePeer = $vanceConfig[$vancePeerName]
            if ($vancePeerName -ceq 'microsoft_todo_create' -or $vancePeer -isnot [Collections.IDictionary]) { continue }
            $vancePeerRef = $vancePeer['encryption_key_env']
            if ($vancePeerRef -is [string] -and $vancePeerRef -match '^VANCE_MICROSOFT_TODO_CREATE_') { throw 'To Do create key reference must be independent' }
        }
    }
    $vanceOutlookConfigured = -not $Offline -and $vanceConfig['outlook_mail'] -is [Collections.IDictionary] -and $vanceConfig['outlook_mail']['enabled'] -eq $true
    $vanceDiscordConfigured = -not $Offline -and $vanceConfig['discord'] -is [Collections.IDictionary] -and $vanceConfig['discord']['enabled'] -eq $true
    $vanceDropboxConfigured = -not $Offline -and $vanceConfig['dropbox'] -is [Collections.IDictionary] -and $vanceConfig['dropbox']['enabled'] -eq $true
    $vanceSlidesConfigured = -not $Offline -and $vanceConfig['google_slides'] -is [Collections.IDictionary] -and $vanceConfig['google_slides']['enabled'] -eq $true
    $vanceOutlookCalendarConfigured = -not $Offline -and $vanceConfig['outlook_calendar'] -is [Collections.IDictionary] -and $vanceConfig['outlook_calendar']['enabled'] -eq $true
    $vanceClassroomConfigured = -not $Offline -and $vanceConfig['google_classroom'] -is [Collections.IDictionary] -and $vanceConfig['google_classroom']['enabled'] -eq $true
    if ($vanceClassroomConfigured -and $vanceConfig['google_classroom']['metadata_retention'] -cne 'transient-only') { throw 'Classroom transient-only runtime required' }
    $vanceOneNoteConfigured = -not $Offline -and $vanceConfig['microsoft_onenote'] -is [Collections.IDictionary] -and $vanceConfig['microsoft_onenote']['enabled'] -eq $true
    if ($vanceOneNoteConfigured -and $vanceConfig['microsoft_onenote']['metadata_retention'] -cne 'transient-only') { throw 'OneNote transient-only runtime required' }
    $vanceTrelloConfigured = -not $Offline -and $vanceConfig['trello'] -is [Collections.IDictionary] -and $vanceConfig['trello']['enabled'] -eq $true
    if ($vanceTrelloConfigured -and $vanceConfig['trello']['metadata_retention'] -cne 'transient-only') { throw 'Trello transient-only runtime required' }
    $vanceGitLabConfigured = -not $Offline -and $vanceConfig['gitlab'] -is [Collections.IDictionary] -and $vanceConfig['gitlab']['enabled'] -eq $true
    if ($vanceGitLabConfigured -and $vanceConfig['gitlab']['metadata_retention'] -cne 'transient-only') { throw 'GitLab transient-only runtime required' }
    $vanceFormsConfigured = -not $Offline -and $vanceConfig['google_forms'] -is [Collections.IDictionary] -and $vanceConfig['google_forms']['enabled'] -eq $true
    if ($vanceFormsConfigured -and $vanceConfig['google_forms']['metadata_retention'] -cne 'transient-only') { throw 'Forms transient-only runtime required' }
    $vanceChatConfigured = -not $Offline -and $vanceConfig['google_chat'] -is [Collections.IDictionary] -and $vanceConfig['google_chat']['enabled'] -eq $true
    if ($vanceChatConfigured -and ($vanceConfig['google_chat']['metadata_retention'] -cne 'transient-only' -or $vanceConfig['google_chat']['account_context'] -cne 'workspace-managed')) { throw 'Google Chat managed transient-only runtime required' }
    $vanceOutlookContactsConfigured = -not $Offline -and $vanceConfig['outlook_contacts'] -is [Collections.IDictionary] -and $vanceConfig['outlook_contacts']['enabled'] -eq $true
    if ($vanceOutlookContactsConfigured -and $vanceConfig['outlook_contacts']['metadata_retention'] -cne 'transient-only') { throw 'Outlook Contacts transient-only runtime required' }
    $vanceAirtableConfigured = -not $Offline -and $vanceConfig['airtable'] -is [Collections.IDictionary] -and $vanceConfig['airtable']['enabled'] -eq $true
    if ($vanceAirtableConfigured -and $vanceConfig['airtable']['metadata_retention'] -cne 'transient-only') { throw 'Airtable transient-only runtime required' }
    $vanceTodoistConfigured = -not $Offline -and $vanceConfig['todoist'] -is [Collections.IDictionary] -and $vanceConfig['todoist']['enabled'] -eq $true
    if ($vanceTodoistConfigured -and $vanceConfig['todoist']['metadata_retention'] -cne 'transient-only') { throw 'Todoist transient-only runtime required' }
    $vanceFigmaConfigured = -not $Offline -and $vanceConfig['figma'] -is [Collections.IDictionary] -and $vanceConfig['figma']['enabled'] -eq $true
    if ($vanceFigmaConfigured -and $vanceConfig['figma']['metadata_retention'] -cne 'transient-only') { throw 'Figma transient-only runtime required' }
    $vanceZoomConfigured = -not $Offline -and $vanceConfig['zoom'] -is [Collections.IDictionary] -and $vanceConfig['zoom']['enabled'] -eq $true
    if ($vanceZoomConfigured -and ($vanceConfig['zoom']['metadata_retention'] -cne 'transient-only' -or $vanceConfig['zoom']['account_context'] -cne 'user-managed')) { throw 'Zoom transient-only runtime required' }
    $vanceHubSpotConfigured = -not $Offline -and $vanceConfig['hubspot'] -is [Collections.IDictionary] -and $vanceConfig['hubspot']['enabled'] -eq $true
    if ($vanceHubSpotConfigured -and ($vanceConfig['hubspot']['metadata_retention'] -cne 'transient-only' -or $vanceConfig['hubspot']['account_context'] -cne 'oauth-installation')) { throw 'HubSpot transient-only runtime required' }
    $vanceJiraConfigured = -not $Offline -and $vanceConfig['jira'] -is [Collections.IDictionary] -and $vanceConfig['jira']['enabled'] -eq $true
    if ($vanceJiraConfigured -and ($vanceConfig['jira']['metadata_retention'] -cne 'transient-only' -or $vanceConfig['jira']['account_context'] -cne 'site-restricted')) { throw 'Jira transient-only runtime required' }
    $vanceCalendlyConfigured = -not $Offline -and $vanceConfig['calendly'] -is [Collections.IDictionary] -and $vanceConfig['calendly']['enabled'] -eq $true
    if ($vanceCalendlyConfigured -and ($vanceConfig['calendly']['metadata_retention'] -cne 'transient-only' -or $vanceConfig['calendly']['account_context'] -cne 'scoped-oauth')) { throw 'Calendly transient-only runtime required' }
    $vanceMiroConfigured = -not $Offline -and $vanceConfig['miro'] -is [Collections.IDictionary] -and $vanceConfig['miro']['enabled'] -eq $true
    if ($vanceMiroConfigured -and ($vanceConfig['miro']['metadata_retention'] -cne 'transient-only' -or $vanceConfig['miro']['account_context'] -cne 'expiring-user-oauth')) { throw 'Miro transient-only runtime required' }
    $vanceMondayConfigured = -not $Offline -and $vanceConfig['monday'] -is [Collections.IDictionary] -and $vanceConfig['monday']['enabled'] -eq $true
    if ($vanceMondayConfigured -and ($vanceConfig['monday']['metadata_retention'] -cne 'transient-only' -or $vanceConfig['monday']['account_context'] -cne 'oauth-2.1')) { throw 'Monday transient-only runtime required' }
    $vanceBoxConfigured = -not $Offline -and $vanceConfig['box'] -is [Collections.IDictionary] -and $vanceConfig['box']['enabled'] -eq $true
    if ($vanceBoxConfigured -and ($vanceConfig['box']['metadata_retention'] -cne 'transient-only' -or $vanceConfig['box']['account_context'] -cne 'oauth-user')) { throw 'Box transient-only runtime required' }
    $vanceSentryConfigured = -not $Offline -and $vanceConfig['sentry'] -is [Collections.IDictionary] -and $vanceConfig['sentry']['enabled'] -eq $true
    if ($vanceSentryConfigured -and ($vanceConfig['sentry']['metadata_retention'] -cne 'transient-only' -or $vanceConfig['sentry']['account_context'] -cne 'oauth-org-scoped')) { throw 'Sentry transient-only runtime required' }
    $vanceMastodonConfigured = -not $Offline -and $vanceConfig['mastodon'] -is [Collections.IDictionary] -and $vanceConfig['mastodon']['enabled'] -eq $true
    if ($vanceMastodonConfigured -and ($vanceConfig['mastodon']['metadata_retention'] -cne 'transient-only' -or $vanceConfig['mastodon']['account_context'] -cne 'expiring-owner-oauth')) { throw 'Mastodon transient-only runtime required' }
    $vanceVimeoConfigured = -not $Offline -and $vanceConfig['vimeo'] -is [Collections.IDictionary] -and $vanceConfig['vimeo']['enabled'] -eq $true
    if ($vanceVimeoConfigured -and ($vanceConfig['vimeo']['metadata_retention'] -cne 'transient-only' -or $vanceConfig['vimeo']['account_context'] -cne 'expiring-owner-oauth')) { throw 'Vimeo transient-only runtime required' }
    $vanceZoteroConfigured = -not $Offline -and $vanceConfig['zotero'] -is [Collections.IDictionary] -and $vanceConfig['zotero']['enabled'] -eq $true
    if ($vanceZoteroConfigured -and ($vanceConfig['zotero']['metadata_retention'] -cne 'transient-only' -or $vanceConfig['zotero']['account_context'] -cne 'personal-library-read-key')) { throw 'Zotero transient-only runtime required' }
    $vanceSmartsheetConfigured = -not $Offline -and $vanceConfig['smartsheet'] -is [Collections.IDictionary] -and $vanceConfig['smartsheet']['enabled'] -eq $true
    if ($vanceSmartsheetConfigured -and ($vanceConfig['smartsheet']['metadata_retention'] -cne 'transient-only' -or $vanceConfig['smartsheet']['account_context'] -cne 'expiring-owner-oauth' -or $vanceConfig['smartsheet']['existing_business_enterprise_entitlement'] -ne $true)) { throw 'Smartsheet transient-only runtime required' }
    $vanceWrikeConfigured = -not $Offline -and $vanceConfig['wrike'] -is [Collections.IDictionary] -and $vanceConfig['wrike']['enabled'] -eq $true
    if ($vanceWrikeConfigured -and ($vanceConfig['wrike']['metadata_retention'] -cne 'transient-only' -or $vanceConfig['wrike']['account_context'] -cne 'expiring-owner-oauth' -or $vanceConfig['wrike']['existing_work_schedule_entitlement'] -ne $true)) { throw 'Wrike transient-only runtime required' }
    $vanceListsConfigured = -not $Offline -and $vanceConfig['microsoft_lists'] -is [Collections.IDictionary] -and $vanceConfig['microsoft_lists']['enabled'] -eq $true
    if ($vanceListsConfigured -and ($vanceConfig['microsoft_lists']['metadata_retention'] -cne 'transient-only' -or $vanceConfig['microsoft_lists']['account_context'] -cne 'work-school-delegated')) { throw 'Lists transient-only runtime required' }
    $vanceShiftsConfigured = -not $Offline -and $vanceConfig['microsoft_shifts'] -is [Collections.IDictionary] -and $vanceConfig['microsoft_shifts']['enabled'] -eq $true
    if ($vanceShiftsConfigured -and ($vanceConfig['microsoft_shifts']['metadata_retention'] -cne 'transient-only' -or $vanceConfig['microsoft_shifts']['account_context'] -cne 'work-school-delegated' -or $vanceConfig['microsoft_shifts']['entitlement'] -cne 'existing-licensed-organizational-shifts-admin-consent')) { throw 'Shifts transient-only runtime required' }
    $vancePlannerConfigured = -not $Offline -and $vanceConfig['microsoft_planner'] -is [Collections.IDictionary] -and $vanceConfig['microsoft_planner']['enabled'] -eq $true
    if ($vancePlannerConfigured -and ($vanceConfig['microsoft_planner']['metadata_retention'] -cne 'transient-only' -or $vanceConfig['microsoft_planner']['account_context'] -cne 'work-school-delegated')) { throw 'Planner transient-only runtime required' }
    $vanceYouTubeConfigured = -not $Offline -and $vanceConfig['youtube'] -is [Collections.IDictionary] -and $vanceConfig['youtube']['enabled'] -eq $true
    if ($vanceYouTubeConfigured -and ($vanceConfig['youtube']['metadata_retention'] -cne 'transient-only' -or $vanceConfig['youtube']['account_context'] -cne 'youtube-readonly-oauth')) { throw 'YouTube transient-only runtime required' }
    $vanceSearchConsoleConfigured = -not $Offline -and $vanceConfig['google_search_console'] -is [Collections.IDictionary] -and $vanceConfig['google_search_console']['enabled'] -eq $true
    if ($vanceSearchConsoleConfigured -and ($vanceConfig['google_search_console']['metadata_retention'] -cne 'transient-only' -or $vanceConfig['google_search_console']['account_context'] -cne 'search-console-readonly-oauth')) { throw 'SearchConsole transient-only runtime required' }
    $vanceAnalyticsConfigured = -not $Offline -and $vanceConfig['google_analytics'] -is [Collections.IDictionary] -and $vanceConfig['google_analytics']['enabled'] -eq $true
    if ($vanceAnalyticsConfigured -and ($vanceConfig['google_analytics']['metadata_retention'] -cne 'transient-only' -or $vanceConfig['google_analytics']['account_context'] -cne 'analytics-readonly-oauth')) { throw 'Analytics transient-only runtime required' }
    $vanceConfluenceConfigured = -not $Offline -and $vanceConfig['confluence'] -is [Collections.IDictionary] -and $vanceConfig['confluence']['enabled'] -eq $true
    if ($vanceConfluenceConfigured -and ($vanceConfig['confluence']['metadata_retention'] -cne 'transient-only' -or $vanceConfig['confluence']['account_context'] -cne 'site-restricted')) { throw 'Confluence transient-only runtime required' }
    $vanceTeamsConfigured = -not $Offline -and $vanceConfig['microsoft_teams'] -is [Collections.IDictionary] -and $vanceConfig['microsoft_teams']['enabled'] -eq $true
    if ($vanceTeamsConfigured -and $vanceConfig['microsoft_teams']['metadata_retention'] -cne 'transient-only') { throw 'Microsoft Teams transient-only runtime required' }
    $vanceOneDriveConfigured = -not $Offline -and $vanceConfig['onedrive'] -is [Collections.IDictionary] -and $vanceConfig['onedrive']['enabled'] -eq $true
    $vanceAsanaConfigured = -not $Offline -and $vanceConfig['asana'] -is [Collections.IDictionary] -and $vanceConfig['asana']['enabled'] -eq $true
    $vanceLinearConfigured = -not $Offline -and $vanceConfig['linear'] -is [Collections.IDictionary] -and $vanceConfig['linear']['enabled'] -eq $true
    if (-not $Offline -and -not $vanceGoogleConfigured -and -not $vanceCanvasConfigured -and -not $vanceWorkspaceConfigured -and -not $vanceGitHubConfigured -and -not $vanceNotionConfigured -and -not $vanceTodoConfigured -and -not $vanceSlackConfigured -and -not $vanceSheetsConfigured -and -not $vanceContactsConfigured -and -not $vanceTasksConfigured -and -not $vanceTasksCreateConfigured -and -not $vanceOutlookConfigured -and -not $vanceDiscordConfigured -and -not $vanceDropboxConfigured -and -not $vanceSlidesConfigured -and -not $vanceOutlookCalendarConfigured -and -not $vanceLinearConfigured -and -not $vanceAsanaConfigured -and -not $vanceOneDriveConfigured -and -not $vanceClassroomConfigured -and -not $vanceOneNoteConfigured -and -not $vanceTrelloConfigured -and -not $vanceGitLabConfigured -and -not $vanceFormsConfigured -and -not $vanceOutlookContactsConfigured -and -not $vanceTeamsConfigured -and -not $vanceAirtableConfigured -and -not $vanceTodoistConfigured -and -not $vanceFigmaConfigured -and -not $vanceZoomConfigured -and -not $vanceHubSpotConfigured -and -not $vanceJiraConfigured -and -not $vanceCalendlyConfigured -and -not $vanceMiroConfigured -and -not $vanceMondayConfigured -and -not $vanceBoxConfigured -and -not $vanceConfluenceConfigured -and -not $vanceChatConfigured -and -not $vanceTodoCreateConfigured) { throw 'Owner provider configuration required' }
    if ($vanceNotionConfigured -or $vanceTodoConfigured -or $vanceSlackConfigured -or $vanceSheetsConfigured -or $vanceContactsConfigured -or $vanceTasksConfigured -or $vanceTasksCreateConfigured -or $vanceOutlookConfigured -or $vanceDiscordConfigured -or $vanceDropboxConfigured -or $vanceSlidesConfigured -or $vanceOutlookCalendarConfigured -or $vanceLinearConfigured -or $vanceAsanaConfigured -or $vanceOneDriveConfigured -or $vanceClassroomConfigured -or $vanceOneNoteConfigured -or $vanceTrelloConfigured -or $vanceGitLabConfigured -or $vanceFormsConfigured -or $vanceOutlookContactsConfigured -or $vanceTeamsConfigured -or $vanceAirtableConfigured -or $vanceTodoistConfigured -or $vanceFigmaConfigured -or $vanceZoomConfigured -or $vanceHubSpotConfigured -or $vanceJiraConfigured -or $vanceCalendlyConfigured -or $vanceMiroConfigured -or $vanceMondayConfigured -or $vanceBoxConfigured -or $vanceConfluenceConfigured -or $vanceChatConfigured -or $vanceTodoCreateConfigured) {
        # Match the owner setup wrappers' DPAPI format and default names.
        # Offline mode never imports the reader, inspects a file or loads a key.
        . (Join-Path $PSScriptRoot 'vance-provider-secret-reader.ps1')
        $vanceDefaultSecretRoot = [IO.Path]::GetFullPath((Join-Path ([Environment]::GetFolderPath([Environment+SpecialFolder]::LocalApplicationData)) 'Vance\secrets'))
        $vanceProviderRoot = if ($ProviderSecretDirectory) { [IO.Path]::GetFullPath($ProviderSecretDirectory) } else { $vanceDefaultSecretRoot }
        $vanceStateValue = if ($vanceConfig['state_directory']) { [string]$vanceConfig['state_directory'] } else { '.vance' }
        $vanceState = [IO.Path]::GetFullPath($vanceStateValue,[IO.Path]::GetDirectoryName($vanceConfigPath))
        foreach ($vanceBase in @($vanceRepo,$vanceState)) {
            $vanceBasePrefix = $vanceBase.TrimEnd('\','/') + [IO.Path]::DirectorySeparatorChar
            if ($vanceProviderRoot.Equals($vanceBase,[StringComparison]::OrdinalIgnoreCase) -or $vanceProviderRoot.StartsWith($vanceBasePrefix,[StringComparison]::OrdinalIgnoreCase)) { throw 'Protected secrets must be outside checkout and state' }
        }
    }
    if ($vanceNotionConfigured) {
        $vanceNotionEnv = $vanceConfig['notion']['encryption_key_env']
        if ($vanceNotionEnv -cnotmatch '^VANCE_NOTION_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid Notion key reference' }
        $vanceFailure = 'existing-protected-notion-key-unavailable'
        $vanceProviderKeys[$vanceNotionEnv] = Get-VanceProviderSecret $vanceNotionEnv $vanceProviderRoot
        if ($vanceProviderKeys[$vanceNotionEnv] -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing Notion key required' }
    }
    if ($vanceTodoConfigured) {
        $vanceTodoEnv = $vanceConfig['microsoft_todo']['encryption_key_env']
        if ($vanceTodoEnv -cnotmatch '^VANCE_MICROSOFT_TODO_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid Microsoft To Do key reference' }
        $vanceFailure = 'existing-protected-microsoft-todo-key-unavailable'
        $vanceProviderKeys[$vanceTodoEnv] = Get-VanceProviderSecret $vanceTodoEnv $vanceProviderRoot
        if ($vanceProviderKeys[$vanceTodoEnv] -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing Microsoft To Do key required' }
    }
    if ($vanceSlackConfigured) {
        $vanceSlackEnv = $vanceConfig['slack']['encryption_key_env']
        if ($vanceSlackEnv -cnotmatch '^VANCE_SLACK_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid Slack key reference' }
        $vanceFailure = 'existing-protected-slack-key-unavailable'
        $vanceProviderKeys[$vanceSlackEnv] = Get-VanceProviderSecret $vanceSlackEnv $vanceProviderRoot
        if ($vanceProviderKeys[$vanceSlackEnv] -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing Slack key required' }
    }
    if ($vanceSheetsConfigured) {
        $vanceSheetsEnv = $vanceConfig['google_sheets']['encryption_key_env']
        if ($vanceSheetsEnv -cnotmatch '^VANCE_GOOGLE_SHEETS_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid Google Sheets key reference' }
        $vanceFailure = 'existing-protected-google-sheets-key-unavailable'
        $vanceProviderKeys[$vanceSheetsEnv] = Get-VanceProviderSecret $vanceSheetsEnv $vanceProviderRoot
        if ($vanceProviderKeys[$vanceSheetsEnv] -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing Google Sheets key required' }
    }
    if ($vanceContactsConfigured) {
        $vanceContactsEnv = $vanceConfig['google_contacts']['encryption_key_env']
        if ($vanceContactsEnv -cnotmatch '^VANCE_GOOGLE_CONTACTS_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid Google Contacts key reference' }
        $vanceFailure = 'existing-protected-google-contacts-key-unavailable'
        $vanceProviderKeys[$vanceContactsEnv] = Get-VanceProviderSecret $vanceContactsEnv $vanceProviderRoot
        if ($vanceProviderKeys[$vanceContactsEnv] -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing Google Contacts key required' }
    }
    if ($vanceTasksConfigured) {
        $vanceTasksEnv = $vanceConfig['google_tasks']['encryption_key_env']
        if ($vanceTasksEnv -cnotmatch '^VANCE_GOOGLE_TASKS_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid Google Tasks key reference' }
        $vanceFailure = 'existing-protected-google-tasks-key-unavailable'
        $vanceProviderKeys[$vanceTasksEnv] = Get-VanceProviderSecret $vanceTasksEnv $vanceProviderRoot
        if ($vanceProviderKeys[$vanceTasksEnv] -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing Google Tasks key required' }
    }
    if ($vanceTasksCreateConfigured) {
        $vanceFailure = 'existing-protected-google-tasks-create-key-unavailable'
        $vanceProviderKeys[$vanceTasksCreateEnv] = Get-VanceProviderSecret $vanceTasksCreateEnv $vanceProviderRoot
        if ($vanceProviderKeys[$vanceTasksCreateEnv] -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing Google Tasks create key required' }
    }
    if ($vanceTodoCreateConfigured) {
        $vanceFailure = 'existing-protected-microsoft-todo-create-key-unavailable'
        $vanceProviderKeys[$vanceTodoCreateEnv] = Get-VanceProviderSecret $vanceTodoCreateEnv $vanceProviderRoot
        if ($vanceProviderKeys[$vanceTodoCreateEnv] -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing Microsoft To Do create key required' }
    }
    if ($vanceOutlookConfigured) {
        $vanceOutlookEnv = $vanceConfig['outlook_mail']['encryption_key_env']
        if ($vanceOutlookEnv -cnotmatch '^VANCE_OUTLOOK_MAIL_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid Outlook Mail key reference' }
        $vanceFailure = 'existing-protected-outlook-mail-key-unavailable'
        $vanceProviderKeys[$vanceOutlookEnv] = Get-VanceProviderSecret $vanceOutlookEnv $vanceProviderRoot
        if ($vanceProviderKeys[$vanceOutlookEnv] -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing Outlook Mail key required' }
    }
    if ($vanceDiscordConfigured) {
        $vanceDiscordEnv = $vanceConfig['discord']['encryption_key_env']
        if ($vanceDiscordEnv -cnotmatch '^VANCE_DISCORD_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid Discord key reference' }
        $vanceFailure = 'existing-protected-discord-key-unavailable'
        $vanceProviderKeys[$vanceDiscordEnv] = Get-VanceProviderSecret $vanceDiscordEnv $vanceProviderRoot
        if ($vanceProviderKeys[$vanceDiscordEnv] -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing Discord read key required' }
    }
    if ($vanceDropboxConfigured) {
        $vanceDropboxEnv = $vanceConfig['dropbox']['encryption_key_env']
        if ($vanceDropboxEnv -cnotmatch '^VANCE_DROPBOX_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid Dropbox key reference' }
        $vanceFailure = 'existing-protected-dropbox-key-unavailable'
        $vanceProviderKeys[$vanceDropboxEnv] = Get-VanceProviderSecret $vanceDropboxEnv $vanceProviderRoot
        if ($vanceProviderKeys[$vanceDropboxEnv] -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing Dropbox read key required' }
    }
    if ($vanceSlidesConfigured) {
        $vanceSlidesEnv = $vanceConfig['google_slides']['encryption_key_env']
        if ($vanceSlidesEnv -cnotmatch '^VANCE_GOOGLE_SLIDES_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid Google Slides key reference' }
        $vanceFailure = 'existing-protected-slides-key-unavailable'
        $vanceProviderKeys[$vanceSlidesEnv] = Get-VanceProviderSecret $vanceSlidesEnv $vanceProviderRoot
        if ($vanceProviderKeys[$vanceSlidesEnv] -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing Slides read key required' }
    }
    if ($vanceOutlookCalendarConfigured) {
        $vanceCalendarEnv = $vanceConfig['outlook_calendar']['encryption_key_env']
        if ($vanceCalendarEnv -cnotmatch '^VANCE_OUTLOOK_CALENDAR_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid Outlook Calendar key reference' }
        $vanceFailure = 'existing-protected-outlook-calendar-key-unavailable'
        $vanceProviderKeys[$vanceCalendarEnv] = Get-VanceProviderSecret $vanceCalendarEnv $vanceProviderRoot
        if ($vanceProviderKeys[$vanceCalendarEnv] -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing Outlook Calendar read key required' }
    }
    if ($vanceLinearConfigured) {
        $vanceLinearEnv = $vanceConfig['linear']['encryption_key_env']
        if ($vanceLinearEnv -cnotmatch '^VANCE_LINEAR_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid Linear key reference' }
        $vanceFailure = 'existing-protected-linear-key-unavailable'
        $vanceProviderKeys[$vanceLinearEnv] = Get-VanceProviderSecret $vanceLinearEnv $vanceProviderRoot
        if ($vanceProviderKeys[$vanceLinearEnv] -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing Linear read key required' }
    }
    if ($vanceAsanaConfigured) {
        $vanceAsanaEnv = $vanceConfig['asana']['encryption_key_env']
        if ($vanceAsanaEnv -cnotmatch '^VANCE_ASANA_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid Asana key reference' }
        $vanceFailure = 'existing-protected-asana-key-unavailable'
        $vanceProviderKeys[$vanceAsanaEnv] = Get-VanceProviderSecret $vanceAsanaEnv $vanceProviderRoot
        if ($vanceProviderKeys[$vanceAsanaEnv] -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing Asana read key required' }
    }
    if ($vanceOneDriveConfigured) {
        $vanceOneDriveEnv = $vanceConfig['onedrive']['encryption_key_env']
        if ($vanceOneDriveEnv -cnotmatch '^VANCE_ONEDRIVE_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid OneDrive key reference' }
        $vanceFailure = 'existing-protected-onedrive-key-unavailable'
        $vanceProviderKeys[$vanceOneDriveEnv] = Get-VanceProviderSecret $vanceOneDriveEnv $vanceProviderRoot
        if ($vanceProviderKeys[$vanceOneDriveEnv] -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing OneDrive read key required' }
    }
    if ($vanceClassroomConfigured) {
        $vanceClassroomEnv = $vanceConfig['google_classroom']['encryption_key_env']
        if ($vanceClassroomEnv -cnotmatch '^VANCE_GOOGLE_CLASSROOM_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid Classroom key reference' }
        $vanceFailure = 'existing-protected-classroom-key-unavailable'
        $vanceProviderKeys[$vanceClassroomEnv] = Get-VanceProviderSecret $vanceClassroomEnv $vanceProviderRoot
        if ($vanceProviderKeys[$vanceClassroomEnv] -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing Classroom read key required' }
    }
    if ($vanceOneNoteConfigured) {
        $vanceOneNoteEnv = $vanceConfig['microsoft_onenote']['encryption_key_env']
        if ($vanceOneNoteEnv -cnotmatch '^VANCE_MICROSOFT_ONENOTE_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid OneNote key reference' }
        $vanceFailure = 'existing-protected-onenote-key-unavailable'
        $vanceProviderKeys[$vanceOneNoteEnv] = Get-VanceProviderSecret $vanceOneNoteEnv $vanceProviderRoot
        if ($vanceProviderKeys[$vanceOneNoteEnv] -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing OneNote read key required' }
    }
    if ($vanceTrelloConfigured) {
        $vanceTrelloEnv = $vanceConfig['trello']['encryption_key_env']
        if ($vanceTrelloEnv -cnotmatch '^VANCE_TRELLO_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid Trello key reference' }
        $vanceFailure = 'existing-protected-trello-key-unavailable'
        $vanceProviderKeys[$vanceTrelloEnv] = Get-VanceProviderSecret $vanceTrelloEnv $vanceProviderRoot
        if ($vanceProviderKeys[$vanceTrelloEnv] -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing Trello read key required' }
    }
    if ($vanceGitLabConfigured) {
        $vanceGitLabEnv = $vanceConfig['gitlab']['encryption_key_env']
        if ($vanceGitLabEnv -cnotmatch '^VANCE_GITLAB_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid GitLab key reference' }
        $vanceFailure = 'existing-protected-gitlab-key-unavailable'
        $vanceProviderKeys[$vanceGitLabEnv] = Get-VanceProviderSecret $vanceGitLabEnv $vanceProviderRoot
        if ($vanceProviderKeys[$vanceGitLabEnv] -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing GitLab read key required' }
    }
    if ($vanceFormsConfigured) {
        $vanceFormsEnv = $vanceConfig['google_forms']['encryption_key_env']
        if ($vanceFormsEnv -cnotmatch '^VANCE_GOOGLE_FORMS_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid Forms key reference' }
        $vanceFailure = 'existing-protected-forms-key-unavailable'
        $vanceProviderKeys[$vanceFormsEnv] = Get-VanceProviderSecret $vanceFormsEnv $vanceProviderRoot
        if ($vanceProviderKeys[$vanceFormsEnv] -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing Forms read key required' }
    }
    if ($vanceChatConfigured) {
        $vanceChatEnv = $vanceConfig['google_chat']['encryption_key_env']
        if ($vanceChatEnv -cnotmatch '^VANCE_GOOGLE_CHAT_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid Chat key reference' }
        $vanceFailure = 'existing-protected-chat-key-unavailable'
        $vanceProviderKeys[$vanceChatEnv] = Get-VanceProviderSecret $vanceChatEnv $vanceProviderRoot
        if ($vanceProviderKeys[$vanceChatEnv] -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing Google Chat read key required' }
    }
    if ($vanceOutlookContactsConfigured) {
        $vanceOutlookContactsEnv = $vanceConfig['outlook_contacts']['encryption_key_env']
        if ($vanceOutlookContactsEnv -cnotmatch '^VANCE_OUTLOOK_CONTACTS_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid Outlook Contacts key reference' }
        $vanceFailure='existing-protected-outlook-contacts-key-unavailable'
        $vanceProviderKeys[$vanceOutlookContactsEnv] = Get-VanceProviderSecret $vanceOutlookContactsEnv $vanceProviderRoot
        if ($vanceProviderKeys[$vanceOutlookContactsEnv] -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing Outlook Contacts read key required' }
    }
    if ($vanceAirtableConfigured) {
        $vanceAirtableEnv = $vanceConfig['airtable']['encryption_key_env']
        if ($vanceAirtableEnv -cnotmatch '^VANCE_AIRTABLE_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid Airtable key reference' }
        $vanceFailure='existing-protected-airtable-key-unavailable'
        $vanceProviderKeys[$vanceAirtableEnv] = Get-VanceProviderSecret $vanceAirtableEnv $vanceProviderRoot
        if ($vanceProviderKeys[$vanceAirtableEnv] -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing Airtable read key required' }
    }
    if ($vanceTodoistConfigured) {
        $vanceTodoistEnv = $vanceConfig['todoist']['encryption_key_env']
        if ($vanceTodoistEnv -cnotmatch '^VANCE_TODOIST_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid Todoist key reference' }
        $vanceFailure='existing-protected-todoist-key-unavailable'
        $vanceProviderKeys[$vanceTodoistEnv] = Get-VanceProviderSecret $vanceTodoistEnv $vanceProviderRoot
        if ($vanceProviderKeys[$vanceTodoistEnv] -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing Todoist read key required' }
    }
    if ($vanceFigmaConfigured) {
        $vanceFigmaEnv = $vanceConfig['figma']['encryption_key_env']
        if ($vanceFigmaEnv -cnotmatch '^VANCE_FIGMA_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid Figma key reference' }
        $vanceFailure='existing-protected-figma-key-unavailable'
        $vanceProviderKeys[$vanceFigmaEnv] = Get-VanceProviderSecret $vanceFigmaEnv $vanceProviderRoot
        if ($vanceProviderKeys[$vanceFigmaEnv] -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing Figma read key required' }
    }
    if ($vanceZoomConfigured) {
        $vanceZoomEnv = $vanceConfig['zoom']['encryption_key_env']
        if ($vanceZoomEnv -cnotmatch '^VANCE_ZOOM_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid Zoom key reference' }
        $vanceFailure='existing-protected-zoom-key-unavailable'
        $vanceProviderKeys[$vanceZoomEnv] = Get-VanceProviderSecret $vanceZoomEnv $vanceProviderRoot
        if ($vanceProviderKeys[$vanceZoomEnv] -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing Zoom read key required' }
    }
    if ($vanceHubSpotConfigured) {
        $vanceHubSpotEnv = $vanceConfig['hubspot']['encryption_key_env']
        if ($vanceHubSpotEnv -cnotmatch '^VANCE_HUBSPOT_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid HubSpot key reference' }
        $vanceFailure='existing-protected-hubspot-key-unavailable'
        $vanceProviderKeys[$vanceHubSpotEnv] = Get-VanceProviderSecret $vanceHubSpotEnv $vanceProviderRoot
        if ($vanceProviderKeys[$vanceHubSpotEnv] -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing HubSpot read key required' }
    }
    if ($vanceJiraConfigured) {
        $vanceJiraEnv = $vanceConfig['jira']['encryption_key_env']
        if ($vanceJiraEnv -cnotmatch '^VANCE_JIRA_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid Jira key reference' }
        $vanceFailure='existing-protected-jira-key-unavailable'
        $vanceProviderKeys[$vanceJiraEnv] = Get-VanceProviderSecret $vanceJiraEnv $vanceProviderRoot
        if ($vanceProviderKeys[$vanceJiraEnv] -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing Jira read key required' }
    }
    if ($vanceCalendlyConfigured) {
        $vanceCalendlyEnv = $vanceConfig['calendly']['encryption_key_env']
        if ($vanceCalendlyEnv -cnotmatch '^VANCE_CALENDLY_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid Calendly key reference' }
        $vanceFailure='existing-protected-calendly-key-unavailable'
        $vanceProviderKeys[$vanceCalendlyEnv] = Get-VanceProviderSecret $vanceCalendlyEnv $vanceProviderRoot
        if ($vanceProviderKeys[$vanceCalendlyEnv] -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing Calendly read key required' }
    }
    if ($vanceMiroConfigured) {
        $vanceMiroEnv = $vanceConfig['miro']['encryption_key_env']
        if ($vanceMiroEnv -cnotmatch '^VANCE_MIRO_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid Miro key reference' }
        $vanceFailure='existing-protected-miro-key-unavailable'
        $vanceProviderKeys[$vanceMiroEnv] = Get-VanceProviderSecret $vanceMiroEnv $vanceProviderRoot
        if ($vanceProviderKeys[$vanceMiroEnv] -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing Miro read key required' }
    }
    if ($vanceMondayConfigured) {
        $vanceMondayEnv = $vanceConfig['monday']['encryption_key_env']
        if ($vanceMondayEnv -cnotmatch '^VANCE_MONDAY_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid Monday key reference' }
        $vanceFailure='existing-protected-monday-key-unavailable'
        $vanceProviderKeys[$vanceMondayEnv] = Get-VanceProviderSecret $vanceMondayEnv $vanceProviderRoot
        if ($vanceProviderKeys[$vanceMondayEnv] -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing Monday read key required' }
    }
    if ($vanceBoxConfigured) {
        $vanceBoxEnv = $vanceConfig['box']['encryption_key_env']
        if ($vanceBoxEnv -cnotmatch '^VANCE_BOX_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid Box key reference' }
        $vanceFailure='existing-protected-box-key-unavailable'
        $vanceProviderKeys[$vanceBoxEnv] = Get-VanceProviderSecret $vanceBoxEnv $vanceProviderRoot
        if ($vanceProviderKeys[$vanceBoxEnv] -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing Box read key required' }
    }
    if ($vanceSentryConfigured) {
        $vanceSentryEnv = $vanceConfig['sentry']['encryption_key_env']
        if ($vanceSentryEnv -cnotmatch '^VANCE_SENTRY_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid Sentry key reference' }
        $vanceFailure='existing-protected-sentry-key-unavailable'
        $vanceProviderKeys[$vanceSentryEnv] = Get-VanceProviderSecret $vanceSentryEnv $vanceProviderRoot
        if ($vanceProviderKeys[$vanceSentryEnv] -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing Sentry read key required' }
    }
    if ($vanceMastodonConfigured) {
        $vanceMastodonEnv = $vanceConfig['mastodon']['encryption_key_env']
        if ($vanceMastodonEnv -cnotmatch '^VANCE_MASTODON_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid Mastodon key reference' }
        $vanceFailure='existing-protected-mastodon-key-unavailable'
        $vanceProviderKeys[$vanceMastodonEnv] = Get-VanceProviderSecret $vanceMastodonEnv $vanceProviderRoot
        if ($vanceProviderKeys[$vanceMastodonEnv] -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing Mastodon read key required' }
    }
    if ($vanceVimeoConfigured) {
        $vanceVimeoEnv = $vanceConfig['vimeo']['encryption_key_env']
        if ($vanceVimeoEnv -cnotmatch '^VANCE_VIMEO_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid Vimeo key reference' }
        $vanceFailure='existing-protected-vimeo-key-unavailable'
        $vanceProviderKeys[$vanceVimeoEnv] = Get-VanceProviderSecret $vanceVimeoEnv $vanceProviderRoot
        if ($vanceProviderKeys[$vanceVimeoEnv] -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing Vimeo read key required' }
    }
    if ($vanceZoteroConfigured) {
        $vanceZoteroEnv = $vanceConfig['zotero']['encryption_key_env']
        if ($vanceZoteroEnv -cnotmatch '^VANCE_ZOTERO_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid Zotero key reference' }
        $vanceFailure='existing-protected-zotero-key-unavailable'
        $vanceProviderKeys[$vanceZoteroEnv] = Get-VanceProviderSecret $vanceZoteroEnv $vanceProviderRoot
        if ($vanceProviderKeys[$vanceZoteroEnv] -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing Zotero read key required' }
    }
    if ($vanceSmartsheetConfigured) {
        $vanceSmartsheetEnv = $vanceConfig['smartsheet']['encryption_key_env']
        if ($vanceSmartsheetEnv -cnotmatch '^VANCE_SMARTSHEET_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid Smartsheet key reference' }
        $vanceFailure='existing-protected-smartsheet-key-unavailable'
        $vanceProviderKeys[$vanceSmartsheetEnv] = Get-VanceProviderSecret $vanceSmartsheetEnv $vanceProviderRoot
        if ($vanceProviderKeys[$vanceSmartsheetEnv] -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing Smartsheet read key required' }
    }
    if ($vanceWrikeConfigured) {
        $vanceWrikeEnv = $vanceConfig['wrike']['encryption_key_env']
        if ($vanceWrikeEnv -cnotmatch '^VANCE_WRIKE_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid Wrike key reference' }
        $vanceFailure='existing-protected-wrike-key-unavailable'
        $vanceProviderKeys[$vanceWrikeEnv] = Get-VanceProviderSecret $vanceWrikeEnv $vanceProviderRoot
        if ($vanceProviderKeys[$vanceWrikeEnv] -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing Wrike read key required' }
    }
    if ($vanceListsConfigured) {
        $vanceListsEnv = $vanceConfig['microsoft_lists']['encryption_key_env']
        if ($vanceListsEnv -cnotmatch '^VANCE_MICROSOFT_LISTS_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid Lists key reference' }
        $vanceFailure='existing-protected-microsoft-lists-key-unavailable'
        $vanceProviderKeys[$vanceListsEnv] = Get-VanceProviderSecret $vanceListsEnv $vanceProviderRoot
        if ($vanceProviderKeys[$vanceListsEnv] -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing Lists read key required' }
    }
    if ($vanceShiftsConfigured) {
        $vanceShiftsEnv = $vanceConfig['microsoft_shifts']['encryption_key_env']
        if ($vanceShiftsEnv -cnotmatch '^VANCE_MICROSOFT_SHIFTS_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid Shifts key reference' }
        $vanceFailure='existing-protected-microsoft-shifts-key-unavailable'
        $vanceProviderKeys[$vanceShiftsEnv] = Get-VanceProviderSecret $vanceShiftsEnv $vanceProviderRoot
        if ($vanceProviderKeys[$vanceShiftsEnv] -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing Shifts read key required' }
    }
    if ($vancePlannerConfigured) {
        $vancePlannerEnv = $vanceConfig['microsoft_planner']['encryption_key_env']
        if ($vancePlannerEnv -cnotmatch '^VANCE_MICROSOFT_PLANNER_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid Planner key reference' }
        $vanceFailure='existing-protected-microsoft-planner-key-unavailable'
        $vanceProviderKeys[$vancePlannerEnv] = Get-VanceProviderSecret $vancePlannerEnv $vanceProviderRoot
        if ($vanceProviderKeys[$vancePlannerEnv] -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing Planner read key required' }
    }
    if ($vanceYouTubeConfigured) {
        $vanceYouTubeEnv = $vanceConfig['youtube']['encryption_key_env']
        if ($vanceYouTubeEnv -cnotmatch '^VANCE_YOUTUBE_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid YouTube key reference' }
        $vanceFailure='existing-protected-youtube-key-unavailable'
        $vanceProviderKeys[$vanceYouTubeEnv] = Get-VanceProviderSecret $vanceYouTubeEnv $vanceProviderRoot
        if ($vanceProviderKeys[$vanceYouTubeEnv] -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing YouTube read key required' }
    }
    if ($vanceSearchConsoleConfigured) {
        $vanceSearchConsoleEnv = $vanceConfig['google_search_console']['encryption_key_env']
        if ($vanceSearchConsoleEnv -cnotmatch '^VANCE_GOOGLE_SEARCH_CONSOLE_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid SearchConsole key reference' }
        $vanceFailure='existing-protected-google_search_console-key-unavailable'
        $vanceProviderKeys[$vanceSearchConsoleEnv] = Get-VanceProviderSecret $vanceSearchConsoleEnv $vanceProviderRoot
        if ($vanceProviderKeys[$vanceSearchConsoleEnv] -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing SearchConsole read key required' }
    }
    if ($vanceAnalyticsConfigured) {
        $vanceAnalyticsEnv = $vanceConfig['google_analytics']['encryption_key_env']
        if ($vanceAnalyticsEnv -cnotmatch '^VANCE_GOOGLE_ANALYTICS_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid Analytics key reference' }
        $vanceFailure='existing-protected-google_analytics-key-unavailable'
        $vanceProviderKeys[$vanceAnalyticsEnv] = Get-VanceProviderSecret $vanceAnalyticsEnv $vanceProviderRoot
        if ($vanceProviderKeys[$vanceAnalyticsEnv] -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing Analytics read key required' }
    }
    if ($vanceConfluenceConfigured) {
        $vanceConfluenceEnv = $vanceConfig['confluence']['encryption_key_env']
        if ($vanceConfluenceEnv -cnotmatch '^VANCE_CONFLUENCE_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid Confluence key reference' }
        $vanceFailure='existing-protected-confluence-key-unavailable'
        $vanceProviderKeys[$vanceConfluenceEnv] = Get-VanceProviderSecret $vanceConfluenceEnv $vanceProviderRoot
        if ($vanceProviderKeys[$vanceConfluenceEnv] -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing Confluence read key required' }
    }
    if ($vanceTeamsConfigured) {
        $vanceTeamsEnv = $vanceConfig['microsoft_teams']['encryption_key_env']
        if ($vanceTeamsEnv -cnotmatch '^VANCE_MICROSOFT_TEAMS_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid Microsoft Teams key reference' }
        $vanceFailure='existing-protected-microsoft-teams-key-unavailable'
        $vanceProviderKeys[$vanceTeamsEnv] = Get-VanceProviderSecret $vanceTeamsEnv $vanceProviderRoot
        if ($vanceProviderKeys[$vanceTeamsEnv] -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing Microsoft Teams read key required' }
    }
    if ($vanceGitHubConfigured) {
        $vanceGitHubEnv = $vanceConfig['github']['encryption_key_env']
        if ($vanceGitHubEnv -cnotmatch '^VANCE_GITHUB_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid GitHub key reference' }
        $vanceFailure = 'existing-protected-github-key-unavailable'
        $vanceProviderKeys[$vanceGitHubEnv] = [Environment]::GetEnvironmentVariable($vanceGitHubEnv,'Process')
        if ($vanceProviderKeys[$vanceGitHubEnv] -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing GitHub key required' }
    }
    if ($vanceWorkspaceConfigured) {
        $vanceWorkspaceEnv = $vanceConfig['google_workspace']['encryption_key_env']
        if ($vanceWorkspaceEnv -cnotmatch '^VANCE_WORKSPACE_[A-Z0-9_]*(?:ENCRYPTION_KEY|KEY)$') { throw 'Invalid Workspace key reference' }
        $vanceFailure='existing-protected-workspace-key-unavailable'
        $vanceProviderKeys[$vanceWorkspaceEnv] = [Environment]::GetEnvironmentVariable($vanceWorkspaceEnv,'Process')
        if ($vanceProviderKeys[$vanceWorkspaceEnv] -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing Workspace key required' }
    }
    if ($vanceCanvasConfigured) {
        $vanceCanvasEnv = $vanceConfig['canvas']['encryption_key_env']
        if ($vanceCanvasEnv -cnotmatch '^VANCE_CANVAS_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid Canvas key reference' }
        $vanceFailure = 'existing-protected-canvas-key-unavailable'
        $vanceProviderKeys[$vanceCanvasEnv] = [Environment]::GetEnvironmentVariable($vanceCanvasEnv,'Process')
        if ($vanceProviderKeys[$vanceCanvasEnv] -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Existing Canvas key required' }
    }
    if ($vanceGoogleConfigured) {
        $vanceKeyEnv = $vanceConfig['google']['encryption_key_env']
        if ($vanceKeyEnv -cnotmatch '^VANCE_GOOGLE_[A-Z0-9_]*ENCRYPTION_KEY$') { throw 'Invalid key reference' }
    }
    $vancePython = Join-Path $vanceRepo '.vance\activity-env\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $vancePython -PathType Leaf)) { throw 'Voice environment missing' }
    if ($vanceGoogleConfigured) {
      $vanceFailure = 'existing-protected-google-key-unavailable'
      $vanceKey = [Environment]::GetEnvironmentVariable($vanceKeyEnv, 'Process')
      if (-not $vanceKey) {
        $vanceRoot = Join-Path ([Environment]::GetFolderPath([Environment+SpecialFolder]::LocalApplicationData)) 'Vance\secrets'
        $vanceInfo = Get-Item -LiteralPath (Join-Path $vanceRoot ($KeyName + '.dpapi')) -Force
        if ($vanceInfo.PSIsContainer -or $vanceInfo.Length -lt 1 -or $vanceInfo.Length -gt 16384) { throw 'Invalid key file' }
        $vanceAncestor = $vanceInfo
        while ($vanceAncestor) {
            if ($vanceAncestor.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Unsafe key path' }
            $vanceAncestor = if ($vanceAncestor -is [IO.FileInfo]) { $vanceAncestor.Directory } else { $vanceAncestor.Parent }
        }
        $vanceKeyBytes = [Security.Cryptography.ProtectedData]::Unprotect(
            [IO.File]::ReadAllBytes($vanceInfo.FullName),
            [Text.Encoding]::UTF8.GetBytes('VANCE Google token encryption key v1'),
            [Security.Cryptography.DataProtectionScope]::CurrentUser)
        if ($vanceKeyBytes.Length -ne 32) { throw 'Invalid key length' }
        $vanceKey = [Convert]::ToBase64String($vanceKeyBytes).Replace('+', '-').Replace('/', '_')
      } elseif ($vanceKey -cnotmatch '^[A-Za-z0-9_-]{43}=$') { throw 'Invalid encryption key' }
      $vanceProviderKeys[$vanceKeyEnv] = $vanceKey
    }
    if ($vanceTasksCreateConfigured) {
        # Compare canonical decoded key bytes, not just reference names or
        # potentially noncanonical Base64 spellings. Only selected keys have
        # been read; never inspect disabled/unselected peer secrets.
        $vanceFailure = 'google-tasks-create-key-not-independent'
        $vanceCreateBytes = [Convert]::FromBase64String($vanceProviderKeys[$vanceTasksCreateEnv].Replace('-','+').Replace('_','/'))
        try {
            $vanceCreateCanonical = [Convert]::ToBase64String($vanceCreateBytes)
            foreach ($vancePeerRef in $vanceProviderKeys.Keys) {
                if ($vancePeerRef -ieq $vanceTasksCreateEnv) { continue }
                $vancePeerBytes = [Convert]::FromBase64String($vanceProviderKeys[$vancePeerRef].Replace('-','+').Replace('_','/'))
                try {
                    if ([Convert]::ToBase64String($vancePeerBytes) -ceq $vanceCreateCanonical) { throw 'Tasks create key material must be independent' }
                } finally { [Array]::Clear($vancePeerBytes,0,$vancePeerBytes.Length) }
            }
        } finally {
            [Array]::Clear($vanceCreateBytes,0,$vanceCreateBytes.Length)
            $vanceCreateCanonical = $null
        }
    }
    if ($vanceAirtableConfigured) {
        # Compare canonical decoded key bytes, not just reference names or
        # potentially noncanonical Base64 spellings. Only selected keys have
        # been read; never inspect disabled/unselected peer secrets.
        $vanceFailure = 'airtable-key-not-independent'
        $vanceCreateBytes = [Convert]::FromBase64String($vanceProviderKeys[$vanceAirtableEnv].Replace('-','+').Replace('_','/'))
        try {
            $vanceCreateCanonical = [Convert]::ToBase64String($vanceCreateBytes)
            foreach ($vancePeerRef in $vanceProviderKeys.Keys) {
                if ($vancePeerRef -ieq $vanceAirtableEnv) { continue }
                $vancePeerBytes = [Convert]::FromBase64String($vanceProviderKeys[$vancePeerRef].Replace('-','+').Replace('_','/'))
                try {
                    if ([Convert]::ToBase64String($vancePeerBytes) -ceq $vanceCreateCanonical) { throw 'Airtable key material must be independent' }
                } finally { [Array]::Clear($vancePeerBytes,0,$vancePeerBytes.Length) }
            }
        } finally {
            [Array]::Clear($vanceCreateBytes,0,$vanceCreateBytes.Length)
            $vanceCreateCanonical = $null
        }
    }
    if ($vanceTodoistConfigured) {
        # Compare canonical decoded key bytes, not just reference names or
        # potentially noncanonical Base64 spellings. Only selected keys have
        # been read; never inspect disabled/unselected peer secrets.
        $vanceFailure = 'todoist-key-not-independent'
        $vanceCreateBytes = [Convert]::FromBase64String($vanceProviderKeys[$vanceTodoistEnv].Replace('-','+').Replace('_','/'))
        try {
            $vanceCreateCanonical = [Convert]::ToBase64String($vanceCreateBytes)
            foreach ($vancePeerRef in $vanceProviderKeys.Keys) {
                if ($vancePeerRef -ieq $vanceTodoistEnv) { continue }
                $vancePeerBytes = [Convert]::FromBase64String($vanceProviderKeys[$vancePeerRef].Replace('-','+').Replace('_','/'))
                try {
                    if ([Convert]::ToBase64String($vancePeerBytes) -ceq $vanceCreateCanonical) { throw 'Todoist key material must be independent' }
                } finally { [Array]::Clear($vancePeerBytes,0,$vancePeerBytes.Length) }
            }
        } finally {
            [Array]::Clear($vanceCreateBytes,0,$vanceCreateBytes.Length)
            $vanceCreateCanonical = $null
        }
    }
    if ($vanceFigmaConfigured) {
        # Compare canonical decoded key bytes, not just reference names or
        # potentially noncanonical Base64 spellings. Only selected keys have
        # been read; never inspect disabled/unselected peer secrets.
        $vanceFailure = 'figma-key-not-independent'
        $vanceCreateBytes = [Convert]::FromBase64String($vanceProviderKeys[$vanceFigmaEnv].Replace('-','+').Replace('_','/'))
        try {
            $vanceCreateCanonical = [Convert]::ToBase64String($vanceCreateBytes)
            foreach ($vancePeerRef in $vanceProviderKeys.Keys) {
                if ($vancePeerRef -ieq $vanceFigmaEnv) { continue }
                $vancePeerBytes = [Convert]::FromBase64String($vanceProviderKeys[$vancePeerRef].Replace('-','+').Replace('_','/'))
                try {
                    if ([Convert]::ToBase64String($vancePeerBytes) -ceq $vanceCreateCanonical) { throw 'Figma key material must be independent' }
                } finally { [Array]::Clear($vancePeerBytes,0,$vancePeerBytes.Length) }
            }
        } finally {
            [Array]::Clear($vanceCreateBytes,0,$vanceCreateBytes.Length)
            $vanceCreateCanonical = $null
        }
    }
    if ($vanceZoomConfigured) {
        # Compare canonical decoded key bytes, not just reference names or
        # potentially noncanonical Base64 spellings. Only selected keys have
        # been read; never inspect disabled/unselected peer secrets.
        $vanceFailure = 'zoom-key-not-independent'
        $vanceCreateBytes = [Convert]::FromBase64String($vanceProviderKeys[$vanceZoomEnv].Replace('-','+').Replace('_','/'))
        try {
            $vanceCreateCanonical = [Convert]::ToBase64String($vanceCreateBytes)
            foreach ($vancePeerRef in $vanceProviderKeys.Keys) {
                if ($vancePeerRef -ieq $vanceZoomEnv) { continue }
                $vancePeerBytes = [Convert]::FromBase64String($vanceProviderKeys[$vancePeerRef].Replace('-','+').Replace('_','/'))
                try {
                    if ([Convert]::ToBase64String($vancePeerBytes) -ceq $vanceCreateCanonical) { throw 'Zoom key material must be independent' }
                } finally { [Array]::Clear($vancePeerBytes,0,$vancePeerBytes.Length) }
            }
        } finally {
            [Array]::Clear($vanceCreateBytes,0,$vanceCreateBytes.Length)
            $vanceCreateCanonical = $null
        }
    }
    if ($vanceHubSpotConfigured) {
        # Compare canonical decoded key bytes, not just reference names or
        # potentially noncanonical Base64 spellings. Only selected keys have
        # been read; never inspect disabled/unselected peer secrets.
        $vanceFailure = 'hubspot-key-not-independent'
        $vanceCreateBytes = [Convert]::FromBase64String($vanceProviderKeys[$vanceHubSpotEnv].Replace('-','+').Replace('_','/'))
        try {
            $vanceCreateCanonical = [Convert]::ToBase64String($vanceCreateBytes)
            foreach ($vancePeerRef in $vanceProviderKeys.Keys) {
                if ($vancePeerRef -ieq $vanceHubSpotEnv) { continue }
                $vancePeerBytes = [Convert]::FromBase64String($vanceProviderKeys[$vancePeerRef].Replace('-','+').Replace('_','/'))
                try {
                    if ([Convert]::ToBase64String($vancePeerBytes) -ceq $vanceCreateCanonical) { throw 'HubSpot key material must be independent' }
                } finally { [Array]::Clear($vancePeerBytes,0,$vancePeerBytes.Length) }
            }
        } finally {
            [Array]::Clear($vanceCreateBytes,0,$vanceCreateBytes.Length)
            $vanceCreateCanonical = $null
        }
    }
    if ($vanceJiraConfigured) {
        # Compare canonical decoded key bytes, not just reference names or
        # potentially noncanonical Base64 spellings. Only selected keys have
        # been read; never inspect disabled/unselected peer secrets.
        $vanceFailure = 'jira-key-not-independent'
        $vanceCreateBytes = [Convert]::FromBase64String($vanceProviderKeys[$vanceJiraEnv].Replace('-','+').Replace('_','/'))
        try {
            $vanceCreateCanonical = [Convert]::ToBase64String($vanceCreateBytes)
            foreach ($vancePeerRef in $vanceProviderKeys.Keys) {
                if ($vancePeerRef -ieq $vanceJiraEnv) { continue }
                $vancePeerBytes = [Convert]::FromBase64String($vanceProviderKeys[$vancePeerRef].Replace('-','+').Replace('_','/'))
                try {
                    if ([Convert]::ToBase64String($vancePeerBytes) -ceq $vanceCreateCanonical) { throw 'Jira key material must be independent' }
                } finally { [Array]::Clear($vancePeerBytes,0,$vancePeerBytes.Length) }
            }
        } finally {
            [Array]::Clear($vanceCreateBytes,0,$vanceCreateBytes.Length)
            $vanceCreateCanonical = $null
        }
    }
    if ($vanceCalendlyConfigured) {
        # Compare canonical decoded key bytes, not just reference names or
        # potentially noncanonical Base64 spellings. Only selected keys have
        # been read; never inspect disabled/unselected peer secrets.
        $vanceFailure = 'calendly-key-not-independent'
        $vanceCreateBytes = [Convert]::FromBase64String($vanceProviderKeys[$vanceCalendlyEnv].Replace('-','+').Replace('_','/'))
        try {
            $vanceCreateCanonical = [Convert]::ToBase64String($vanceCreateBytes)
            foreach ($vancePeerRef in $vanceProviderKeys.Keys) {
                if ($vancePeerRef -ieq $vanceCalendlyEnv) { continue }
                $vancePeerBytes = [Convert]::FromBase64String($vanceProviderKeys[$vancePeerRef].Replace('-','+').Replace('_','/'))
                try {
                    if ([Convert]::ToBase64String($vancePeerBytes) -ceq $vanceCreateCanonical) { throw 'Calendly key material must be independent' }
                } finally { [Array]::Clear($vancePeerBytes,0,$vancePeerBytes.Length) }
            }
        } finally {
            [Array]::Clear($vanceCreateBytes,0,$vanceCreateBytes.Length)
            $vanceCreateCanonical = $null
        }
    }
    if ($vanceMiroConfigured) {
        # Compare canonical decoded key bytes, not just reference names or
        # potentially noncanonical Base64 spellings. Only selected keys have
        # been read; never inspect disabled/unselected peer secrets.
        $vanceFailure = 'miro-key-not-independent'
        $vanceCreateBytes = [Convert]::FromBase64String($vanceProviderKeys[$vanceMiroEnv].Replace('-','+').Replace('_','/'))
        try {
            $vanceCreateCanonical = [Convert]::ToBase64String($vanceCreateBytes)
            foreach ($vancePeerRef in $vanceProviderKeys.Keys) {
                if ($vancePeerRef -ieq $vanceMiroEnv) { continue }
                $vancePeerBytes = [Convert]::FromBase64String($vanceProviderKeys[$vancePeerRef].Replace('-','+').Replace('_','/'))
                try {
                    if ([Convert]::ToBase64String($vancePeerBytes) -ceq $vanceCreateCanonical) { throw 'Miro key material must be independent' }
                } finally { [Array]::Clear($vancePeerBytes,0,$vancePeerBytes.Length) }
            }
        } finally {
            [Array]::Clear($vanceCreateBytes,0,$vanceCreateBytes.Length)
            $vanceCreateCanonical = $null
        }
    }
    if ($vanceMondayConfigured) {
        # Compare canonical decoded key bytes, not just reference names or
        # potentially noncanonical Base64 spellings. Only selected keys have
        # been read; never inspect disabled/unselected peer secrets.
        $vanceFailure = 'monday-key-not-independent'
        $vanceCreateBytes = [Convert]::FromBase64String($vanceProviderKeys[$vanceMondayEnv].Replace('-','+').Replace('_','/'))
        try {
            $vanceCreateCanonical = [Convert]::ToBase64String($vanceCreateBytes)
            foreach ($vancePeerRef in $vanceProviderKeys.Keys) {
                if ($vancePeerRef -ieq $vanceMondayEnv) { continue }
                $vancePeerBytes = [Convert]::FromBase64String($vanceProviderKeys[$vancePeerRef].Replace('-','+').Replace('_','/'))
                try {
                    if ([Convert]::ToBase64String($vancePeerBytes) -ceq $vanceCreateCanonical) { throw 'Monday key material must be independent' }
                } finally { [Array]::Clear($vancePeerBytes,0,$vancePeerBytes.Length) }
            }
        } finally {
            [Array]::Clear($vanceCreateBytes,0,$vanceCreateBytes.Length)
            $vanceCreateCanonical = $null
        }
    }
    if ($vanceBoxConfigured) {
        # Compare canonical decoded key bytes, not just reference names or
        # potentially noncanonical Base64 spellings. Only selected keys have
        # been read; never inspect disabled/unselected peer secrets.
        $vanceFailure = 'box-key-not-independent'
        $vanceCreateBytes = [Convert]::FromBase64String($vanceProviderKeys[$vanceBoxEnv].Replace('-','+').Replace('_','/'))
        try {
            $vanceCreateCanonical = [Convert]::ToBase64String($vanceCreateBytes)
            foreach ($vancePeerRef in $vanceProviderKeys.Keys) {
                if ($vancePeerRef -ieq $vanceBoxEnv) { continue }
                $vancePeerBytes = [Convert]::FromBase64String($vanceProviderKeys[$vancePeerRef].Replace('-','+').Replace('_','/'))
                try {
                    if ([Convert]::ToBase64String($vancePeerBytes) -ceq $vanceCreateCanonical) { throw 'Box key material must be independent' }
                } finally { [Array]::Clear($vancePeerBytes,0,$vancePeerBytes.Length) }
            }
        } finally {
            [Array]::Clear($vanceCreateBytes,0,$vanceCreateBytes.Length)
            $vanceCreateCanonical = $null
        }
    }
    if ($vanceSentryConfigured) {
        # Compare canonical decoded key bytes, not just reference names or
        # potentially noncanonical Base64 spellings. Only selected keys have
        # been read; never inspect disabled/unselected peer secrets.
        $vanceFailure = 'sentry-key-not-independent'
        $vanceCreateBytes = [Convert]::FromBase64String($vanceProviderKeys[$vanceSentryEnv].Replace('-','+').Replace('_','/'))
        try {
            $vanceCreateCanonical = [Convert]::ToBase64String($vanceCreateBytes)
            foreach ($vancePeerRef in $vanceProviderKeys.Keys) {
                if ($vancePeerRef -ieq $vanceSentryEnv) { continue }
                $vancePeerBytes = [Convert]::FromBase64String($vanceProviderKeys[$vancePeerRef].Replace('-','+').Replace('_','/'))
                try {
                    if ([Convert]::ToBase64String($vancePeerBytes) -ceq $vanceCreateCanonical) { throw 'Sentry key material must be independent' }
                } finally { [Array]::Clear($vancePeerBytes,0,$vancePeerBytes.Length) }
            }
        } finally {
            [Array]::Clear($vanceCreateBytes,0,$vanceCreateBytes.Length)
            $vanceCreateCanonical = $null
        }
    }
    if ($vanceMastodonConfigured) {
        # Compare canonical decoded key bytes, not just reference names or
        # potentially noncanonical Base64 spellings. Only selected keys have
        # been read; never inspect disabled/unselected peer secrets.
        $vanceFailure = 'mastodon-key-not-independent'
        $vanceCreateBytes = [Convert]::FromBase64String($vanceProviderKeys[$vanceMastodonEnv].Replace('-','+').Replace('_','/'))
        try {
            $vanceCreateCanonical = [Convert]::ToBase64String($vanceCreateBytes)
            foreach ($vancePeerRef in $vanceProviderKeys.Keys) {
                if ($vancePeerRef -ieq $vanceMastodonEnv) { continue }
                $vancePeerBytes = [Convert]::FromBase64String($vanceProviderKeys[$vancePeerRef].Replace('-','+').Replace('_','/'))
                try {
                    if ([Convert]::ToBase64String($vancePeerBytes) -ceq $vanceCreateCanonical) { throw 'Mastodon key material must be independent' }
                } finally { [Array]::Clear($vancePeerBytes,0,$vancePeerBytes.Length) }
            }
        } finally {
            [Array]::Clear($vanceCreateBytes,0,$vanceCreateBytes.Length)
            $vanceCreateCanonical = $null
        }
    }
    if ($vanceVimeoConfigured) {
        # Compare canonical decoded key bytes, not just reference names or
        # potentially noncanonical Base64 spellings. Only selected keys have
        # been read; never inspect disabled/unselected peer secrets.
        $vanceFailure = 'vimeo-key-not-independent'
        $vanceCreateBytes = [Convert]::FromBase64String($vanceProviderKeys[$vanceVimeoEnv].Replace('-','+').Replace('_','/'))
        try {
            $vanceCreateCanonical = [Convert]::ToBase64String($vanceCreateBytes)
            foreach ($vancePeerRef in $vanceProviderKeys.Keys) {
                if ($vancePeerRef -ieq $vanceVimeoEnv) { continue }
                $vancePeerBytes = [Convert]::FromBase64String($vanceProviderKeys[$vancePeerRef].Replace('-','+').Replace('_','/'))
                try {
                    if ([Convert]::ToBase64String($vancePeerBytes) -ceq $vanceCreateCanonical) { throw 'Vimeo key material must be independent' }
                } finally { [Array]::Clear($vancePeerBytes,0,$vancePeerBytes.Length) }
            }
        } finally {
            [Array]::Clear($vanceCreateBytes,0,$vanceCreateBytes.Length)
            $vanceCreateCanonical = $null
        }
    }
    if ($vanceZoteroConfigured) {
        # Compare canonical decoded key bytes, not just reference names or
        # potentially noncanonical Base64 spellings. Only selected keys have
        # been read; never inspect disabled/unselected peer secrets.
        $vanceFailure = 'zotero-key-not-independent'
        $vanceCreateBytes = [Convert]::FromBase64String($vanceProviderKeys[$vanceZoteroEnv].Replace('-','+').Replace('_','/'))
        try {
            $vanceCreateCanonical = [Convert]::ToBase64String($vanceCreateBytes)
            foreach ($vancePeerRef in $vanceProviderKeys.Keys) {
                if ($vancePeerRef -ieq $vanceZoteroEnv) { continue }
                $vancePeerBytes = [Convert]::FromBase64String($vanceProviderKeys[$vancePeerRef].Replace('-','+').Replace('_','/'))
                try {
                    if ([Convert]::ToBase64String($vancePeerBytes) -ceq $vanceCreateCanonical) { throw 'Zotero key material must be independent' }
                } finally { [Array]::Clear($vancePeerBytes,0,$vancePeerBytes.Length) }
            }
        } finally {
            [Array]::Clear($vanceCreateBytes,0,$vanceCreateBytes.Length)
            $vanceCreateCanonical = $null
        }
    }
    if ($vanceSmartsheetConfigured) {
        # Compare canonical decoded key bytes, not just reference names or
        # potentially noncanonical Base64 spellings. Only selected keys have
        # been read; never inspect disabled/unselected peer secrets.
        $vanceFailure = 'smartsheet-key-not-independent'
        $vanceCreateBytes = [Convert]::FromBase64String($vanceProviderKeys[$vanceSmartsheetEnv].Replace('-','+').Replace('_','/'))
        try {
            $vanceCreateCanonical = [Convert]::ToBase64String($vanceCreateBytes)
            foreach ($vancePeerRef in $vanceProviderKeys.Keys) {
                if ($vancePeerRef -ieq $vanceSmartsheetEnv) { continue }
                $vancePeerBytes = [Convert]::FromBase64String($vanceProviderKeys[$vancePeerRef].Replace('-','+').Replace('_','/'))
                try {
                    if ([Convert]::ToBase64String($vancePeerBytes) -ceq $vanceCreateCanonical) { throw 'Smartsheet key material must be independent' }
                } finally { [Array]::Clear($vancePeerBytes,0,$vancePeerBytes.Length) }
            }
        } finally {
            [Array]::Clear($vanceCreateBytes,0,$vanceCreateBytes.Length)
            $vanceCreateCanonical = $null
        }
    }
    if ($vanceWrikeConfigured) {
        # Compare canonical decoded key bytes, not just reference names or
        # potentially noncanonical Base64 spellings. Only selected keys have
        # been read; never inspect disabled/unselected peer secrets.
        $vanceFailure = 'wrike-key-not-independent'
        $vanceCreateBytes = [Convert]::FromBase64String($vanceProviderKeys[$vanceWrikeEnv].Replace('-','+').Replace('_','/'))
        try {
            $vanceCreateCanonical = [Convert]::ToBase64String($vanceCreateBytes)
            foreach ($vancePeerRef in $vanceProviderKeys.Keys) {
                if ($vancePeerRef -ieq $vanceWrikeEnv) { continue }
                $vancePeerBytes = [Convert]::FromBase64String($vanceProviderKeys[$vancePeerRef].Replace('-','+').Replace('_','/'))
                try {
                    if ([Convert]::ToBase64String($vancePeerBytes) -ceq $vanceCreateCanonical) { throw 'Wrike key material must be independent' }
                } finally { [Array]::Clear($vancePeerBytes,0,$vancePeerBytes.Length) }
            }
        } finally {
            [Array]::Clear($vanceCreateBytes,0,$vanceCreateBytes.Length)
            $vanceCreateCanonical = $null
        }
    }
    if ($vanceListsConfigured) {
        # Compare canonical decoded key bytes, not just reference names or
        # potentially noncanonical Base64 spellings. Only selected keys have
        # been read; never inspect disabled/unselected peer secrets.
        $vanceFailure = 'microsoft-lists-key-not-independent'
        $vanceCreateBytes = [Convert]::FromBase64String($vanceProviderKeys[$vanceListsEnv].Replace('-','+').Replace('_','/'))
        try {
            $vanceCreateCanonical = [Convert]::ToBase64String($vanceCreateBytes)
            foreach ($vancePeerRef in $vanceProviderKeys.Keys) {
                if ($vancePeerRef -ieq $vanceListsEnv) { continue }
                $vancePeerBytes = [Convert]::FromBase64String($vanceProviderKeys[$vancePeerRef].Replace('-','+').Replace('_','/'))
                try {
                    if ([Convert]::ToBase64String($vancePeerBytes) -ceq $vanceCreateCanonical) { throw 'Lists key material must be independent' }
                } finally { [Array]::Clear($vancePeerBytes,0,$vancePeerBytes.Length) }
            }
        } finally {
            [Array]::Clear($vanceCreateBytes,0,$vanceCreateBytes.Length)
            $vanceCreateCanonical = $null
        }
    }
    if ($vanceShiftsConfigured) {
        # Compare canonical decoded key bytes, not just reference names or
        # potentially noncanonical Base64 spellings. Only selected keys have
        # been read; never inspect disabled/unselected peer secrets.
        $vanceFailure = 'microsoft-shifts-key-not-independent'
        $vanceCreateBytes = [Convert]::FromBase64String($vanceProviderKeys[$vanceShiftsEnv].Replace('-','+').Replace('_','/'))
        try {
            $vanceCreateCanonical = [Convert]::ToBase64String($vanceCreateBytes)
            foreach ($vancePeerRef in $vanceProviderKeys.Keys) {
                if ($vancePeerRef -ieq $vanceShiftsEnv) { continue }
                $vancePeerBytes = [Convert]::FromBase64String($vanceProviderKeys[$vancePeerRef].Replace('-','+').Replace('_','/'))
                try {
                    if ([Convert]::ToBase64String($vancePeerBytes) -ceq $vanceCreateCanonical) { throw 'Shifts key material must be independent' }
                } finally { [Array]::Clear($vancePeerBytes,0,$vancePeerBytes.Length) }
            }
        } finally {
            [Array]::Clear($vanceCreateBytes,0,$vanceCreateBytes.Length)
            $vanceCreateCanonical = $null
        }
    }
    if ($vancePlannerConfigured) {
        # Compare canonical decoded key bytes, not just reference names or
        # potentially noncanonical Base64 spellings. Only selected keys have
        # been read; never inspect disabled/unselected peer secrets.
        $vanceFailure = 'microsoft-planner-key-not-independent'
        $vanceCreateBytes = [Convert]::FromBase64String($vanceProviderKeys[$vancePlannerEnv].Replace('-','+').Replace('_','/'))
        try {
            $vanceCreateCanonical = [Convert]::ToBase64String($vanceCreateBytes)
            foreach ($vancePeerRef in $vanceProviderKeys.Keys) {
                if ($vancePeerRef -ieq $vancePlannerEnv) { continue }
                $vancePeerBytes = [Convert]::FromBase64String($vanceProviderKeys[$vancePeerRef].Replace('-','+').Replace('_','/'))
                try {
                    if ([Convert]::ToBase64String($vancePeerBytes) -ceq $vanceCreateCanonical) { throw 'Planner key material must be independent' }
                } finally { [Array]::Clear($vancePeerBytes,0,$vancePeerBytes.Length) }
            }
        } finally {
            [Array]::Clear($vanceCreateBytes,0,$vanceCreateBytes.Length)
            $vanceCreateCanonical = $null
        }
    }
    if ($vanceYouTubeConfigured) {
        # Compare canonical decoded key bytes, not just reference names or
        # potentially noncanonical Base64 spellings. Only selected keys have
        # been read; never inspect disabled/unselected peer secrets.
        $vanceFailure = 'youtube-key-not-independent'
        $vanceCreateBytes = [Convert]::FromBase64String($vanceProviderKeys[$vanceYouTubeEnv].Replace('-','+').Replace('_','/'))
        try {
            $vanceCreateCanonical = [Convert]::ToBase64String($vanceCreateBytes)
            foreach ($vancePeerRef in $vanceProviderKeys.Keys) {
                if ($vancePeerRef -ieq $vanceYouTubeEnv) { continue }
                $vancePeerBytes = [Convert]::FromBase64String($vanceProviderKeys[$vancePeerRef].Replace('-','+').Replace('_','/'))
                try {
                    if ([Convert]::ToBase64String($vancePeerBytes) -ceq $vanceCreateCanonical) { throw 'YouTube key material must be independent' }
                } finally { [Array]::Clear($vancePeerBytes,0,$vancePeerBytes.Length) }
            }
        } finally {
            [Array]::Clear($vanceCreateBytes,0,$vanceCreateBytes.Length)
            $vanceCreateCanonical = $null
        }
    }
    if ($vanceSearchConsoleConfigured) {
        # Compare canonical decoded key bytes, not just reference names or
        # potentially noncanonical Base64 spellings. Only selected keys have
        # been read; never inspect disabled/unselected peer secrets.
        $vanceFailure = 'google_search_console-key-not-independent'
        $vanceCreateBytes = [Convert]::FromBase64String($vanceProviderKeys[$vanceSearchConsoleEnv].Replace('-','+').Replace('_','/'))
        try {
            $vanceCreateCanonical = [Convert]::ToBase64String($vanceCreateBytes)
            foreach ($vancePeerRef in $vanceProviderKeys.Keys) {
                if ($vancePeerRef -ieq $vanceSearchConsoleEnv) { continue }
                $vancePeerBytes = [Convert]::FromBase64String($vanceProviderKeys[$vancePeerRef].Replace('-','+').Replace('_','/'))
                try {
                    if ([Convert]::ToBase64String($vancePeerBytes) -ceq $vanceCreateCanonical) { throw 'SearchConsole key material must be independent' }
                } finally { [Array]::Clear($vancePeerBytes,0,$vancePeerBytes.Length) }
            }
        } finally {
            [Array]::Clear($vanceCreateBytes,0,$vanceCreateBytes.Length)
            $vanceCreateCanonical = $null
        }
    }
    if ($vanceAnalyticsConfigured) {
        # Compare canonical decoded key bytes, not just reference names or
        # potentially noncanonical Base64 spellings. Only selected keys have
        # been read; never inspect disabled/unselected peer secrets.
        $vanceFailure = 'google_analytics-key-not-independent'
        $vanceCreateBytes = [Convert]::FromBase64String($vanceProviderKeys[$vanceAnalyticsEnv].Replace('-','+').Replace('_','/'))
        try {
            $vanceCreateCanonical = [Convert]::ToBase64String($vanceCreateBytes)
            foreach ($vancePeerRef in $vanceProviderKeys.Keys) {
                if ($vancePeerRef -ieq $vanceAnalyticsEnv) { continue }
                $vancePeerBytes = [Convert]::FromBase64String($vanceProviderKeys[$vancePeerRef].Replace('-','+').Replace('_','/'))
                try {
                    if ([Convert]::ToBase64String($vancePeerBytes) -ceq $vanceCreateCanonical) { throw 'Analytics key material must be independent' }
                } finally { [Array]::Clear($vancePeerBytes,0,$vancePeerBytes.Length) }
            }
        } finally {
            [Array]::Clear($vanceCreateBytes,0,$vanceCreateBytes.Length)
            $vanceCreateCanonical = $null
        }
    }
    if ($vanceConfluenceConfigured) {
        # Compare canonical decoded key bytes, not just reference names or
        # potentially noncanonical Base64 spellings. Only selected keys have
        # been read; never inspect disabled/unselected peer secrets.
        $vanceFailure = 'confluence-key-not-independent'
        $vanceCreateBytes = [Convert]::FromBase64String($vanceProviderKeys[$vanceConfluenceEnv].Replace('-','+').Replace('_','/'))
        try {
            $vanceCreateCanonical = [Convert]::ToBase64String($vanceCreateBytes)
            foreach ($vancePeerRef in $vanceProviderKeys.Keys) {
                if ($vancePeerRef -ieq $vanceConfluenceEnv) { continue }
                $vancePeerBytes = [Convert]::FromBase64String($vanceProviderKeys[$vancePeerRef].Replace('-','+').Replace('_','/'))
                try {
                    if ([Convert]::ToBase64String($vancePeerBytes) -ceq $vanceCreateCanonical) { throw 'Confluence key material must be independent' }
                } finally { [Array]::Clear($vancePeerBytes,0,$vancePeerBytes.Length) }
            }
        } finally {
            [Array]::Clear($vanceCreateBytes,0,$vanceCreateBytes.Length)
            $vanceCreateCanonical = $null
        }
    }
    if ($vanceTodoCreateConfigured) {
        # Compare canonical decoded key bytes, not just reference names or
        # potentially noncanonical Base64 spellings. Only selected keys have
        # been read; never inspect disabled/unselected peer secrets.
        $vanceFailure = 'microsoft-todo-create-key-not-independent'
        $vanceCreateBytes = [Convert]::FromBase64String($vanceProviderKeys[$vanceTodoCreateEnv].Replace('-','+').Replace('_','/'))
        try {
            $vanceCreateCanonical = [Convert]::ToBase64String($vanceCreateBytes)
            foreach ($vancePeerRef in $vanceProviderKeys.Keys) {
                if ($vancePeerRef -ieq $vanceTodoCreateEnv) { continue }
                $vancePeerBytes = [Convert]::FromBase64String($vanceProviderKeys[$vancePeerRef].Replace('-','+').Replace('_','/'))
                try {
                    if ([Convert]::ToBase64String($vancePeerBytes) -ceq $vanceCreateCanonical) { throw 'To Do create key material must be independent' }
                } finally { [Array]::Clear($vancePeerBytes,0,$vancePeerBytes.Length) }
            }
        } finally {
            [Array]::Clear($vanceCreateBytes,0,$vanceCreateBytes.Length)
            $vanceCreateCanonical = $null
        }
    }
    $vanceFailure = 'owner-studio-launch-failed'
    $vanceStart = [Diagnostics.ProcessStartInfo]::new($vancePython)
    $vanceStart.UseShellExecute = $false
    $vanceStart.CreateNoWindow = $true
    $vanceStart.WorkingDirectory = $vanceRepo
    $vanceArguments = @('ops/run_shared_voice_studio.py','--owner-config',$vanceConfigPath,
        '--owner-account',$Account,'--owner-local-review','--minutes',[string]$Minutes,
        '--threads',[string]$Threads,'--context-size',[string]$ContextSize,'--device',$Device)
    if ($ReportFile) { $vanceArguments += @('--report-file',$ReportFile) }
    if ($UrlFile) { $vanceArguments += @('--url-file',$UrlFile) }
    if ($StopFile) { $vanceArguments += @('--stop-file',$StopFile) }
    if ($OpenBrowser) { $vanceArguments += '--open-browser' }
    if ($ReconnectGoogle) { $vanceArguments += '--reconnect-google' }
    if ($Offline) { $vanceArguments += '--owner-offline' }
    if ($RecognitionReview) { $vanceArguments += '--asr-final-review' }
    if ($QuantizeSpeech) { $vanceArguments += '--quantize-speech' }
    if ($WarmModel) { $vanceArguments += '--warm-model' }
    if ($PreferWarmModel) { $vanceArguments += '--prefer-warm-model' }
    foreach ($vanceArgument in $vanceArguments) { $vanceStart.ArgumentList.Add($vanceArgument) }
    # The supervisor itself receives only the OS environment and the exact
    # selected encryption keys. It will narrow these further for its children.
    # No inherited OAuth credentials, provider tokens, carrier or model keys.
    $vanceStart.Environment.Clear()
    foreach ($vanceName in @('SystemRoot','WINDIR','SYSTEMDRIVE','PATH','TEMP','TMP','USERPROFILE','LOCALAPPDATA','APPDATA','COMSPEC','HOMEDRIVE','HOMEPATH','PROGRAMFILES','PROGRAMFILES(X86)','PROGRAMDATA','PATHEXT')) {
        $vanceValue = [Environment]::GetEnvironmentVariable($vanceName,'Process')
        if ($vanceValue) { $vanceStart.Environment[$vanceName] = $vanceValue }
    }
    $vanceStart.Environment['PYTHONNOUSERSITE'] = '1'
    foreach ($vanceRef in $vanceProviderKeys.Keys) { $vanceStart.Environment[$vanceRef] = $vanceProviderKeys[$vanceRef] }
    $vanceProcess = [Diagnostics.Process]::Start($vanceStart)
    $vanceProcess.WaitForExit()
    $vanceExitCode = $vanceProcess.ExitCode
} catch {
    [Console]::Error.WriteLine('vance-owner-studio: ' + $vanceFailure)
} finally {
    if ($vanceProcess) {
        if (-not $vanceProcess.HasExited) { $vanceProcess.Kill($true) }
        $vanceProcess.Dispose()
    }
    if ($vanceStart) { foreach ($vanceRef in $vanceProviderKeys.Keys) { [void]$vanceStart.Environment.Remove($vanceRef) } }
    $vanceProviderKeys.Clear()
    if ($vanceKeyBytes) { [Array]::Clear($vanceKeyBytes, 0, $vanceKeyBytes.Length) }
    $vanceKey = $null
}
exit $vanceExitCode
