# Установка последней версии «Сканера DataMatrix» одной командой в PowerShell (права администратора не нужны):
#   irm https://github.com/stmax1/datamatrix-scanner/raw/main/install.ps1 | iex
& {
    $ErrorActionPreference = 'Stop'; $ProgressPreference = 'SilentlyContinue'
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    $rel = Invoke-RestMethod 'https://api.github.com/repos/stmax1/datamatrix-scanner/releases/latest' -UseBasicParsing
    $a = $rel.assets | Where-Object { $_.name -like 'DataMatrixScanner-Setup-*.exe' } | Select-Object -First 1
    if (-not $a) { throw 'В последнем выпуске нет установщика' }
    $f = Join-Path $env:TEMP $a.name
    try {
        Write-Host "Сканер DataMatrix $($rel.tag_name): скачиваю $([math]::Round($a.size / 1MB)) МБ..."
        Invoke-WebRequest $a.browser_download_url -OutFile $f -UseBasicParsing
        if ($a.digest -and $a.digest -ne ('sha256:' + (Get-FileHash $f -Algorithm SHA256).Hash.ToLower())) { throw 'Файл скачался с ошибкой, запустите команду ещё раз' }
        Write-Host 'Устанавливаю...'
        $p = Start-Process $f -ArgumentList '/S' -Wait -PassThru
        if ($p.ExitCode) { throw "Установщик вернул ошибку $($p.ExitCode)" }
    } finally { Remove-Item -LiteralPath $f -Force -ErrorAction SilentlyContinue }
    $d = Join-Path $env:LOCALAPPDATA 'Programs\DataMatrixScanner'
    Start-Process "$d\DataMatrixScanner.exe" -ArgumentList "`"$d\app\dm_hotkey.py`""
    Write-Host 'Готово: сканер запущен, значок в трее.' -ForegroundColor Green
}