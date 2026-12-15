param([int]$ProcessId, [string]$CaptureDirectory)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, System.Drawing
Add-Type @'
using System;
using System.Runtime.InteropServices;
public class WindowCapture {
    [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern IntPtr FindWindowEx(IntPtr parent, IntPtr previous, string cls, string title);
    [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr handle, out uint pid);
    [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr window, IntPtr dc, uint flags);
    [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr window, out Rect rect);
    [DllImport("user32.dll")] public static extern bool PostMessage(IntPtr window, uint message, IntPtr w, IntPtr l);
    [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
    public static IntPtr FindHistory(IntPtr previous, string title) { return FindWindowEx(IntPtr.Zero, previous, null, title); }
    public struct Rect { public int left, top, right, bottom; }
}
'@
[void][WindowCapture]::SetProcessDPIAware()
function Save-Window([IntPtr]$Handle, [string]$Name) {
    if (!$CaptureDirectory) { return }
    [void][IO.Directory]::CreateDirectory($CaptureDirectory)
    $rect = New-Object WindowCapture+Rect
    [void][WindowCapture]::GetWindowRect($Handle, [ref]$rect)
    $bitmap = New-Object Drawing.Bitmap ($rect.right - $rect.left), ($rect.bottom - $rect.top)
    $graphics = [Drawing.Graphics]::FromImage($bitmap)
    $dc = $graphics.GetHdc()
    try {
        if (![WindowCapture]::PrintWindow($Handle, $dc, 2)) { throw 'Window capture failed' }
    } finally { $graphics.ReleaseHdc($dc); $graphics.Dispose() }
    try { $bitmap.Save((Join-Path $CaptureDirectory $Name), [Drawing.Imaging.ImageFormat]::Png) }
    finally { $bitmap.Dispose() }
}
$process = Get-Process -Id $ProcessId
$handle = $process.MainWindowHandle
if (!$handle) { throw 'Missing native dashboard window' }
$dashboard = [Windows.Automation.AutomationElement]::FromHandle($handle)
Save-Window $handle 'dashboard.png'
$name = [Windows.Automation.AutomationElement]::NameProperty
$condition = New-Object Windows.Automation.PropertyCondition $name, 'History and alerts'
$button = $dashboard.FindFirst([Windows.Automation.TreeScope]::Descendants, $condition)
if (!$button) { throw 'Missing History and alerts button' }
$button.GetCurrentPattern([Windows.Automation.InvokePattern]::Pattern).Invoke()
$title = 'SystemScope ' + [char]0xB7 + ' History and alerts'
$deadline = [DateTime]::UtcNow.AddSeconds(12)
do {
    Start-Sleep -Milliseconds 250
    $historyHandle = [IntPtr]::Zero
    do {
        $historyHandle = [WindowCapture]::FindHistory($historyHandle, $title)
        [uint32]$ownerPid = 0
        if ($historyHandle -ne [IntPtr]::Zero) {
            [void][WindowCapture]::GetWindowThreadProcessId($historyHandle, [ref]$ownerPid)
        }
    } while ($historyHandle -ne [IntPtr]::Zero -and $ownerPid -ne $ProcessId)
} until ($historyHandle -ne [IntPtr]::Zero -or [DateTime]::UtcNow -gt $deadline)
if ($historyHandle -eq [IntPtr]::Zero) { throw 'Missing native history window' }
Start-Sleep -Milliseconds 500
Save-Window $historyHandle 'history.png'
[void][WindowCapture]::PostMessage($historyHandle, 0x10, 0, 0)
[void][WindowCapture]::PostMessage($handle, 0x10, 0, 0)

