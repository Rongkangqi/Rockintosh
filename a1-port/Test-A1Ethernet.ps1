# Temporary link-local IPv4 on a direct cable, only when the board has no IPv4.
# Keep addresses and interface identifiers out of the saved test report.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Adb,
    [Parameter(Mandatory)][int]$TransportId,
    [Parameter(Mandatory)][int]$InterfaceIndex,
    [int]$AdbPort = 5037,
    [switch]$EchoGuest,
    [switch]$XnuGuest,
    [ValidatePattern('^/tmp/[A-Za-z0-9._-]+/(vol|ip)[.][a-zA-Z0-9]{6}$')][string]$WireTrial
)
$ErrorActionPreference = 'Stop'
if ($EchoGuest -and -not $WireTrial) { throw 'Missing loop trial' }
if ($XnuGuest -and ($EchoGuest -or $WireTrial -notmatch '/ip[.]')) { throw 'Expected only an XNU trial' }
if (-not $XnuGuest -and $WireTrial -match '/ip[.]') { throw 'Expected -XnuGuest' }
$adapter = Get-NetAdapter -Physical | Where-Object {
    $_.ifIndex -eq $InterfaceIndex -and $_.Status -eq 'Up' -and $_.MediaType -eq '802.3'
}
if (-not $adapter) { throw 'Expected an active physical Ethernet adapter' }
function Read-A1LinkStats {
    $result = @(& $Adb -P $AdbPort -t $TransportId shell 'tr -d "\000" </proc/device-tree/model; echo; cd /sys/class/net/eth0 || exit 1; cat carrier speed duplex address statistics/rx_packets statistics/tx_packets statistics/rx_errors statistics/tx_errors; ip -4 -o address show dev eth0 | wc -l; ip -4 route show dev eth0 | wc -l')
    if ($LASTEXITCODE -ne 0 -or $result.Count -ne 11 -or
        $result[0] -ne 'Rockchip RK3576 DshanPi A1 Board' -or $result[1] -ne '1' -or
        $result[4] -notmatch '^([0-9a-f]{2}:){5}[0-9a-f]{2}$' ) { throw 'Board link unavailable' }
    [PSCustomObject]@{ Addresses=[int]$result[9]; Routes=[int]$result[10]; MAC=$result[4].Replace(':','-'); Speed=$result[2]; Duplex=$result[3]
        RX=[long]$result[5]; TX=[long]$result[6]; RxError=[long]$result[7]; TxError=[long]$result[8] }
}
$local = @(Get-NetIPAddress -AddressFamily IPv4 -InterfaceIndex $InterfaceIndex)
if ($local.Count -ne 1 -or $local[0].PrefixLength -ne 16 -or $local[0].AddressState -ne 'Preferred' -or
    $local[0].IPAddress -notmatch '^169[.]254[.][0-9]+[.][0-9]+$') {
    throw 'Expected one link-local address on the Windows Ethernet interface'
}
$before = Read-A1LinkStats
if ($before.Addresses -or $before.Routes) { throw 'Board already has IPv4 configuration' }
$hostIP = $local[0].IPAddress
if ($WireTrial) {
    if ($WireTrial.Contains('/../') -or $WireTrial.Contains('/./')) { throw 'Invalid private directory' }
    $attrs = & $Adb -P $AdbPort -t $TransportId shell "test x`$(readlink -f $WireTrial) = x$WireTrial && test -S $WireTrial/wire && stat -c %u:%a $WireTrial"
    if ($LASTEXITCODE -or $attrs -ne '0:700') { throw 'Missing private trial or socket' }
    if ($XnuGuest) {
        & $Adb -P $AdbPort -t $TransportId shell "grep -qx 'arp=ok' $WireTrial/peer && grep -q 'BSD root: en0' $WireTrial/serial && grep -q 'failed to mount network root, error 45,' $WireTrial/serial"
        if ($LASTEXITCODE) { throw 'XNU has not reached the ARP and network root checkpoints' }
    }
    if ($EchoGuest) {
        & $Adb -P $AdbPort -t $TransportId shell "test -f $WireTrial/loop.ready && grep -q '^A1LOOP ready=virtio_net rx=0 tx=0' $WireTrial/serial"
        if ($LASTEXITCODE) { throw 'Guest is not ready' }
    }
}
$reply = & $Adb -P $AdbPort -t $TransportId shell "arping -D -I eth0 -c 1 -w 3 $hostIP"
if (-not ($reply -match [regex]::Escape($adapter.MacAddress.Replace('-',':')))) {
    throw 'This Windows NIC did not respond directly to A1'
}
$ip = "169.254.$(Get-Random -Minimum 1 -Maximum 255).$(Get-Random -Minimum 1 -Maximum 255)"
if ($ip -eq $hostIP) { throw 'Same address as peer' }
& $Adb -P $AdbPort -t $TransportId shell "arping -q -D -I eth0 -c 3 -w 5 $ip"
if ($LASTEXITCODE -ne 0) { throw 'Address conflict or ARP error' }
$before = Read-A1LinkStats
if ($before.Addresses -or $before.Routes) { throw 'IPv4 configuration changed' }
$success = 0
$assigned = $false
try {
    & $Adb -P $AdbPort -t $TransportId shell "ip -4 addr add $ip/16 dev eth0 label eth0:a1probe valid_lft 45 preferred_lft 40"
    if ($LASTEXITCODE -ne 0) { throw 'Could not assign temporary address' }
    $assigned = $true
    # Pin the source. A virtual adapter may also own a link-local route.
    $reply = & ping.exe -4 -S $hostIP -n 4 -w 1200 -l 1200 $ip
    $pattern = [regex]::Escape($ip) + '.*1200.*TTL=[0-9]+'
    $success = @($reply | Where-Object { $_ -match $pattern }).Count
    $after = Read-A1LinkStats
    $peer = Get-NetNeighbor -AddressFamily IPv4 -InterfaceIndex $InterfaceIndex | Where-Object {
        $_.IPAddress -eq $ip -and $_.LinkLayerAddress -eq $before.MAC -and
        $_.State -in @('Reachable','Stale','Delay','Probe')
    }
    if ($WireTrial) {
        if (-not $peer -or $success -ne 4 -or $after.MAC -ne $before.MAC) { throw 'Peer check failed' }
        $sender = $null
        try {
            & $Adb -P $AdbPort -t $TransportId shell "cd $WireTrial && umask 077 && set -C && test ! -e link.addr && echo '$ip $hostIP' >link.tmp && mv link.tmp link.addr"
            if ($LASTEXITCODE) { throw 'Endpoint handoff failed' }
            function Wait-A1IngressMarker([string]$Marker) {
                for ($n=0;$n -lt 18;$n++) {
                    & $Adb -P $AdbPort -t $TransportId shell "test -f $WireTrial/ingress && grep -q '^$Marker' $WireTrial/ingress"
                    if ($LASTEXITCODE -eq 0) { return }
                    Start-Sleep -Milliseconds 120
                }
                throw 'Timed out waiting for receiver'
            }
            Wait-A1IngressMarker 'ready=eth0'
            if ($EchoGuest -or $XnuGuest) {
                & python -B "$PSScriptRoot/loop_echo.py" $hostIP $ip
                if ($LASTEXITCODE) { throw 'Guest echo failed' }
            } else {
                $sender = [System.Net.Sockets.UdpClient]::new([System.Net.IPEndPoint]::new([ipaddress]$hostIP,51377))
                $sender.Connect([ipaddress]$ip,51376)
                [byte[]]$header = 2,0x35,0x76,0,0,1,2,0x35,0x76,0,0,2,0x88,0xb5
                $sizes = 60,94,142
                for ($seq=1;$seq -le 3;$seq++) {
                    [byte[]]$frame = [byte[]]::new($sizes[$seq-1])
                    $header.CopyTo($frame,0)
                    for ($i=14;$i -lt $frame.Length;$i++) { $frame[$i] = ($i+31*$seq) -band 255 }
                    if ($seq -eq 1) {
                        $invalid = $frame.Clone()
                        $invalid[59] = $invalid[59] -bxor 1
                        if ($sender.Send($invalid,$invalid.Length) -ne 60) { throw 'Negative control' }
                        Start-Sleep -Milliseconds 125
                    }
                    if ($sender.Send($frame,$frame.Length) -ne $frame.Length) { throw 'Short UDP send' }
                    Start-Sleep -Milliseconds 125
                }
                Write-Output 'udp_sent=4 negative=1 test_frames=3 payload_bytes=356'
            }
            Wait-A1IngressMarker 'closed=udp'
            $after = Read-A1LinkStats
        } finally {
            if ($sender) { $sender.Dispose() }
            & $Adb -P $AdbPort -t $TransportId shell "cd $WireTrial && rm -f link.tmp link.addr"
        }
    }
} finally {
    if ($assigned) {
        & $Adb -P $AdbPort -t $TransportId shell "ip -4 addr del $ip/16 dev eth0 label eth0:a1probe"
        if ($LASTEXITCODE -ne 0) { throw 'Failed to remove address. Lifetime is 45 seconds.' }
    }
}
$restored = Read-A1LinkStats
if ($restored.Addresses -or $restored.Routes) { throw 'IPv4 state changed' }
$rx = $after.RX - $before.RX
$tx = $after.TX - $before.TX
$errors = $after.RxError - $before.RxError + $after.TxError - $before.TxError
Write-Output "eth0 speed=$($after.Speed) duplex=$($after.Duplex) IPv4=link-local"
Write-Output "echo bytes=1200 sent=4 received=$success neighbor_match=$([bool]$peer)"
Write-Output "rx_delta=$rx tx_delta=$tx errors_delta=$errors"
if (-not $peer -or $success -ne 4 -or $after.MAC -ne $before.MAC -or
    $rx -lt 4 -or $tx -lt 4 -or $errors -ne 0) {
    throw 'Ethernet verification incomplete'
}
Write-Output "cleanup IPv4_addresses=0 IPv4_routes=0"
