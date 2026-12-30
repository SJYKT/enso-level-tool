// ENSO 같이 하기: 방 번호로 모여서 점수를 주고받는 작은 중계 서버 (Cloudflare Workers + Durable Objects).
// 방 하나 = Room 하나. 판정은 각자 PC 에서 하고, 여기서는 방 상태와 메시지만 전한다.
import { DurableObject } from "cloudflare:workers";

const PROTOCOL = 1;
const MAX_PLAYERS = 4;
const MAX_MESSAGE = 4096;
const LOAD_WAIT = 25000;      // 로딩이 늦는 사람을 이만큼까지 기다린다
const LEAD = 1500;            // 다 모인 뒤 시작할 때까지 (모두에게 도착할 시간)
const SILENT = 45000;         // 이만큼 아무 말이 없으면 끊긴 것으로 본다 (게임은 10초마다 ping)
const FINISH_WAIT = 30000;    // 첫 사람이 끝난 뒤 나머지를 기다리는 시간

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname !== "/ws") return new Response("ENSO multi server is running.\n");
    if (request.headers.get("Upgrade") !== "websocket") return new Response("websocket only\n", { status: 426 });
    const room = url.searchParams.get("room") || "";
    if (room) {
      if (!/^\d{6}$/.test(room)) return refuse("no_room");
      return env.ROOMS.get(env.ROOMS.idFromName(room)).fetch(request);
    }
    for (let i = 0; i < 8; i++) {                 // 새 방: 안 쓰는 번호를 찾는다
      const code = String(100000 + (crypto.getRandomValues(new Uint32Array(1))[0] % 900000));
      const stub = env.ROOMS.get(env.ROOMS.idFromName(code));
      if (await stub.claim(code)) return stub.fetch(request);
    }
    return refuse("busy");
  },
};

// 웹소켓은 HTTP 오류 내용을 게임이 못 읽어서, 연결한 다음 이유를 말하고 끊는다
function refuse(why) {
  const [client, server] = Object.values(new WebSocketPair());
  server.accept();
  server.send(JSON.stringify({ t: "bye", why }));
  server.close(4000, why);
  return new Response(null, { status: 101, webSocket: client });
}

const text = (v, n) => String(v ?? "").replace(/[\u0000-\u001f\u007f]/g, "").trim().slice(0, n);
const num = (v, lo, hi) => (Number.isFinite(+v) ? Math.min(hi, Math.max(lo, +v)) : lo);

export class Room extends DurableObject {
  constructor(ctx, env) {
    super(ctx, env);
    this.seen = new Map();                        // 잠들었다 깨면 비어 있고, 그때부터 다시 센다
    ctx.blockConcurrencyWhile(async () => {
      this.r = (await ctx.storage.get("room")) || null;
    });
  }

  save() { return this.ctx.storage.put("room", this.r); }

  // ---- 사람: 소켓마다 {id, order, name, ready, have, state, score…} 를 붙여 둔다
  all() {
    return this.ctx.getWebSockets()
      .filter((ws) => ws.readyState === 1)
      .map((ws) => ({ ws, p: ws.deserializeAttachment() }))
      .filter((x) => x.p)
      .sort((a, b) => a.p.order - b.p.order);
  }
  host(list = this.all()) { return list.length ? list[0].p.id : 0; }

  async claim(code) {
    if (this.all().length || (this.r && Date.now() - this.r.claimed < 10000)) return false;
    this.r = { code, claimed: Date.now(), next: 1, phase: "lobby", run: 0, chart: null, speed: 1, game: "" };
    await this.save();
    return true;
  }

  async fetch(request) {
    const q = new URL(request.url).searchParams;
    const list = this.all();
    const game = text(q.get("game"), 16);
    if (+q.get("v") !== PROTOCOL) return refuse("version");
    if (!this.r || (!list.length && q.get("room"))) return refuse("no_room");
    if (list.length >= MAX_PLAYERS) return refuse("full");
    if (this.r.phase !== "lobby") return refuse("playing");
    if (list.length && game !== this.r.game) return refuse("game:" + this.r.game);
    if (!list.length) this.r.game = game;
    const [client, server] = Object.values(new WebSocketPair());
    this.ctx.acceptWebSocket(server);
    const id = this.r.next++;
    server.serializeAttachment({ id, order: id, name: text(q.get("name"), 16) || "플레이어 " + id,
      ready: false, have: false, state: "lobby", s: 0, c: 0, a: 100 });
    this.seen.set(id, Date.now());
    await this.save();
    server.send(JSON.stringify({ t: "hi", id, code: this.r.code }));
    this.tellRoom();
    await this.wake(SILENT);
    return new Response(null, { status: 101, webSocket: client });
  }

  send(o, except = 0) {
    const s = JSON.stringify(o);
    for (const { ws, p } of this.all()) if (p.id !== except) try { ws.send(s); } catch {}
  }

  tellRoom() {
    const list = this.all();
    this.send({ t: "room", phase: this.r.phase, host: this.host(list), chart: this.r.chart, speed: this.r.speed,
      players: list.map(({ p }) => ({ id: p.id, name: p.name, ready: p.ready, have: p.have, state: p.state })) });
  }

  async webSocketMessage(ws, data) {
    const p = ws.deserializeAttachment();
    if (!p || !this.r || typeof data !== "string" || data.length > MAX_MESSAGE) return ws.close(4001, "bad");
    let m;
    try { m = JSON.parse(data); } catch { return; }
    if (!m || typeof m !== "object") return;
    this.seen.set(p.id, Date.now());
    const put = () => ws.serializeAttachment(p);
    const list = this.all();
    const isHost = p.id === this.host(list);
    const lobby = this.r.phase === "lobby";
    switch (m.t) {
      case "ping":
        ws.send(JSON.stringify({ t: "pong", c: m.c, now: Date.now() }));
        break;

      case "pick": {                              // 방장이 곡·배속을 고름 → 준비는 모두 풀린다
        if (!isHost || !lobby) break;
        const c = m.chart || {};
        const same = this.r.chart?.hash === c.hash;           // 배속만 바꾸면 레벨이 있는지는 다시 안 묻는다
        if (!/^[0-9a-f]{64}$/.test(c.hash)) break;
        this.r.chart = { hash: c.hash, size: num(c.size, 0, 1e8), title: text(c.title, 80), artist: text(c.artist, 80),
          diff: text(c.diff, 60), mapper: text(c.mapper, 40), stars: num(c.stars, 0, 1000), notes: num(c.notes, 0, 1e6) };
        this.r.speed = num(m.speed, 0.5, 2);
        for (const x of list) { x.p.ready = false; x.p.have = x.p.id === p.id || (same && x.p.have); x.ws.serializeAttachment(x.p); }
        await this.save();
        this.tellRoom();
        break;
      }

      case "ready":                               // hash 가 지금 곡과 다르면 늦게 온 대답이라서 무시
        if (!lobby || !this.r.chart || m.hash !== this.r.chart.hash) break;
        p.have = !!m.have;
        p.ready = !!m.on && p.have;
        put();
        this.tellRoom();
        break;

      case "start":
        if (!isHost || !lobby || !this.r.chart || !list.every((x) => x.p.id === p.id || x.p.ready)) break;
        this.r.phase = "loading";
        this.r.run++;
        this.r.goBy = Date.now() + LOAD_WAIT;
        for (const x of list) {
          Object.assign(x.p, { state: "loading", ready: false, s: 0, c: 0, a: 100 });
          x.ws.serializeAttachment(x.p);
        }
        await this.save();
        this.tellRoom();
        this.send({ t: "load", run: this.r.run });
        await this.wake(LOAD_WAIT);
        break;

      case "loaded":
        if (m.run !== this.r.run || p.state !== "loading") break;
        p.state = "playing";
        put();
        if (this.r.phase === "loading") await this.maybeGo();
        else ws.send(JSON.stringify({ t: "go", run: this.r.run, at: Date.now() }));   // 너무 늦었으면 바로 시작
        break;

      case "score":
        if (m.run !== this.r.run || p.state !== "playing") break;
        Object.assign(p, { s: num(m.s, 0, 1e8) | 0, c: num(m.c, 0, 1e6) | 0, a: num(m.a, 0, 100) });
        put();
        this.send({ t: "score", id: p.id, s: p.s, c: p.c, a: p.a }, p.id);
        break;

      case "done":                                // 끝까지 침 (quit 이면 도중에 나감)
        if (m.run !== this.r.run || (p.state !== "playing" && p.state !== "loading")) break;
        if (m.s !== undefined) Object.assign(p, { s: num(m.s, 0, 1e8) | 0, c: num(m.c, 0, 1e6) | 0, a: num(m.a, 0, 100) });
        p.state = m.quit ? "quit" : "done";
        put();
        this.send({ t: "score", id: p.id, s: p.s, c: p.c, a: p.a, state: p.state });
        this.tellRoom();
        if (this.r.phase === "loading") await this.maybeGo();
        else await this.maybeOver();
        break;
    }
  }

  async maybeGo(force = false) {
    const list = this.all();
    if (!force && list.some((x) => x.p.state === "loading")) return;
    this.r.phase = "playing";
    this.r.endBy = 0;
    await this.save();
    this.send({ t: "go", run: this.r.run, at: Date.now() + LEAD });
    await this.maybeOver();
  }

  // 남은 사람이 다 끝났으면 순위를 알리고 대기실로
  async maybeOver(force = false) {
    if (this.r.phase !== "playing") return;
    const list = this.all();
    const left = list.filter((x) => x.p.state === "playing" || x.p.state === "loading");
    if (left.length && !force) {
      if (!this.r.endBy && list.some((x) => x.p.state === "done")) {
        this.r.endBy = Date.now() + FINISH_WAIT;
        await this.save();
        await this.wake(FINISH_WAIT);
      }
      return;
    }
    const rank = list.map(({ p }) => ({ id: p.id, name: p.name, s: p.s, c: p.c, a: p.a, state: p.state === "done" ? "done" : "quit" }))
      .sort((a, b) => (a.state === "quit") - (b.state === "quit") || b.s - a.s || b.a - a.a);
    this.r.phase = "lobby";
    for (const x of list) { x.p.state = "lobby"; x.p.ready = false; x.ws.serializeAttachment(x.p); }
    await this.save();
    this.send({ t: "over", run: this.r.run, rank });
    this.tellRoom();
  }

  async webSocketClose(ws) { await this.gone(ws); }
  async webSocketError(ws) { await this.gone(ws); }

  async gone(ws) {
    const p = ws.deserializeAttachment();
    if (!p) return;
    ws.serializeAttachment(null);
    try { ws.close(1000, "bye"); } catch {}
    this.seen.delete(p.id);
    const list = this.all();
    if (!list.length) {                           // 빈 방은 아무것도 안 남긴다
      this.r = null;
      await this.ctx.storage.deleteAlarm();
      await this.ctx.storage.deleteAll();
      return;
    }
    this.send({ t: "left", id: p.id, name: p.name });
    this.tellRoom();
    if (this.r.phase === "loading") await this.maybeGo();
    else await this.maybeOver();
  }

  // ---- 시간이 지나면 할 일 (알람은 하나뿐이라 가장 이른 것에 맞춘다)
  async wake(ms) {
    const at = Date.now() + ms;
    const now = await this.ctx.storage.getAlarm();
    if (now === null || now > at) await this.ctx.storage.setAlarm(at);
  }

  async alarm() {
    if (!this.r) return;
    const now = Date.now();
    for (const { ws, p } of this.all()) {
      if (!this.seen.has(p.id)) this.seen.set(p.id, now);
      if (now - this.seen.get(p.id) > SILENT) await this.gone(ws);
    }
    if (!this.r) return;
    if (this.r.phase === "loading" && now >= this.r.goBy - 50) await this.maybeGo(true);
    if (this.r.phase === "playing" && this.r.endBy && now >= this.r.endBy - 50) await this.maybeOver(true);
    if (!this.r) return;
    let next = SILENT;
    if (this.r.phase === "loading") next = Math.min(next, this.r.goBy - now);
    if (this.r.phase === "playing" && this.r.endBy) next = Math.min(next, this.r.endBy - now);
    await this.wake(Math.max(200, next));
  }
}
