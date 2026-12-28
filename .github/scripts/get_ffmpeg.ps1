# ffmpeg\ffmpeg.exe 받기 (gyan.dev essentials: libx264 + libtheora + libmp3lame + gfxcapture).
# gyan.dev 가 503 일 때가 있어서: 2번 시도 → 같은 빌드의 GitHub 미러 (GyanD/codexffmpeg)
$ErrorActionPreference = "Stop"
$ok = $false
foreach ($i in 1..2) {
  try { Invoke-WebRequest https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip -OutFile ffmpeg.zip; $ok = $true; break }
  catch { Write-Host "gyan.dev download failed (try $i): $_"; Start-Sleep -Seconds 20 }
}
if (-not $ok) {
  $headers = @{ Authorization = "Bearer $env:GITHUB_TOKEN"; "User-Agent" = "enso-level-tool-ci" }
  $rel = Invoke-RestMethod -Headers $headers https://api.github.com/repos/GyanD/codexffmpeg/releases/latest
  $asset = $rel.assets | Where-Object { $_.name -like "*essentials_build.zip" } | Select-Object -First 1
  Write-Host "Using GitHub mirror: $($asset.browser_download_url)"
  Invoke-WebRequest $asset.browser_download_url -OutFile ffmpeg.zip
}
Expand-Archive ffmpeg.zip -DestinationPath ffmpeg_raw
New-Item -ItemType Directory -Force ffmpeg | Out-Null
$bin = Get-ChildItem ffmpeg_raw -Recurse -Filter ffmpeg.exe | Select-Object -First 1
Copy-Item $bin.FullName ffmpeg\ffmpeg.exe
$lic = Get-ChildItem ffmpeg_raw -Recurse -Filter LICENSE | Select-Object -First 1
if ($lic) { Copy-Item $lic.FullName ffmpeg\FFMPEG_LICENSE.txt } else { Set-Content ffmpeg\FFMPEG_LICENSE.txt "FFmpeg is licensed under GPL v3. See https://ffmpeg.org/legal.html" }
.\ffmpeg\ffmpeg.exe -hide_banner -encoders | Select-String "libx264|libtheora|libmp3lame"
