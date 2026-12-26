# Установка последней версии «Сканера DataMatrix» одной командой в PowerShell (права администратора не нужны):
#   irm https://github.com/stmax1/datamatrix-scanner/raw/main/install.ps1 | iex
& {
    $ErrorActionPreference = 'Stop'; $ProgressPreference = 'SilentlyContinue'
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    $repo = 'https://github.com/stmax1/datamatrix-scanner'
    # номер версии — из адреса, на который ведёт releases/latest: у api.github.com лимит запросов, за общим адресом (офис, VPN) он кончается
    $q = [Net.WebRequest]::Create("$repo/releases/latest"); $q.Method = 'HEAD'; $q.UserAgent = 'datamatrix-scanner-install'
    $w = $q.GetResponse(); $tag = $w.ResponseUri.Segments[-1]; $w.Close()
    if ($tag -notmatch '^v\d+(\.\d+)+$') { throw 'Не удалось узнать последнюю версию' }
    $n = "DataMatrixScanner-Setup-$($tag.Substring(1)).exe"; $f = Join-Path $env:TEMP $n
    try {
        Write-Host "Сканер DataMatrix ${tag}: скачиваю, около 65 МБ..."
        Invoke-WebRequest "$repo/releases/download/$tag/$n" -OutFile $f -UseBasicParsing
        Write-Host 'Устанавливаю...'
        $p = Start-Process $f -ArgumentList '/S' -Wait -PassThru      # целостность файла установщик проверяет сам
        if ($p.ExitCode) { throw "Установщик вернул ошибку $($p.ExitCode)" }
    } finally { Remove-Item -LiteralPath $f -Force -ErrorAction SilentlyContinue }
    $d = Join-Path $env:LOCALAPPDATA 'Programs\DataMatrixScanner'
    Start-Process "$d\DataMatrixScanner.exe" -ArgumentList "`"$d\app\dm_hotkey.py`""
    Write-Host 'Готово: сканер запущен, значок в трее.' -ForegroundColor Green
}