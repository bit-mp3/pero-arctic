#Requires -Version 5.1
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Package,
    [Parameter(Mandatory = $true)][string]$OutputDirectory,
    [string]$Version = '1.0'
)

$ErrorActionPreference = 'Stop'
$source = (Get-Item -LiteralPath $Package).FullName
$output = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutputDirectory)
if (Test-Path -LiteralPath $output) { throw 'Select a new test directory.' }
[void][IO.Directory]::CreateDirectory($output)
$setup = Join-Path $output 'Pero-Arctic-Setup.exe'
$harness = Join-Path $output 'Check.exe'
$preview = Join-Path $output 'preview'
$build = Join-Path $PSScriptRoot '..\build.ps1'

function Invoke-OfflineCheck {
    param([string]$Archive, [string]$Report, [string]$Result, [int]$ExitCode)
    $arguments = @('--verify-only', ('"' + $Archive + '"'), ('"' + $Report + '"'))
    $action = Start-Process -FilePath $setup -ArgumentList $arguments -WindowStyle Hidden -Wait -PassThru
    if ($action.ExitCode -ne $ExitCode) { throw "Unexpected exit code $($action.ExitCode) for $Report" }
    $json = Get-Content -LiteralPath $Report -Raw | ConvertFrom-Json
    if ($json.version -cne $Version -or !$json.offline -or $json.result -ne $Result -or $json.success -ne ($ExitCode -eq 0)) {
        throw "Unexpected verification result in $Report"
    }
    if ($json.sha256 -ne (Get-FileHash -LiteralPath $Archive -Algorithm SHA256).Hash) {
        throw "Unexpected checksum in $Report"
    }
    if (($ExitCode -eq 0) -ne ($json.files -gt 0)) { throw "Unexpected file count in $Report" }
}

& $build -Package $source -Output $setup -Version $Version
$metadata = (Get-Item -LiteralPath $setup).VersionInfo
if ($metadata.ProductVersion -cne $Version -or $metadata.FileVersion -cne $Version) {
    throw 'The setup version does not match the release.'
}
Invoke-OfflineCheck -Archive $source -Report (Join-Path $output 'verified.json') -Result 'ok' -ExitCode 0
$changed = Join-Path $output ('changed-' + [Guid]::NewGuid().ToString('N') + '.zip')
[IO.File]::Copy($source, $changed, $false)
try {
    $stream = [IO.File]::Open($changed, [IO.FileMode]::Open, [IO.FileAccess]::ReadWrite, [IO.FileShare]::None)
    try {
        $stream.Position = [long]($stream.Length / 2)
        $byte = $stream.ReadByte()
        $stream.Position--
        $stream.WriteByte($byte -bxor 1)
    } finally { $stream.Dispose() }
    Invoke-OfflineCheck -Archive $changed -Report (Join-Path $output 'rejected.json') -Result 'hash_or_size_mismatch' -ExitCode 1
} finally {
    # Never modify the supplied archive. Only this test's newly created copy.
    [IO.File]::Delete($changed)
}

& $build -Package $source -Output $harness -Version $Version -TestHarness | Out-Null
$arguments = @(('"' + $preview + '"'), ('"' + $source + '"'))
$action = Start-Process -FilePath $harness -ArgumentList $arguments -WindowStyle Hidden -Wait -PassThru
$summary = Get-Content -LiteralPath (Join-Path $preview 'result.txt') -Raw
if ($action.ExitCode -ne 0 -or $summary -notmatch '^PASS:') { throw $summary }
Write-Output $summary
Write-Output "PASS: accepted original ZIP, rejected same-length modified ZIP. Previews saved under $preview"
