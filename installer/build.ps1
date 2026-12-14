#Requires -Version 5.1
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Package,
    [Parameter(Mandatory = $true)][string]$Output,
    [ValidatePattern('\A[1-9][0-9]{0,4}(?:\.(?:0|[1-9][0-9]{0,4})){1,2}\z')]
    [string]$Version = '1.0',
    [switch]$TestHarness
)

$ErrorActionPreference = 'Stop'
$compiler = Join-Path $env:SystemRoot 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$icon = Join-Path $PSScriptRoot '..\source\pero.ico'
$source = (Get-Item -LiteralPath $Package).FullName
$destination = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Output)
if ([IO.Path]::GetExtension($destination) -ine '.exe' -or $source -ieq $destination) {
    throw 'Select an EXE output file separate from the ZIP.'
}
if ($Version.Split('.') | Where-Object { [int]$_ -gt 65534 }) {
    throw 'Invalid version.'
}
$binaryVersion = (($Version.Split('.') + @('0', '0'))[0..3] -join '.')
$parent = [IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($destination))
$generated = Join-Path $parent.FullName ('build-' + [Guid]::NewGuid().ToString('N') + '.cs')
Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem
$packageFile = [IO.File]::OpenRead($source)
try {
    $packageSize = $packageFile.Length
    $checksum = (Get-FileHash -InputStream $packageFile -Algorithm SHA256).Hash
    $packageFile.Position = 0
    $archive = [IO.Compression.ZipArchive]::new($packageFile, [IO.Compression.ZipArchiveMode]::Read)
    try {
        $expanded = [int64]0
        $count = $archive.Entries.Count
        foreach ($entry in $archive.Entries) {
            if (!$entry.FullName.StartsWith('Pero-Arctic/', [StringComparison]::Ordinal)) {
                throw 'Expected a ZIP rooted at Pero-Arctic/.'
            }
            $expanded += $entry.Length
        }
        foreach ($required in 'Pero-Arctic/Pero-Rust.exe','Pero-Arctic/_internal/static/index.html') {
            if (!$archive.GetEntry($required)) { throw "Missing $required" }
        }
        $info = $archive.GetEntry('Pero-Arctic/_internal/version_info.txt')
        if (!$info -or $info.Length -gt 16384) { throw 'Missing or invalid package version.' }
        $reader = [IO.StreamReader]::new($info.Open())
        try { $metadata = $reader.ReadToEnd() } finally { $reader.Dispose() }
        foreach ($key in 'FileVersion','ProductVersion') {
            if (!$metadata.Contains("StringStruct('$key', '$Version')")) {
                throw 'The packaged app version does not match the setup version.'
            }
        }
        if ($count -gt 25000 -or $expanded -gt 2GB -or $packageSize -gt 1GB) {
            throw 'Unexpected release size.'
        }
    } finally { $archive.Dispose() }
} finally { $packageFile.Dispose() }

try {
    [IO.File]::WriteAllText($generated, @"
using System.Reflection;
[assembly: AssemblyVersion("$binaryVersion")]
[assembly: AssemblyFileVersion("$Version")]
[assembly: AssemblyInformationalVersion("$Version")]
namespace ArcticSetup {
    internal static class Release {
        internal const string Version = "$Version";
        internal const string Sha256 = "$checksum";
        internal const long DownloadBytes = $($packageSize)L;
        internal const long InstalledBytes = $($expanded)L;
        internal const int EntryCount = $count;
    }
}
"@, [Text.Encoding]::ASCII)
    $arguments = @(
        '/nologo', '/noconfig', '/target:winexe', '/platform:x64', '/optimize+',
        '/codepage:65001', '/warn:4', '/warnaserror+', '/debug-',
        "/out:$destination", "/win32icon:$icon", "/win32manifest:$PSScriptRoot\setup.manifest",
        '/reference:System.dll', '/reference:System.Core.dll',
        '/reference:System.Drawing.dll', '/reference:System.Windows.Forms.dll',
        '/reference:System.Net.Http.dll', '/reference:System.IO.Compression.dll',
        "$PSScriptRoot\Shortcut.cs", "$PSScriptRoot\Language.cs",
        $generated, "$PSScriptRoot\Program.cs", "$PSScriptRoot\Window.cs",
        "$PSScriptRoot\Package.cs", "$PSScriptRoot\Deployment.cs"
    )
    if ($TestHarness) {
        $arguments += '/define:OFFLINE_TEST'
        $arguments += '/main:ArcticSetup.InstallerTests'
        $arguments += "$PSScriptRoot\tests\InstallerTests.cs"
    }
    & $compiler @arguments
    if ($LASTEXITCODE -ne 0) { throw 'The Windows setup build failed.' }
    [pscustomobject]@{
        Output = $destination
        Size = (Get-Item -LiteralPath $destination).Length
        Version = $Version
        PackageSha256 = $checksum
        PackageBytes = $packageSize
        InstalledBytes = $expanded
        Entries = $count
    }
} finally {
    if ([IO.File]::Exists($generated)) { [IO.File]::Delete($generated) }
}
