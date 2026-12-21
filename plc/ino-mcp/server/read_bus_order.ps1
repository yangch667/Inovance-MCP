param(
    [int]$ProcId = 0,
    [string]$Master = 'ETHERCAT',
    [switch]$Raw,
    [switch]$Diag
)
$ErrorActionPreference = 'Stop'
# stdout must be UTF-8: PowerShell on zh-CN defaults to GBK, which mangles Chinese device names.
try { [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false) } catch { }
try { $OutputEncoding = [Console]::OutputEncoding } catch { }

Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes
$AE = [System.Windows.Automation.AutomationElement]
$TS = [System.Windows.Automation.TreeScope]

function Fail($msg) {
    $o = [ordered]@{ ok = $false; error = $msg }
    Write-Output ($o | ConvertTo-Json -Compress -Depth 5)
    exit 1
}

if ($ProcId -le 0) {
    $p = Get-Process InoProShop -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $p) { Fail 'InoProShop not running' }
    $ProcId = $p.Id
}

$cond = New-Object System.Windows.Automation.PropertyCondition($AE::ProcessIdProperty, $ProcId)
$wins = $AE::RootElement.FindAll($TS::Children, $cond)
if ($wins.Count -eq 0) { Fail 'no top-level window for pid' }

$treeCond = New-Object System.Windows.Automation.PropertyCondition($AE::AutomationIdProperty, '_treeTableView')
$tree = $null
foreach ($w in $wins) {
    try { $tree = $w.FindFirst($TS::Descendants, $treeCond) } catch { $tree = $null }
    if ($tree) { break }
}
if (-not $tree) { Fail 'device tree (_treeTableView) not found - project open?' }

$lines = New-Object System.Collections.ArrayList
function Walk($el, $depth) {
    if ($depth -gt 6) { return }
    $kids = $el.FindAll($TS::Children, [System.Windows.Automation.Condition]::TrueCondition)
    foreach ($k in $kids) {
        $n = $k.Current.Name
        if ($n) {
            [void]$lines.Add((New-Object PSObject -Property @{ d = $depth; n = $n.Trim() }))
            Walk $k ($depth + 1)
        }
    }
}
Walk $tree 0

if ($Raw) {
    foreach ($l in $lines) { "{0}`t{1}" -f $l.d, $l.n }
    exit 0
}

# Master node: name == Master, or starts with "Master ("; take the shallowest one
# (the plain "ETHERCAT" task node also exists, deeper, under task configuration).
$hits = @()
for ($i = 0; $i -lt $lines.Count; $i++) {
    $n = $lines[$i].n
    if (($n -eq $Master) -or ($n.StartsWith($Master + ' ('))) {
        $hits += [pscustomobject]@{ idx = $i; d = $lines[$i].d; n = $n }
    }
}
if ($Diag) {
    Write-Host ("DIAG lines=" + $lines.Count + " master=" + $Master)
    foreach ($h in $hits) { Write-Host ("DIAG hit idx={0} d={1} n={2}" -f $h.idx, $h.d, $h.n) }
}
if ($hits.Count -eq 0) {
    $o = [ordered]@{ ok = $false; error = "master '$Master' not found in device tree"; nodes = @($lines | ForEach-Object { "$($_.d)|$($_.n)" }) }
    Write-Output ($o | ConvertTo-Json -Compress -Depth 5)
    exit 1
}
$best = $hits | Sort-Object d, idx | Select-Object -First 1
$depthMaster = [int]$best.d
$devices = New-Object System.Collections.ArrayList
for ($i = $best.idx + 1; $i -lt $lines.Count; $i++) {
    if ($lines[$i].d -le $depthMaster) { break }
    if ($lines[$i].d -eq ($depthMaster + 1)) {
        # strip the trailing " (device type)" the IDE appends
        $nm = $lines[$i].n -replace '\s*\([^()]*\)\s*$', ''
        [void]$devices.Add($nm)
    }
}

$obj = [ordered]@{
    ok      = $true
    pid     = $ProcId
    master  = $best.n
    devices = @($devices)
    count   = $devices.Count
}
Write-Output ($obj | ConvertTo-Json -Compress -Depth 5)
