# ENSO 같이 하기 중계 서버

방 번호로 모인 사람들의 점수를 서로 전해 준다. Cloudflare Workers 무료 요금제로 충분하다.

지금 쓰는 서버는 [SJYKT/enso-multi](https://github.com/SJYKT/enso-multi) 의 `main` 이 바뀌면 저절로 올라간다. 고칠 때는 enso-level-tool 저장소의 `enso_multi/server` 를 먼저 고치고, `enso_multi/DESIGN.md` 의 '서버 올리기'대로 옮긴다.

서버를 따로 하나 더 만들려면 아래 버튼으로 올리고, 나온 주소(`https://enso-multi.….workers.dev`)를 `enso_multi/__init__.py` 의 `SERVER` 에 `wss://` 로 적는다.

[![Deploy to Cloudflare](https://deploy.workers.cloudflare.com/button)](https://deploy.workers.cloudflare.com/?url=https://github.com/SJYKT/enso-level-tool/tree/main/enso_multi/server)

시험: `npm ci && npm test`
