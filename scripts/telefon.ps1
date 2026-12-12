# Pokazuje adres, pod którym otworzysz HolidaysHunter na telefonie (ta sama sieć Wi-Fi),
# i raz dodaje regułę zapory Windows dla portu 3000 (wymaga uprawnień administratora).
# Uruchom: prawy przycisk na pliku -> "Uruchom w programie PowerShell".

$port = 3000
$ruleName = "HolidaysHunter (port $port)"

$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)

if (-not (Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue)) {
    if ($isAdmin) {
        New-NetFirewallRule -DisplayName $ruleName -Direction Inbound -Protocol TCP -LocalPort $port `
            -Action Allow -Profile Private | Out-Null
        Write-Host "Dodano regułę zapory dla portu $port (tylko sieci prywatne, np. domowe Wi-Fi)." -ForegroundColor Green
    } else {
        Write-Host "Brak reguły zapory dla portu $port. Uruchamiam ponownie jako administrator..." -ForegroundColor Yellow
        Start-Process powershell -Verb RunAs -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`""
        exit
    }
}

$addresses = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
    Where-Object {
        $_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254.*' -and
        $_.InterfaceAlias -notmatch 'vEthernet|WSL|Docker|Loopback|VirtualBox|VMware'
    } |
    Sort-Object -Property InterfaceAlias

if (-not $addresses) {
    Write-Host "Nie znalazłem adresu w sieci lokalnej. Czy komputer jest podłączony do Wi-Fi lub kabla?" -ForegroundColor Red
} else {
    Write-Host ""
    Write-Host "Otwórz na telefonie (ta sama sieć Wi-Fi):" -ForegroundColor Cyan
    foreach ($a in $addresses) {
        Write-Host ("  http://{0}:{1}   ({2})" -f $a.IPAddress, $port, $a.InterfaceAlias)
    }
    Write-Host ""
    Write-Host "Potem dodaj stronę do ekranu głównego:"
    Write-Host "  Android/Chrome: menu ⋮ -> Dodaj do ekranu głównego"
    Write-Host "  iPhone/Safari:  Udostępnij -> Do ekranu początkowego"
    $netCategory = (Get-NetConnectionProfile -ErrorAction SilentlyContinue | Select-Object -First 1).NetworkCategory
    if ($netCategory -eq 'Public') {
        Write-Host ""
        Write-Host "Uwaga: Windows traktuje tę sieć jako publiczną, więc zapora może blokować telefon." -ForegroundColor Yellow
        Write-Host "Zmień ją na prywatną: Ustawienia -> Sieć i Internet -> Wi-Fi -> (Twoja sieć) -> Sieć prywatna."
    }
}
Write-Host ""
Read-Host "Naciśnij Enter, aby zamknąć"
