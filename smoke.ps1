$ErrorActionPreference = 'Stop'
$headers = @{'X-API-Key'=$env:GASBOT_KEY}
$id = [guid]::NewGuid().ToString()
$json = @{event='message'; session='test'; payload=@{id=$id; from='supplier-test'; body='Pesan sintetis'; fromMe=$false}} | ConvertTo-Json -Depth 4
$base = 'http://127.0.0.1:8000'
foreach ($expected in @('stored','duplicate')) {
    $r = Invoke-RestMethod -Method Post -Uri "$base/webhooks/waha" -Headers $headers -ContentType 'application/json' -Body $json
    if ($r.result -ne $expected) { throw "Expected $expected, received $($r.result)" }
}
$rows = Invoke-RestMethod -Uri "$base/messages" -Headers $headers
$matchesFound = @($rows | Where-Object { $_.message_id -eq $id })
if ($matchesFound.Count -ne 1 -or $matchesFound[0].status -ne 'bukan_laporan') { throw 'Pemeriksaan inbox gagal' }
'OK: event tersimpan sekali dan terlihat di inbox.'