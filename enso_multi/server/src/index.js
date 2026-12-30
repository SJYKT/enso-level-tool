// ENSO 같이 하기: 방 번호로 모여서 점수를 주고받는 작은 중계 서버 (Cloudflare Workers + Durable Objects).
// 방 하나 = Room 하나. 판정은 각자 PC 에서 하고, 여기서는 방 상태와 메시지만 전한다.
// 잠깐 끊긴 사람의 자리는 남겨 두고, 같은 열쇠(key)로 다시 들어오면 하던 자리로 돌려보낸다.
import { DurableObject } from "cloudflare:workers";

const VERSION = "0.3.0";
const PROTOCOL = 1;
const MAX_PLAYERS = 4;
const MAX_MESSAGE = 4096;
const MAX_CHUNK = 300000;     // 레벨 파일 조각 하나
const LOAD_WAIT = 25000;      // 로딩이 늦는 사람을 이만큼까지 기다린다
const LEAD = 1500;            // 다 모인 뒤 시작할 때까지 (모두에게 도착할 시간)
const SILENT = 30000;         // 이만큼 아무 말이 없으면 끊긴 것으로 본다 (게임은 5초마다 ping)
const AWAY = 45000;           // 대기실에서 끊긴 사람의 자리를 남겨 두는 시간 (경기 중에는 끝날 때까지)
const AWAY_LOADING = 8000;    // 로딩 중에 끊긴 사람은 이만큼만 기다리고 먼저 시작한다
const FINISH_WAIT = 30000;    // 첫 사람이 끝난 뒤 나머지를 기다리는 시간

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname !== "/ws") return new Response(`ENSO multi server is running. (${VERSION})\n`);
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
const inPlay = (p) => p.state === "playing" || p.state === "loading";
const row = (p) => ({ id: p.id, name: p.name, s: p.s, c: p.c, a: p.a });

export class Room extends DurableObject {
  constructor(ctx, env) {
    super(ctx, env);
    this.seen = new Map();                        // 잠들었다 깨면 비어 있고, 그때부터 다시 센다
    ctx.blockConcurrencyWhile(async () => {
      this.r = (await ctx.storage.get("room")) || null;
      if (!this.r) return;
      const here = new Set();
      for (const ws of this.socks()) {            // 점수는 저장소 대신 소켓에 적어 둔다
        const a = ws.deserializeAttachment(), p = this.player(a.id);
        here.add(a.id);
        if (p && a.s !== undefined) Object.assign(p, { s: a.s, c: a.c, a: a.a });
      }
      for (const p of this.r.players) if (!p.off && !here.has(p.id)) p.off = Date.now();   // 서버가 다시 켜져서 끊긴 사람
    });
  }

  save() { return this.ctx.storage.put("room", this.r); }

  // ---- 사람: r.players 의 순서가 들어온 순서이고 맨 앞이 방장. 소켓에는 {id, 점수} 만 붙인다. off = 끊긴 시각 (0 이면 연결됨)
  socks() { return this.ctx.getWebSockets().filter((ws) => ws.readyState === 1 && ws.deserializeAttachment()); }
  sock(id) { return this.socks().find((ws) => ws.deserializeAttachment().id === id); }
  player(id) { return this.r?.players.find((p) => p.id === id); }
  who(ws) { const a = ws.deserializeAttachment(); return a ? this.player(a.id) : undefined; }

  async claim(code) {
    if (this.r && (this.r.players.length || Date.now() - this.r.claimed < 10000)) return false;
    this.r = { code, claimed: Date.now(), next: 1, phase: "lobby", run: 0, goBy: 0, goAt: 0, endBy: 0,
      chart: null, speed: 1, game: "", last: null, players: [] };
    await this.save();
    return true;
  }

  async fetch(request) {
    const q = new URL(request.url).searchParams;
    const game = text(q.get("game"), 16), key = q.get("key");
    if (+q.get("v") !== PROTOCOL) return refuse("version");
    if (!this.r || (!this.r.players.length && q.get("room"))) return refuse("no_room");
    let p = key ? this.r.players.find((x) => x.key === key) : undefined;
    const back = !!p;
    if (!p) {
      if (this.r.players.length >= MAX_PLAYERS) return refuse("full");
      if (this.r.players.length && game !== this.r.game) return refuse("game:" + this.r.game);
      if (!this.r.players.length) this.r.game = game;
      p = { id: this.r.next++, key: crypto.randomUUID(), name: "", ready: false, have: false, state: "lobby", s: 0, c: 0, a: 100, off: 0 };
      this.r.players.push(p);
    }
    p.name = text(q.get("name"), 16) || "플레이어 " + p.id;
    p.off = 0;
    if (this.r.endBy && !this.r.players.some((x) => x.state === "done")) this.r.endBy = 0;
    const old = this.sock(p.id);                  // 게임 쪽만 끊긴 줄 아는 옛 연결은 버린다
    if (old) this.cut(old, 4003, "again");
    const [client, server] = Object.values(new WebSocketPair());
    this.ctx.acceptWebSocket(server);
    server.serializeAttachment({ id: p.id, s: p.s, c: p.c, a: p.a });
    this.seen.set(p.id, Date.now());
    await this.save();
    const tell = (o) => server.send(JSON.stringify(o));
    tell({ t: "hi", id: p.id, code: this.r.code, key: p.key, back });
    this.tellRoom();
    if (back) {                                   // 끊긴 사이에 놓친 것
      if (p.state === "loading") tell({ t: "load", run: this.r.run });
      if (this.r.phase !== "lobby") {
        for (const x of this.r.players) if (x !== p) tell({ t: "score", id: x.id, s: x.s, c: x.c, a: x.a, state: x.state });
        if (this.r.goAt) tell({ t: "go", run: this.r.run, at: this.r.goAt });
      } else if (this.r.last) tell({ t: "over", ...this.r.last });
    }
    await this.wake();
    return new Response(null, { status: 101, webSocket: client });
  }

  cut(ws, code, why) {
    ws.serializeAttachment(null);
    try { ws.close(code, why); } catch {}
  }

  send(o, except = 0) {
    const s = JSON.stringify(o);
    for (const ws of this.socks()) if (ws.deserializeAttachment().id !== except) try { ws.send(s); } catch {}
  }

  tellRoom() {
    const { phase, run, chart, speed, players } = this.r;
    this.send({ t: "room", phase, run, host: players[0]?.id ?? 0, chart, speed,
      players: players.map((p) => ({ id: p.id, name: p.name, ready: p.ready, have: p.have, state: p.state, off: !!p.off, get: p.get })) });
  }

  async webSocketMessage(ws, data) {
    const p = this.who(ws);
    if (!p) return this.cut(ws, 4001, "bad");
    this.seen.set(p.id, Date.now());
    if (typeof data !== "string") return this.pass(data);
    if (data.length > MAX_MESSAGE) return;
    let m;
    try { m = JSON.parse(data); } catch { return; }
    if (!m || typeof m !== "object") return;
    const isHost = p === this.r.players[0];
    const lobby = this.r.phase === "lobby";
    const put = () => ws.serializeAttachment({ id: p.id, s: p.s, c: p.c, a: p.a });
    const score = () => Object.assign(p, { s: num(m.s, 0, 1e8) | 0, c: num(m.c, 0, 1e6) | 0, a: num(m.a, 0, 100) });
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
        for (const x of this.r.players) {
          x.ready = false;
          x.have = x === p || (same && x.have);
          if (!same) x.get = undefined;
        }
        await this.save();
        this.tellRoom();
        break;
      }

      case "ready":                               // hash 가 지금 곡과 다르면 늦게 온 대답이라서 무시
        if (!lobby || !this.r.chart || m.hash !== this.r.chart.hash) break;
        p.have = !!m.have;
        p.ready = !!m.on && p.have;
        if (p.have) p.get = undefined;
        await this.save();
        this.tellRoom();
        break;

      // ---- 레벨 보내기: 없는 사람(ask)이 있는 사람에게 파일 목록과 조각을 달라고 한다. 조각은 pass() 로 바로 넘긴다.
      case "ask": {
        const has = m.to ? this.player(m.to) : this.r.players.find((x) => x !== p && x.have && !x.off);
        const to = has && !has.off && this.sock(has.id);
        if (to) to.send(JSON.stringify({ ...m, from: p.id }));
        else ws.send(JSON.stringify({ t: "files", hash: m.hash, from: 0, files: [] }));
        break;
      }
      case "files":                               // 모르는 칸도 그대로 넘긴다: 결과의 판정 수와 DP 도 이 길로 간다
        this.sock(m.to)?.send(JSON.stringify({ ...m, from: p.id }));
        break;
      case "get":                                 // 얼마나 받았는지 (%)
        p.get = num(m.p, 0, 100) | 0;
        this.send({ t: "get", id: p.id, p: p.get }, p.id);
        break;

      case "host": {                              // 방장 넘기기
        const to = this.player(m.to);
        if (!isHost || !lobby || !to || to.off) break;
        this.r.players = [to, ...this.r.players.filter((x) => x !== to)];
        await this.save();
        this.tellRoom();
        break;
      }

      case "start":
        if (!isHost || !lobby || !this.r.chart || !this.r.players.every((x) => x === p || (x.ready && !x.off))) break;
        Object.assign(this.r, { phase: "loading", run: this.r.run + 1, goBy: Date.now() + LOAD_WAIT, goAt: 0, endBy: 0, last: null, gone: [] });
        for (const x of this.r.players) Object.assign(x, { state: "loading", ready: false, s: 0, c: 0, a: 100 });
        for (const w of this.socks()) w.serializeAttachment({ id: w.deserializeAttachment().id, s: 0, c: 0, a: 100 });
        await this.save();
        this.tellRoom();
        this.send({ t: "load", run: this.r.run });
        await this.wake();
        break;

      case "loaded":
        if (m.run !== this.r.run || p.state !== "loading") break;
        p.state = "playing";
        await this.save();
        if (this.r.phase === "loading") await this.maybeGo();
        else ws.send(JSON.stringify({ t: "go", run: this.r.run, at: Date.now() }));   // 너무 늦었으면 바로 시작
        break;

      case "score":
        if (m.run !== this.r.run || p.state !== "playing") break;
        score();
        put();
        this.send({ t: "score", id: p.id, s: p.s, c: p.c, a: p.a }, p.id);
        break;

      case "done": {                              // 끝까지 침 (quit 이면 도중에 나감)
        if (m.run !== this.r.run) break;
        const late = this.r.last?.rank.find((x) => x.id === p.id && x.state !== "done" && x.state !== "quit");
        if (late) {                               // 순위가 나온 뒤에 늦게 온 결과도 넣어 준다
          if (!m.quit) score();
          Object.assign(late, m.quit ? { state: "quit" } : { s: p.s, c: p.c, a: p.a, state: "done" });
          this.sort(this.r.last.rank);
          await this.save();
          this.send({ t: "over", ...this.r.last });
        }
        if (!inPlay(p)) break;
        if (m.s !== undefined) score();
        p.state = m.quit ? "quit" : "done";
        put();
        await this.save();
        this.send({ t: "score", id: p.id, s: p.s, c: p.c, a: p.a, state: p.state });
        this.tellRoom();
        if (this.r.phase === "loading") await this.maybeGo();
        else await this.maybeOver();
        break;
      }

      case "leave":
        this.cut(ws, 1000, "bye");
        await this.gone(p);
        break;
    }
  }

  // 레벨 파일 조각: 앞 4바이트가 받을 사람 번호
  pass(data) {
    if (data.byteLength < 16 || data.byteLength > MAX_CHUNK) return;
    try { this.sock(new DataView(data).getUint32(0, true))?.send(data); } catch {}
  }

  async maybeGo(force = false) {
    const now = Date.now();
    if (!force && this.r.players.some((p) => p.state === "loading" && !(p.off && now >= p.off + AWAY_LOADING - 50))) return this.wake();
    Object.assign(this.r, { phase: "playing", goAt: now + LEAD, endBy: 0 });
    await this.save();
    this.send({ t: "go", run: this.r.run, at: this.r.goAt });
    await this.maybeOver();
  }

  sort(rank) {
    rank.sort((a, b) => (a.state !== "done") - (b.state !== "done") || b.s - a.s || b.a - a.a);
  }

  // 남은 사람이 다 끝났으면 순위를 알리고 대기실로
  async maybeOver(force = false) {
    if (this.r.phase !== "playing") return;
    const all = this.r.players, left = all.filter(inPlay);    // 치는 중에 들어온 사람(lobby)은 대기실에서 기다린다
    if (left.length && !force) {
      if (!this.r.endBy && (all.some((p) => p.state === "done") || left.every((p) => p.off))) {
        this.r.endBy = Date.now() + FINISH_WAIT;
        await this.save();
      }
      return this.wake();
    }
    const rank = all.filter((p) => p.state !== "lobby").map((p) => ({ ...row(p), state: inPlay(p) ? (p.off ? "left" : "late") : p.state }));
    rank.push(...(this.r.gone || []));
    this.sort(rank);
    this.r.phase = "lobby";
    this.r.last = { run: this.r.run, rank };
    for (const p of all) {
      p.state = "lobby";
      p.ready = false;
      if (p.off) p.off = Date.now();              // 끊긴 사람도 돌아와서 결과를 볼 수 있게 자리를 새로 센다
    }
    await this.save();
    this.send({ t: "over", ...this.r.last });
    this.tellRoom();
    await this.wake();
  }

  async webSocketClose(ws, code) {
    const p = this.who(ws);
    this.cut(ws, 1000, "bye");
    if (p) await ([1000, 1001, 1005].includes(code) ? this.gone(p) : this.away(p));     // 인사하고 닫았으면 나간 것
  }
  async webSocketError(ws) {
    const p = this.who(ws);
    this.cut(ws, 1011, "error");
    if (p) await this.away(p);
  }

  // 끊김: 자리는 남겨 둔다
  async away(p) {
    if (p.off) return;
    p.off = Date.now();
    await this.save();
    this.tellRoom();
    if (this.r.phase === "loading") await this.maybeGo();
    else await this.maybeOver();
    await this.wake();
  }

  // 나감. 하던 판의 순위에는 남긴다 (gone 을 모르는 옛 게임에서는 끊긴 사람으로 보인다)
  async gone(p) {
    this.seen.delete(p.id);
    this.r.players = this.r.players.filter((x) => x !== p);
    if (!this.r.players.length) return this.end();
    if (this.r.phase !== "lobby" && p.state !== "lobby") (this.r.gone ||= []).push({ ...row(p), ...(inPlay(p) ? { state: "left", gone: true } : { state: p.state }) });
    await this.save();
    this.send({ t: "left", id: p.id, name: p.name });
    this.tellRoom();
    if (this.r.phase === "loading") await this.maybeGo();
    else await this.maybeOver();
  }

  async end() {                                   // 빈 방은 아무것도 안 남긴다
    this.r = null;
    await this.ctx.storage.deleteAlarm();
    await this.ctx.storage.deleteAll();
  }

  // ---- 시간이 지나면 할 일 (알람은 하나뿐이라 가장 이른 것에 맞춘다)
  async wake() {
    if (!this.r) return;
    const now = Date.now(), t = [now + SILENT];
    for (const p of this.r.players) if (p.off) t.push(p.off + (this.r.phase === "loading" ? AWAY_LOADING : AWAY));
    if (this.r.phase === "loading") t.push(this.r.goBy);
    if (this.r.phase === "playing" && this.r.endBy) t.push(this.r.endBy);
    const at = Math.max(now + 200, Math.min(...t.filter((x) => x > now - 1000)));
    const set = await this.ctx.storage.getAlarm();
    if (set === null || set > at) await this.ctx.storage.setAlarm(at);
  }

  async alarm() {
    const now = Date.now();
    for (const ws of this.r ? this.socks() : []) {
      const p = this.who(ws);
      if (!p) { this.cut(ws, 4001, "bad"); continue; }
      if (!this.seen.has(p.id)) this.seen.set(p.id, now);
      if (now - this.seen.get(p.id) > SILENT) {
        this.cut(ws, 4002, "silent");
        await this.away(p);
      }
    }
    for (const p of this.r ? [...this.r.players] : []) {
      if (!p.off && !this.sock(p.id)) await this.away(p);
      if (this.r.phase === "lobby" && p.off && now >= p.off + AWAY - 50) await this.gone(p);
      if (!this.r) return;
    }
    if (!this.r) return;
    if (this.r.phase === "loading") await this.maybeGo(now >= this.r.goBy - 50);
    else if (this.r.phase === "playing") await this.maybeOver(!!this.r.endBy && now >= this.r.endBy - 50);
    await this.wake();
  }
}
