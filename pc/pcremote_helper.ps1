# PC Remote helper for Windows (no Python needed).
# Runs the shortcut commands the Raspberry Pi sends. Only accepts requests from the Pi's IP address
# with the shared secret, and only runs the fixed commands below. setup-pc.ps1 starts it at login.

$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$logPath = Join-Path $here "helper.log"
function Log($msg) { try { Add-Content -Path $logPath -Value ("{0}  {1}" -f (Get-Date -Format s), $msg) } catch {} }

try {
    $cfg = Get-Content (Join-Path $here "helper_config.json") -Raw | ConvertFrom-Json
    if (-not $cfg.secret -or -not $cfg.allowed_ip) { throw "helper_config.json is missing 'secret' or 'allowed_ip'" }
} catch { Log "can't start: $_"; exit 1 }
$port = if ($cfg.port) { [int]$cfg.port } else { 8765 }

$commands = @{
    lock     = @{ Exe = "rundll32.exe"; Args = "user32.dll,LockWorkStation"; Msg = "PC locked" }
    sleep    = @{ Exe = "rundll32.exe"; Args = "powrprof.dll,SetSuspendState 0,1,0"; Msg = "PC is going to sleep" }
    restart  = @{ Exe = "shutdown.exe"; Args = "/r /t 5"; Msg = "Restarting in 5 seconds" }
    shutdown = @{ Exe = "shutdown.exe"; Args = "/s /t 5"; Msg = "Shutting down in 5 seconds" }
}

# Decide what to do with one request. Returns @(statusCode, hashtable).
function Invoke-Run([string]$clientIp, [string]$secret, [string]$body) {
    if ($clientIp -ne $cfg.allowed_ip) { return @(403, @{ error = "Not allowed from this address" }) }
    if (-not $secret -or -not ($secret -ceq $cfg.secret)) { return @(403, @{ error = "Wrong secret" }) }
    try { $data = $body | ConvertFrom-Json } catch { return @(400, @{ error = "Invalid JSON" }) }
    if ($data -isnot [System.Management.Automation.PSCustomObject]) { return @(400, @{ error = "Invalid JSON" }) }
    $id = [string]$data.id

    try {
        if ($id -eq "minecraft") {
            $path = [string]$cfg.minecraft_path
            if (-not $path) { return @(400, @{ error = "Set minecraft_path in helper_config.json on your PC first" }) }
            if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { return @(400, @{ error = "Minecraft server file not found: $path" }) }
            Start-Process -FilePath $path -WorkingDirectory (Split-Path -Parent $path)
            $msg = "Minecraft server starting"
        } elseif ($commands.ContainsKey($id)) {
            $c = $commands[$id]
            Start-Process -FilePath $c.Exe -ArgumentList $c.Args -WindowStyle Hidden
            $msg = $c.Msg
        } else {
            return @(404, @{ error = "Unknown shortcut" })
        }
    } catch {
        return @(500, @{ error = "Couldn't run it: $($_.Exception.Message)" })
    }
    Log "ran shortcut $id"
    return @(200, @{ ok = $true; message = $msg })
}

$reasons = @{ 200 = "OK"; 400 = "Bad Request"; 403 = "Forbidden"; 404 = "Not Found"; 500 = "Internal Server Error" }

function Send-Response($stream, [int]$status, $payload) {
    $json = $payload | ConvertTo-Json -Compress
    $bodyBytes = [Text.Encoding]::UTF8.GetBytes($json)
    $head = "HTTP/1.1 $status $($reasons[$status])`r`nContent-Type: application/json`r`nContent-Length: $($bodyBytes.Length)`r`nConnection: close`r`n`r`n"
    $headBytes = [Text.Encoding]::ASCII.GetBytes($head)
    $stream.Write($headBytes, 0, $headBytes.Length)
    $stream.Write($bodyBytes, 0, $bodyBytes.Length)
    $stream.Flush()
}

try {
    $listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Any, $port)
    $listener.Start()
} catch { Log "can't listen on port ${port} (already running?): $_"; exit 1 }
Log "helper listening on port $port, allowing $($cfg.allowed_ip)"

while ($true) {
    $client = $listener.AcceptTcpClient()
    try {
        $client.ReceiveTimeout = 5000
        $client.SendTimeout = 5000
        $stream = $client.GetStream()
        $reader = New-Object System.IO.StreamReader($stream, [Text.Encoding]::UTF8, $false, 4096, $true)
        $requestLine = $reader.ReadLine()
        $headers = @{}
        while ($true) {
            $line = $reader.ReadLine()
            if ($null -eq $line -or $line -eq "") { break }
            $i = $line.IndexOf(":")
            if ($i -gt 0) { $headers[$line.Substring(0, $i).Trim().ToLower()] = $line.Substring($i + 1).Trim() }
        }
        $length = 0
        [void][int]::TryParse([string]$headers["content-length"], [ref]$length)
        $length = [Math]::Max(0, [Math]::Min($length, 4096))
        $buffer = New-Object char[] $length
        $read = 0
        while ($read -lt $length) {
            $n = $reader.Read($buffer, $read, $length - $read)
            if ($n -le 0) { break }
            $read += $n
        }
        $body = New-Object string($buffer, 0, $read)

        if ($requestLine -notmatch '^POST /run HTTP/1\.[01]$') {
            Send-Response $stream 404 @{ error = "Not found" }
        } else {
            $ip = $client.Client.RemoteEndPoint.Address
            if ($ip.IsIPv4MappedToIPv6) { $ip = $ip.MapToIPv4() }
            $result = Invoke-Run $ip.ToString() ([string]$headers["x-pcremote-secret"]) $body
            Send-Response $stream $result[0] $result[1]
        }
    } catch {
        Log "request error: $($_.Exception.Message)"
    } finally {
        $client.Close()
    }
}
