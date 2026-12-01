param([ValidateSet('populacao', 'servicos')][string]$Mode = 'populacao')
$ErrorActionPreference = 'Stop'
$package = 'br.com.projetoa3.siaqueimadas'
function Invoke-DeviceAdb([string[]]$Arguments) {
    $result = & adb.exe @Arguments
    if ($LASTEXITCODE -ne 0) { throw "ADB falhou: $($Arguments[0])" }
    return $result
}
function Read-Ui {
    Invoke-DeviceAdb @('shell', 'uiautomator', 'dump', '/sdcard/sia-lock-test.xml') | Out-Null
    [xml]$result = (Invoke-DeviceAdb @('shell', 'cat', '/sdcard/sia-lock-test.xml')) -join "`n"
    return $result
}
function Tap-Label([string]$Pattern) {
    $ui = Read-Ui
    $node = $ui.SelectNodes('//node') | Where-Object {$_.text -match $Pattern} | Select-Object -First 1
    if (-not $node) { throw "Botao nao encontrado: $Pattern" }
    $points = [regex]::Matches($node.bounds, '\d+') | ForEach-Object {[int]$_.Value}
    if ($points.Count -ne 4 -or $points[3] -le $points[1]) { throw 'Botao fora da tela.' }
    Invoke-DeviceAdb @('shell', 'input', 'tap', [string][int](($points[0]+$points[2])/2), [string][int](($points[1]+$points[3])/2)) | Out-Null
}
function Read-Volume {
    $value = (Invoke-DeviceAdb @('shell', 'cmd', 'media_session', 'volume', '--stream', '4', '--get')) -join "`n"
    $match = [regex]::Match($value, 'volume is (\d+) in range \[\d+\.\.(\d+)\]')
    if (-not $match.Success) {throw 'Nao foi possivel ler o volume de alarme.'}
    return @([int]$match.Groups[1].Value, [int]$match.Groups[2].Value)
}
$policy = (Invoke-DeviceAdb @('shell', 'dumpsys', 'window', 'policy')) -join "`n"
if ($policy -match 'mIsShowing=true') { throw 'Desbloqueie o celular antes de iniciar este teste local.' }
$originalTimeout = ((Invoke-DeviceAdb @('shell', 'settings', 'get', 'system', 'screen_off_timeout')) -join '').Trim()
$originalVolume = (Read-Volume)[0]
$armed = $false
try {
    Invoke-DeviceAdb @('shell', 'settings', 'put', 'system', 'screen_off_timeout', '120000') | Out-Null
    Invoke-DeviceAdb @('shell', 'am', 'start', '-W', '-n', "$package/.MainActivity") | Out-Null
    $sizes = [regex]::Matches(((Invoke-DeviceAdb @('shell', 'wm', 'size')) -join "`n"), '(\d+)x(\d+)')
    $size = $sizes[$sizes.Count-1]
    $width = [int]$size.Groups[1].Value
    $height = [int]$size.Groups[2].Value
    $pattern = if ($Mode -eq 'populacao') {'^TESTAR TELA BLOQUEADA: POPULA'} else {'^TESTAR TELA BLOQUEADA: SERVI'}
    for ($attempt=0; $attempt -lt 4; $attempt++) {
        Invoke-DeviceAdb @('shell','input','swipe',[string][int]($width*0.5),[string][int]($height*0.85),[string][int]($width*0.5),[string][int]($height*0.3),'350') | Out-Null
        $ui = Read-Ui
        if ($ui.SelectNodes('//node') | Where-Object {$_.text -match $pattern}) {break}
    }
    Tap-Label $pattern
    Write-Output 'Teste LOCAL: a sirene sera acionada em 10 segundos; nenhum envio FCM.'
    $armed = $true
    Tap-Label '^PROGRAMAR TESTE$'
    Invoke-DeviceAdb @('shell','input','keyevent','KEYCODE_SLEEP') | Out-Null
    $before = (Invoke-DeviceAdb @('shell','dumpsys','power')) -join "`n"
    if ($before -notmatch 'mWakefulness=Asleep') {throw 'Nao foi confirmado que a tela apagou antes do alerta.'}
    Write-Output 'Antes do disparo: tela apagada.'
    Start-Sleep -Seconds 12
    $after = (Invoke-DeviceAdb @('shell','dumpsys','power')) -join "`n"
    if ($after -notmatch 'mWakefulness=Awake') {throw 'A tela nao acordou automaticamente.'}
    $ui = Read-Ui
    $title = if ($Mode -eq 'populacao') {'ALERTA DE QUEIMADA'} else {'ACIONAMENTO DE RESGATE'}
    if (-not ($ui.SelectNodes('//node') | Where-Object {$_.text -eq $title})) {throw 'Tela de alerta nao apresentada.'}
    if ($ui.SelectNodes('//node') | Where-Object {$_.text -eq 'Preparar o aparelho'}) {throw 'Interface de configuracao apareceu sobre o bloqueio.'}
    $activity = (Invoke-DeviceAdb @('shell','dumpsys','activity','activities')) -join "`n"
    if ($activity -notmatch 'topResumedActivity=.*EmergencyAlertActivity') {throw 'A Activity exclusiva do alerta nao esta em primeiro plano.'}
    $trust = (Invoke-DeviceAdb @('shell','dumpsys','trust')) -join "`n"
    if ($trust -notmatch 'deviceLocked=1') {throw 'Nao foi confirmado que o bloqueio continua protegido.'}
    Write-Output 'Tela acordou e Activity nativa apareceu sobre o bloqueio, sem configuracao.'
    $playingVolume = Read-Volume
    if ($playingVolume[0] -ne $playingVolume[1]) {throw 'Volume do alarme nao chegou ao maximo.'}
    Write-Output ("Volume durante alerta: " + $playingVolume[0] + "/" + $playingVolume[1])
    Invoke-DeviceAdb @('shell','input','keyevent','KEYCODE_BACK') | Out-Null
    $confirm = if ($Mode -eq 'populacao') {'^OK - CLIENTE$'} else {'^OK - SERVI'}
    Tap-Label $confirm
    Start-Sleep -Seconds 1
    $services = (Invoke-DeviceAdb @('shell','dumpsys','activity','services',$package)) -join "`n"
    if ($services -match 'ServiceRecord.*EmergencyAlertService') {throw 'Servico de alarme ainda ativo apos OK.'}
    $finalVolume = (Read-Volume)[0]
    if ($finalVolume -ne $originalVolume) {throw 'Volume original nao foi restaurado.'}
    $armed = $false
    Write-Output ("OK: servico encerrado e volume restaurado para " + $finalVolume)
    Write-Output "APROVADO: tela bloqueada / $Mode. Transporte FCM nao exercitado neste teste."
} finally {
    if ($armed) {
        & adb.exe shell am force-stop $package | Out-Null
        & adb.exe shell cmd media_session volume --stream 4 --set $originalVolume | Out-Null
        & adb.exe shell am start -n "$package/.MainActivity" | Out-Null
    }
    & adb.exe shell settings put system screen_off_timeout $originalTimeout | Out-Null
    & adb.exe shell rm /sdcard/sia-lock-test.xml | Out-Null
    Write-Output ("Tempo de tela restaurado: " + $originalTimeout)
}


