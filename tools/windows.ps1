param([string]$Stage, [string]$Out, [string]$Version)
$ErrorActionPreference = 'Stop'
$Recipe = Join-Path $Stage 'internal.iss'
@"
[Setup]
AppId=DownfynInternal
AppName=Downfyn
AppVersion=$Version
VersionInfoVersion=$Version.0
SetupIconFile=runtime\Downfyn.ico
CloseApplications=yes
RestartApplications=no
DefaultDirName={localappdata}\Programs\Downfyn
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
OutputDir=$([System.IO.Path]::GetDirectoryName($Out))
OutputBaseFilename=$([System.IO.Path]::GetFileNameWithoutExtension($Out))
UninstallDisplayIcon={app}\Downfyn.ico
[Files]
Source: "runtime\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
[Icons]
Name: "{autoprograms}\Downfyn"; Filename: "{app}\Downfyn.exe"; IconFilename: "{app}\Downfyn.ico"
"@ | Set-Content -Encoding utf8 $Recipe
$Cert = New-SelfSignedCertificate -Subject 'CN=Downfyn internal test' -Type CodeSigningCert -CertStoreLocation Cert:\CurrentUser\My -KeyExportPolicy NonExportable
try {
    function Set-TestSignature([string]$File) {
        $Result = Set-AuthenticodeSignature -FilePath $File -Certificate $Cert -HashAlgorithm SHA256
        if ($Result.SignerCertificate.Thumbprint -ne $Cert.Thumbprint) { throw 'Missing internal signature' }
    }
    $Runtime = Join-Path $Stage 'runtime'
    Set-TestSignature (Join-Path $Runtime 'aria2c.exe')
    Set-TestSignature (Join-Path $Runtime 'Downfyn.exe')
    $Helper = (Get-FileHash (Join-Path $Runtime 'aria2c.exe')).Hash
    $Roots = (Get-FileHash (Join-Path $Runtime 'roots.crt')).Hash
    [System.IO.File]::WriteAllText((Join-Path $Runtime 'runtime.sha256'), ($Helper + $Roots).ToLowerInvariant())
    $Compiler = Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6\ISCC.exe'
    if (-not (Test-Path -LiteralPath $Compiler)) { $Compiler = 'ISCC.exe' }
    & $Compiler $Recipe
    if ($LASTEXITCODE -ne 0) { throw 'Inno Setup failed' }
    Set-TestSignature $Out
} finally {
    Remove-Item -LiteralPath $Cert.PSPath -DeleteKey
}
