#Requires -Version 7.2
<#
Read-only local Windows audio check. Reports the default multimedia output
and only the selected browser's sessions on that output. This cannot prove
audibility or determine a browser's manually routed alternate output.
No microphone, recording, network, settings modification or process launch.
#>
[CmdletBinding()]
param(
    [ValidateSet('Chrome','Edge','Opera','Firefox')] [string]$Browser = 'Chrome',
    [switch]$Json,
    [switch]$Window
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
if (-not $IsWindows) { throw 'Windows required' }
if ($Json -and $Window) { throw 'Choose JSON or the local window, not both.' }

$vanceCheckSource = @'
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Runtime.InteropServices;

[ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")] class AudioEnumerator {}
[ComImport, Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IDeviceEnumerator {
    [PreserveSig] int EnumAudioEndpoints(int flow, int mask, out IntPtr collection);
    [PreserveSig] int GetDefaultAudioEndpoint(int flow, int role, out IDevice device);
}
[ComImport, Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IDevice { [PreserveSig] int Activate(ref Guid id, int context, IntPtr args, [MarshalAs(UnmanagedType.IUnknown)] out object obj); }
[ComImport, Guid("5CDF2C82-841E-4546-9722-0CF74078229A"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IEndpointVolume {
    [PreserveSig] int RegisterReserved(IntPtr p); [PreserveSig] int UnregisterReserved(IntPtr p);
    [PreserveSig] int CountReserved(out uint c);
    [PreserveSig] int Reserved1(float x, Guid e); [PreserveSig] int Reserved2(float x, Guid e);
    [PreserveSig] int Reserved3(out float x); [PreserveSig] int GetMasterVolumeLevelScalar(out float x);
    [PreserveSig] int Reserved4(uint c,float x, Guid e); [PreserveSig] int Reserved5(uint c,float x,Guid e);
    [PreserveSig] int Reserved6(uint c,out float x); [PreserveSig] int Reserved7(uint c,out float x);
    [PreserveSig] int Reserved8([MarshalAs(UnmanagedType.Bool)] bool x,Guid e);
    [PreserveSig] int GetMute([MarshalAs(UnmanagedType.Bool)] out bool value);
}
[ComImport, Guid("77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface ISessionManager {
    [PreserveSig] int Reserved1(ref Guid g,uint flags,out IntPtr p);
    [PreserveSig] int Reserved2(ref Guid g,uint flags,out IntPtr p);
    [PreserveSig] int GetSessionEnumerator(out ISessionEnumerator sessions);
}
[ComImport, Guid("E2F5BB11-0570-40CA-ACDD-3AA01277DEE8"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface ISessionEnumerator {
    [PreserveSig] int GetCount(out int count); [PreserveSig] int GetSession(int index, out ISessionControl control);
}
[ComImport, Guid("F4B1A599-7266-4319-A8CA-E70ACB11E8CD"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface ISessionControl {
    [PreserveSig] int GetState(out int state);
    [PreserveSig] int Reserved1(out IntPtr n); [PreserveSig] int Reserved2(IntPtr n,Guid g);
    [PreserveSig] int Reserved3(out IntPtr p); [PreserveSig] int Reserved4(IntPtr p,Guid g);
    [PreserveSig] int Reserved5(out Guid g); [PreserveSig] int Reserved6(ref Guid g,Guid e);
    [PreserveSig] int Reserved7(IntPtr x); [PreserveSig] int Reserved8(IntPtr x);
    [PreserveSig] int Reserved9(out IntPtr n); [PreserveSig] int Reserved10(out IntPtr n);
    [PreserveSig] int GetProcessId(out uint pid);
}
[ComImport, Guid("87CE5498-68D6-44E5-9215-6DA47EF883D8"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface ISessionVolume {
    [PreserveSig] int Reserved1(float v,ref Guid g); [PreserveSig] int GetMasterVolume(out float volume);
    [PreserveSig] int Reserved2([MarshalAs(UnmanagedType.Bool)] bool x,ref Guid g);
    [PreserveSig] int GetMute([MarshalAs(UnmanagedType.Bool)] out bool muted);
}
public sealed class BrowserSoundSession { public string state {get;set;} public int volume_percent {get;set;} public bool muted {get;set;} }
public sealed class SoundOutput { public bool available {get;set;} public int volume_percent {get;set;} public bool muted {get;set;} public bool sessions_available {get;set;} public List<BrowserSoundSession> sessions {get;set;} = new List<BrowserSoundSession>(); }
public static class VanceAudioReadOnly {
    private static bool Ok(int hr) { return hr >= 0; }
    private static int Percent(float value) { return Math.Max(0,Math.Min(100,(int)Math.Round(value*100))); }
    private static void Release(object value) { if(value!=null && Marshal.IsComObject(value)) Marshal.ReleaseComObject(value); }
    public static SoundOutput Read(string browser) {
        SoundOutput report = new SoundOutput(); IDeviceEnumerator enumerator = null; IDevice device = null; object ep = null, mgr = null; ISessionEnumerator sessions = null;
        try {
            enumerator = (IDeviceEnumerator)new AudioEnumerator();
            if(!Ok(enumerator.GetDefaultAudioEndpoint(0,1,out device)) || device==null) return report;
            Guid endpointGuid=typeof(IEndpointVolume).GUID;
            if(!Ok(device.Activate(ref endpointGuid,23,IntPtr.Zero,out ep))) return report;
            IEndpointVolume volume=(IEndpointVolume)ep; float master; bool muted;
            if(!Ok(volume.GetMasterVolumeLevelScalar(out master)) || !Ok(volume.GetMute(out muted))) return report;
            report.available=true; report.volume_percent=Percent(master); report.muted=muted;
            Guid sessionGuid=typeof(ISessionManager).GUID;
            if(!Ok(device.Activate(ref sessionGuid,23,IntPtr.Zero,out mgr))) return report;
            if(!Ok(((ISessionManager)mgr).GetSessionEnumerator(out sessions)) || sessions==null) return report;
            int count; if(!Ok(sessions.GetCount(out count)) || count<0 || count>512) return report;
            report.sessions_available=true;
            for(int j=0;j<count;j++) {
                ISessionControl control=null;
                try {
                    if(!Ok(sessions.GetSession(j,out control)) || control==null) continue;
                    uint pid; int state; if(!Ok(control.GetProcessId(out pid)) || pid==0 || !Ok(control.GetState(out state)) || state<0 || state>1) continue;
                    string name; try {using(Process p=Process.GetProcessById((int)pid)) name=p.ProcessName;} catch {continue;}
                    if(!String.Equals(name,browser,StringComparison.OrdinalIgnoreCase)) continue;
                    ISessionVolume sessionVolume=(ISessionVolume)control; float level; bool mute;
                    if(!Ok(sessionVolume.GetMasterVolume(out level)) || !Ok(sessionVolume.GetMute(out mute))) { report.sessions_available=false; continue; }
                    report.sessions.Add(new BrowserSoundSession{state=state==1?"active":"inactive",volume_percent=Percent(level),muted=mute});
                } catch {report.sessions_available=false;} finally {Release(control);}
            }
        } catch { /* no process/device details or exception strings in report */ }
        finally {Release(sessions);Release(mgr);Release(ep);Release(device);Release(enumerator);}
        return report;
    }
}
'@
if (-not ('VanceAudioReadOnly' -as [type])) { Add-Type -TypeDefinition $vanceCheckSource }
$vanceProcess = @{Chrome='chrome';Edge='msedge';Opera='opera';Firefox='firefox'}[$Browser]
$vanceOutput = [VanceAudioReadOnly]::Read($vanceProcess)
$vanceSessions = @($vanceOutput.sessions)
$vanceStatus = if (-not $vanceOutput.available) { 'default-output-unavailable' }
elseif ($vanceOutput.muted -or $vanceOutput.volume_percent -eq 0) { 'default-output-muted-or-zero' }
elseif (-not $vanceOutput.sessions_available) { 'browser-mixer-unavailable' }
elseif ($vanceSessions.Count -eq 0) { 'no-browser-session-on-default-output' }
elseif (@($vanceSessions | Where-Object { $_.muted -or $_.volume_percent -eq 0 }).Count -gt 0) { 'browser-session-muted-or-zero' }
else { 'no-mute-detected-on-default-output' }
$vanceReport = [ordered]@{version='vance-windows-audio-check-v1';browser=$Browser;status=$vanceStatus;default_output_available=$vanceOutput.available;default_output_volume_percent=if ($vanceOutput.available) {$vanceOutput.volume_percent} else {$null};default_output_muted=if ($vanceOutput.available) {$vanceOutput.muted} else {$null};browser_sessions_available=$vanceOutput.sessions_available;browser_sessions=$vanceSessions;hearing_verified=$false;settings_changed=$false}
if ($Json) { $vanceReport | ConvertTo-Json -Depth 5; return }
$vanceLines = [System.Collections.Generic.List[string]]::new()
$vanceLines.Add('VANCE sound check — read-only')
$vanceLines.Add('')
if ($vanceOutput.available) { $vanceLines.Add("Default Windows output: $($vanceOutput.volume_percent)% · $(if ($vanceOutput.muted) {'muted'} else {'not muted'})") }
else { $vanceLines.Add('Default Windows output: could not inspect') }
if ($vanceSessions.Count -gt 0) {
    $vanceLines.Add("$Browser on the default output:")
    foreach ($vanceItem in $vanceSessions) { $vanceLines.Add("  $($vanceItem.state) · $($vanceItem.volume_percent)% · $(if ($vanceItem.muted) {'muted'} else {'not muted'})") }
} else { $vanceLines.Add("No $Browser audio session found on that output. Play a test sound and run the check again.") }
if (-not $vanceOutput.sessions_available) { $vanceLines.Add('Browser mixer inspection was incomplete.') }
$vanceLines.Add('')
$vanceLines.Add("If you hear nothing: Windows Settings > System > Sound > Volume mixer > Apps > $Browser. Check mute, app volume, and output device. Also check browser tab/site mute.")
$vanceLines.Add('This cannot confirm what you hear. No settings were changed.')
$vanceMessage = $vanceLines -join [Environment]::NewLine
if ($Window) { Add-Type -AssemblyName System.Windows.Forms; [void][System.Windows.Forms.MessageBox]::Show($vanceMessage,'VANCE · Sound check',[System.Windows.Forms.MessageBoxButtons]::OK,[System.Windows.Forms.MessageBoxIcon]::Information) }
else { $vanceMessage }
