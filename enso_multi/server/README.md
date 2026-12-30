# ENSO 같이 하기 중계 서버

방 번호로 모인 사람들의 점수를 서로 전해 준다. Cloudflare Workers 무료 요금제로 충분하다.

[![Deploy to Cloudflare](https://deploy.workers.cloudflare.com/button)](https://deploy.workers.cloudflare.com/?url=https://github.com/SJYKT/enso-level-tool/tree/main/enso_multi/server)

올린 뒤 나오는 주소(`https://enso-multi.….workers.dev`)를 `enso_multi/__init__.py` 의 `SERVER` 에 `wss://` 로 적고 다시 빌드한다.

시험: `npm ci && npm test`
