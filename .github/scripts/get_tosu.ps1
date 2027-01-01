# tosu\tosu.exe 받기 (osu! lazer 의 PP·정확도·콤보를 읽는 프로그램). 다른 것이 섞이지 않게 버전과 지문을 못 박아 둔다.
# 새 버전으로 바꿀 때: $v 와 $sha, THIRD_PARTY.md 의 주소를 같이 고친다.
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$v = "4.27.0"
$sha = "9dc9de175e7c3177cd3b927747a4b37653945a21961c95e94950779f5cdce19e"
foreach ($i in 1..3) {
  try { Invoke-WebRequest "https://github.com/tosuapp/tosu/releases/download/v$v/tosu-windows-v$v.zip" -OutFile tosu.zip; break }
  catch { if ($i -eq 3) { throw }; Write-Host "tosu download failed (try $i): $_"; Start-Sleep -Seconds 20 }
}
$got = (Get-FileHash tosu.zip -Algorithm SHA256).Hash
if ($got -ne $sha) { throw "tosu.zip 의 지문이 다름: $got" }
Expand-Archive tosu.zip -DestinationPath tosu -Force
Invoke-WebRequest "https://raw.githubusercontent.com/tosuapp/tosu/v$v/LICENSE" -OutFile tosu\TOSU_LICENSE.txt
Get-ChildItem tosu
