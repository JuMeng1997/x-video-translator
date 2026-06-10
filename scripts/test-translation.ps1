$ErrorActionPreference = "Stop"

$body = @{
  segments = @(
    @{ start = 0; end = 2.5; text = "Good morning. This is a subtitle translation test."; translation = "" }
  )
  target_language = "zh-CN"
} | ConvertTo-Json -Depth 8

Invoke-RestMethod `
  -Uri "http://127.0.0.1:8766/api/translate/segments" `
  -Method Post `
  -ContentType "application/json; charset=utf-8" `
  -Body $body |
  ConvertTo-Json -Depth 8
