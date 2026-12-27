# Registra o Love Your Song no menu "Abrir com" do Windows (HKCU, sem administrador):
# - aplicativo na lista "Abrir com" dos formatos de audio suportados;
# - opcao "Abrir com Love Your Song" no menu de contexto de pastas e arquivos de audio;
# - registro em "Aplicativos padrao" (o usuario pode escolher o app como padrao).
# Uso: powershell -ExecutionPolicy Bypass -File scripts\register_associations.ps1 [-Exe caminho] [-Remove]
param(
    [string]$Exe = "",
    [switch]$Remove
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot

$extensions = @(".mp3", ".flac", ".wav", ".ogg", ".opus", ".m4a", ".mp4", ".alac", ".aac", ".wma")
$appKey = "HKCU:\Software\Classes\Applications\Love Your Song.exe"
$progId = "LoveYourSong.Audio"
$progKey = "HKCU:\Software\Classes\$progId"
$capsRoot = "HKCU:\Software\LoveYourSong"
$capsKey = "$capsRoot\Capabilities"
$registeredKey = "HKCU:\Software\RegisteredApplications"
$dirKey = "HKCU:\Software\Classes\Directory\shell\LoveYourSong"
$dirBgKey = "HKCU:\Software\Classes\Directory\Background\shell\LoveYourSong"

function Remove-KeyIfExists {
    param([string]$Path)
    if (Test-Path -LiteralPath $Path) {
        Remove-Item -LiteralPath $Path -Recurse -Force -ErrorAction SilentlyContinue
    }
}

function Set-KeyDefault {
    param([string]$Path, [string]$Value)
    if (-not (Test-Path -LiteralPath $Path)) {
        New-Item -Path $Path -Force | Out-Null
    }
    Set-Item -LiteralPath $Path -Value $Value
}

function Set-KeyString {
    param([string]$Path, [string]$Name, [string]$Value)
    if (-not (Test-Path -LiteralPath $Path)) {
        New-Item -Path $Path -Force | Out-Null
    }
    New-ItemProperty -LiteralPath $Path -Name $Name -Value $Value -PropertyType String -Force | Out-Null
}

function Set-KeyNone {
    param([string]$Path, [string]$Name)
    if (-not (Test-Path -LiteralPath $Path)) {
        New-Item -Path $Path -Force | Out-Null
    }
    $subKey = $Path -replace '^HKCU:\\', ''
    $key = [Microsoft.Win32.Registry]::CurrentUser.CreateSubKey($subKey)
    try {
        $key.SetValue($Name, [byte[]]@(), [Microsoft.Win32.RegistryValueKind]::None)
    } finally {
        $key.Close()
    }
}

function Remove-KeyValueIfExists {
    param([string]$Path, [string]$Name)
    if (Test-Path -LiteralPath $Path) {
        Remove-ItemProperty -LiteralPath $Path -Name $Name -ErrorAction SilentlyContinue
    }
}

function Notify-ShellAssociations {
    try {
        if (-not ("LoveYourSong.ShellNotify" -as [type])) {
            Add-Type -Namespace LoveYourSong -Name ShellNotify -MemberDefinition @'
[DllImport("shell32.dll")]
public static extern void SHChangeNotify(int wEventId, uint uFlags, IntPtr dwItem1, IntPtr dwItem2);
'@
        }
        # SHCNE_ASSOCCHANGED (0x08000000), SHCNF_FLUSH (0x1000)
        [LoveYourSong.ShellNotify]::SHChangeNotify(0x08000000, 0x1000, [IntPtr]::Zero, [IntPtr]::Zero)
    } catch {
        # O registro ja foi gravado; apenas o aviso ao Explorer pode falhar.
    }
}

if ($Remove) {
    Remove-KeyIfExists $appKey
    Remove-KeyIfExists $progKey
    Remove-KeyIfExists $capsRoot
    if (Test-Path -LiteralPath $registeredKey) {
        Remove-ItemProperty -LiteralPath $registeredKey -Name "LoveYourSong" -ErrorAction SilentlyContinue
    }
    Remove-KeyIfExists $dirKey
    Remove-KeyIfExists $dirBgKey
    foreach ($ext in $extensions) {
        Remove-KeyIfExists "HKCU:\Software\Classes\SystemFileAssociations\$ext\shell\LoveYourSong"
        Remove-KeyValueIfExists "HKCU:\Software\Classes\$ext\OpenWithProgids" $progId
        Remove-KeyValueIfExists "HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\FileExts\$ext\OpenWithProgids" $progId
    }
    Notify-ShellAssociations
    Write-Host "Associacoes do Love Your Song removidas (HKCU)."
    exit 0
}

if (-not $Exe) {
    $candidates = @(
        (Join-Path $env:LOCALAPPDATA "Programs\Love Your Song\Love Your Song.exe"),
        (Join-Path $root "dist\Love Your Song.exe")
    )
    foreach ($candidate in $candidates) {
        if (Test-Path -LiteralPath $candidate) { $Exe = $candidate; break }
    }
}
if (-not $Exe -or -not (Test-Path -LiteralPath $Exe)) {
    throw "Executavel do Love Your Song nao encontrado. Informe o caminho com -Exe."
}
$Exe = (Resolve-Path -LiteralPath $Exe).Path

$command = '"' + $Exe + '" "%1"'
$backgroundCommand = '"' + $Exe + '" "%V"'
$label = "Abrir com Love Your Song"

# 1) Aplicativo na lista "Abrir com" para os formatos suportados.
Set-KeyDefault $appKey "Love Your Song"
Set-KeyString $appKey "FriendlyAppName" "Love Your Song"
Set-KeyString $appKey "ApplicationCompany" "Love Your Song"
Set-KeyDefault "$appKey\DefaultIcon" "$Exe,0"
Set-KeyDefault "$appKey\shell\open\command" $command
foreach ($ext in $extensions) {
    Set-KeyString "$appKey\SupportedTypes" $ext ""
    # Torna o ProgID um handler reconhecido da extensao. Sem isso o Windows
    # lista o app em "Abrir com", mas nao permite marcar "Sempre usar".
    Set-KeyNone "HKCU:\Software\Classes\$ext\OpenWithProgids" $progId
    Set-KeyNone "HKCU:\Software\Microsoft\Windows\CurrentVersion\Explorer\FileExts\$ext\OpenWithProgids" $progId
}

# 2) ProgID e registro em "Aplicativos padrao" do Windows.
Set-KeyDefault $progKey "Audio do Love Your Song"
Set-KeyString $progKey "FriendlyTypeName" "Audio do Love Your Song"
Set-KeyDefault "$progKey\DefaultIcon" "$Exe,0"
Set-KeyDefault "$progKey\shell\open\command" $command

Set-KeyDefault $capsKey "Love Your Song"
Set-KeyString $capsKey "ApplicationName" "Love Your Song"
Set-KeyString $capsKey "ApplicationDescription" "Player de musica local com letras .lrc sincronizadas"
Set-KeyString $capsKey "ApplicationIcon" "$Exe,0"
foreach ($ext in $extensions) {
    Set-KeyString "$capsKey\FileAssociations" $ext $progId
}
Set-KeyString $registeredKey "LoveYourSong" "Software\LoveYourSong\Capabilities"

# 3) Menu de contexto: "Abrir com Love Your Song" em pastas e arquivos de audio.
Set-KeyDefault $dirKey $label
Set-KeyString $dirKey "Icon" "$Exe,0"
Set-KeyDefault "$dirKey\command" $command

Set-KeyDefault $dirBgKey $label
Set-KeyString $dirBgKey "Icon" "$Exe,0"
Set-KeyDefault "$dirBgKey\command" $backgroundCommand

foreach ($ext in $extensions) {
    $key = "HKCU:\Software\Classes\SystemFileAssociations\$ext\shell\LoveYourSong"
    Set-KeyDefault $key $label
    Set-KeyString $key "Icon" "$Exe,0"
    Set-KeyDefault "$key\command" $command
}

Notify-ShellAssociations
Write-Host "Abrir com registrado para: $Exe"
