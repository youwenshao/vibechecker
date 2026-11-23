# Prompts are masked. Existing values are retained and never printed.
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../..')).Path
$localConfig = Join-Path $root '.env.local'
git -C $root check-ignore -q -- .env.local
if ($LASTEXITCODE -ne 0) {
    throw 'The root .env.local must be ignored by Git.'
}
if (Test-Path -LiteralPath $localConfig) {
    $item = Get-Item -LiteralPath $localConfig -Force
    if ($item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw 'Expected a regular .env.local file.'
    }
}

$names = @(
    'DEEPSEEK_API_KEY', 'ELEVENLABS_API_KEY', 'ASSEMBLYAI_API_KEY',
    'GEMINI_API_KEY', 'SONIOX_API_KEY', 'DEEPGRAM_API_KEY',
    'SPEECHMATICS_API_KEY', 'AZURE_SPEECH_KEY'
)
Write-Host 'VibeChecker media evaluation. Enter provider keys locally. Press Enter to skip.'
if (Test-Path -LiteralPath $localConfig) {
    $config = [IO.File]::ReadAllText($localConfig)
} else {
    $config = ''
}
foreach ($name in $names) {
    $pattern = '(?m)^[ \t]*(?:export[ \t]+)?' + $name + '[ \t]*=[^\r\n]*'
    if ($config -match ($pattern + '\S[^\r\n]*\r?$')) {
        Write-Host "$name already set."
        continue
    }
    $secretValue = Read-Host -Prompt $name -AsSecureString
    try {
        if ($secretValue.Length -eq 0) { continue }
        $pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secretValue)
        try {
            $value = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer)
            if ($value -cnotmatch '^[A-Za-z0-9._~+/:=-]+\z') {
                Write-Warning "$name contains unsupported characters. No value was written."
                continue
            }
            $line = "$name=$value"
            $config = [regex]::Replace($config, $pattern, '')
            $config = $config.TrimEnd("`r", "`n") + [Environment]::NewLine + $line + [Environment]::NewLine
            [IO.File]::WriteAllText($localConfig, $config, [Text.UTF8Encoding]::new($false))
            Write-Host "$name saved."
        } finally {
            [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer)
            Remove-Variable value, line -ErrorAction SilentlyContinue
        }
    } finally {
        $secretValue.Dispose()
    }
}
Write-Host 'Finished. Close this terminal when ready.'
