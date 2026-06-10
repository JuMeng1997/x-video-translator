$ErrorActionPreference = "Stop"

$tmp = Join-Path $env:TEMP "xvt-test-audio.wav"
if (Test-Path -LiteralPath $tmp) {
  Remove-Item -LiteralPath $tmp -Force
}

Add-Type -AssemblyName System.Speech
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
$synth.SetOutputToWaveFile($tmp)
$synth.Speak("Hello, this is a local subtitle generation test for the Edge extension.")
$synth.Dispose()

$body = @{
  url = "file:///$($tmp.Replace('\', '/'))"
  target_language = "zh-CN"
} | ConvertTo-Json -Depth 4

Invoke-RestMethod `
  -Uri "http://127.0.0.1:8766/api/jobs" `
  -Method Post `
  -ContentType "application/json; charset=utf-8" `
  -Body $body |
  ConvertTo-Json -Depth 8
