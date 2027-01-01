# cloudflared\cloudflared.exe 받기 (긴 릴스를 Instagram 이 직접 받아 가게 잠깐 공개 주소를 여는 프로그램).
# 새 버전으로 바꿀 때: $v 와 $sha(받는 곳의 글에 적혀 있다), THIRD_PARTY.md 의 버전을 같이 고친다.
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$v = "2026.12.2"
$sha = "6957105acaf646bd45a85f651057bde93738a7124dc41d6324f8abfe530a7264"
New-Item -ItemType Directory -Force cloudflared | Out-Null
foreach ($i in 1..3) {
  try { Invoke-WebRequest "https://github.com/cloudflare/cloudflared/releases/download/$v/cloudflared-windows-amd64.exe" -OutFile cloudflared\cloudflared.exe; break }
  catch { if ($i -eq 3) { throw }; Write-Host "cloudflared download failed (try $i): $_"; Start-Sleep -Seconds 20 }
}
$got = (Get-FileHash cloudflared\cloudflared.exe -Algorithm SHA256).Hash
if ($got -ne $sha) { throw "cloudflared.exe 의 지문이 다름: $got" }
Invoke-WebRequest "https://raw.githubusercontent.com/cloudflare/cloudflared/$v/LICENSE" -OutFile cloudflared\CLOUDFLARED_LICENSE.txt
Get-ChildItem cloudflared
