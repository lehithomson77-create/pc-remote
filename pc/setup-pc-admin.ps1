# PC Remote - the parts of Windows setup that need an administrator.
# setup-pc.ps1 starts this for you (Windows asks for an admin password). You don't run it yourself.
param([Parameter(Mandatory = $true)][string]$PiIp)

$ErrorActionPreference = "Stop"
function Say($msg) { Write-Host "`n==> $msg" -ForegroundColor Cyan }

try {
    # --- Firewall: only the Pi may connect ---------------------------------
    Say "Firewall: allowing only the Raspberry Pi ($PiIp)"
    Get-NetFirewallRule -DisplayName "PC Remote*" -ErrorAction SilentlyContinue | Remove-NetFirewallRule
    New-NetFirewallRule -DisplayName "PC Remote VNC (Pi only)" -Direction Inbound -Protocol TCP -LocalPort 5900 `
        -RemoteAddress $PiIp -Action Allow -Profile Any | Out-Null
    New-NetFirewallRule -DisplayName "PC Remote Helper (Pi only)" -Direction Inbound -Protocol TCP -LocalPort 8765 `
        -RemoteAddress $PiIp -Action Allow -Profile Any | Out-Null
    # TightVNC's installer adds rules that let any device on your network connect; turn those off.
    $tvnc = Get-NetFirewallRule -ErrorAction SilentlyContinue | Where-Object { $_.DisplayName -like "*TightVNC*" -and $_.Enabled -eq "True" }
    if ($tvnc) { $tvnc | Disable-NetFirewallRule; Write-Host "Turned off TightVNC's open-to-everyone firewall rules." }

    # --- Wake-on-LAN -------------------------------------------------------
    Say "Setting up Wake-on-LAN"
    powercfg /h off   # turns off hibernate + Fast Startup, which block waking and make "Sleep" hibernate
    Write-Host "Turned off Fast Startup."
    $eth = Get-NetAdapter -Physical | Where-Object { $_.Status -eq "Up" -and $_.MediaType -eq "802.3" } | Select-Object -First 1
    if ($eth) {
        try { Set-NetAdapterPowerManagement -Name $eth.Name -WakeOnMagicPacket Enabled -ErrorAction Stop } catch {}
        Get-NetAdapterAdvancedProperty -Name $eth.Name -ErrorAction SilentlyContinue |
            Where-Object { $_.DisplayName -like "*Magic Packet*" } |
            ForEach-Object { Set-NetAdapterAdvancedProperty -Name $eth.Name -DisplayName $_.DisplayName -DisplayValue "Enabled" -ErrorAction SilentlyContinue }
        powercfg /deviceenablewake "$($eth.InterfaceDescription)" 2>$null
        Write-Host "Wake-on-LAN turned on for $($eth.Name)."
    } else {
        Write-Host "No connected Ethernet adapter found - plug in the cable and run setup again." -ForegroundColor Yellow
    }
    Write-Host "`nAdmin part finished. You can close this window." -ForegroundColor Green
} catch {
    Write-Host "`nSomething went wrong: $_" -ForegroundColor Red
}
Read-Host "Press Enter to close"
