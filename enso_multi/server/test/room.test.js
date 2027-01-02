// 진짜 workerd 로 서버를 켜서 두세 사람이 하는 흐름을 확인한다: npm test
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import WebSocket from "ws";

const PORT = 8799;
let proc;
before(async () => {
  proc = spawn("npx", ["wrangler", "dev", "--port", String(PORT), "--ip", "127.0.0.1",
    "--persist-to", mkdtempSync(join(tmpdir(), "enso-"))], { stdio: "ignore", detached: true });
  for (let i = 0; i < 120; i++) {
    try { if ((await fetch(`http://127.0.0.1:${PORT}/`)).ok) return; } catch {}
    await new Promise((r) => setTimeout(r, 250));
  }
  throw new Error("server did not start");
});
after(() => { try { process.kill(-proc.pid); } catch {} });

const CHART = { hash: "a".repeat(64), size: 10, title: "곡", artist: "가수", diff: "hard", mapper: "나", stars: 5.5, notes: 100 };

class P {
  constructor(q) {
    this.log = [];
    this.waits = [];
    this.ws = new WebSocket(`ws://127.0.0.1:${PORT}/ws?` + new URLSearchParams({ v: 1, game: "0.7.1", ...q }));
    this.ws.on("message", (d) => { this.log.push(JSON.parse(d)); this.check(); });
    this.closed = new Promise((r) => this.ws.on("close", r));
  }
  check() {
    this.waits = this.waits.filter((w) => {
      const i = this.log.findIndex(w.f);
      if (i < 0) return true;
      const m = this.log[i];
      this.log.splice(0, i + 1);
      w.r(m);
      return false;
    });
  }
  get(f, ms = 4000) {
    const g = typeof f === "string" ? (m) => m.t === f : f;
    return new Promise((r, j) => {
      const w = { f: g, r: (m) => { clearTimeout(t); r(m); } };
      const t = setTimeout(() => {
        this.waits = this.waits.filter((x) => x !== w);
        j(new Error("timeout " + f + " " + JSON.stringify(this.log)));
      }, ms);
      this.waits.push(w);
      this.check();
    });
  }
  say(o) { this.ws.send(JSON.stringify(o)); }
}
const inRoom = (n) => (m) => m.t === "room" && m.players.length === n;

async function pair() {
  const a = new P({ name: "에이" });
  const { code, id } = await a.get("hi");
  const b = new P({ name: "비", room: code });
  const ib = (await b.get("hi")).id;
  await a.get(inRoom(2));
  return { a, b, code, ia: id, ib };
}
async function begin({ a, b }) {
  a.say({ t: "pick", chart: CHART, speed: 1.2 });
  a.say({ t: "ping", c: 77 });
  await a.get((m) => m.t === "pong" && m.c === 77);           // 고른 것이 서버에 닿은 뒤에 준비한다 (나중에 닿으면 준비가 풀린다)
  b.say({ t: "ready", on: true, have: true, hash: CHART.hash });
  await a.get((m) => m.t === "room" && m.players[1].ready);
  a.say({ t: "start" });
  return (await Promise.all([a.get("load"), b.get("load")]))[0].run;
}

test("한 판: 방 번호, 준비, 동시에 시작, 점수, 순위", async () => {
  const x = await pair();
  const { a, b, code, ia, ib } = x;
  assert.match(code, /^\d{6}$/);
  a.say({ t: "ping", c: 5 });
  assert.ok(Math.abs((await a.get("pong")).now - Date.now()) < 1000);
  const run = await begin(x);
  a.say({ t: "loaded", run });
  await assert.rejects(a.get("go", 400));                     // 한 명이라도 로딩 중이면 기다린다
  b.say({ t: "loaded", run });
  const [ga, gb] = await Promise.all([a.get("go"), b.get("go")]);
  assert.equal(ga.at, gb.at);
  a.say({ t: "score", run, s: 900000, c: 10, a: 98.5 });
  assert.deepEqual(await b.get("score"), { t: "score", id: ia, s: 900000, c: 10, a: 98.5 });
  a.say({ t: "done", run, s: 800000, c: 90, a: 95 });
  b.say({ t: "done", run, s: 990000, c: 100, a: 99 });
  const over = await a.get("over");
  assert.deepEqual(over.rank.map((r) => [r.id, r.s]), [[ib, 990000], [ia, 800000]]);
  assert.equal((await a.get("room")).phase, "lobby");
  assert.equal(await begin(x), run + 1);                      // 같은 방에서 다음 판
  a.ws.close(); b.ws.close();
});

test("준비 안 했으면 못 시작하고, 방장만 고르고, 곡이 바뀌면 준비가 풀린다", async () => {
  const { a, b, ia } = await pair();
  b.say({ t: "pick", chart: CHART, speed: 1 });
  a.say({ t: "start" });
  await assert.rejects(a.get("load", 400));
  a.say({ t: "pick", chart: CHART, speed: 1 });
  a.say({ t: "start" });
  await assert.rejects(a.get("load", 400));
  b.say({ t: "ready", on: true, have: false, hash: CHART.hash });         // 레벨이 없으면 준비가 안 된다
  await assert.rejects(a.get((m) => m.t === "room" && m.players[1].ready, 400));
  b.say({ t: "ready", on: true, have: true, hash: CHART.hash });
  await a.get((m) => m.t === "room" && m.players[1].ready);
  a.say({ t: "pick", chart: CHART, speed: 1.5 });              // 배속만 바꾸면 준비만 풀리고 레벨은 있는 그대로
  const q = await b.get((m) => m.t === "room" && m.speed === 1.5);
  assert.deepEqual([q.players[1].ready, q.players[1].have], [false, true]);
  a.say({ t: "pick", chart: { ...CHART, hash: "b".repeat(64) }, speed: 1 });
  const r = await b.get((m) => m.t === "room" && m.chart?.hash[0] === "b");
  assert.equal(r.players[1].ready, false);
  assert.equal(r.host, ia);
  a.ws.close(); b.ws.close();
});

test("도중에 끊기거나 나가도 남은 사람은 끝까지 하고 방장이 넘어간다", async () => {
  const x = await pair();
  const { a, b, ia, ib, code } = x;
  const run = await begin(x);
  b.say({ t: "loaded", run });
  a.ws.terminate();                                           // 로딩 중에 방장이 끊김 → 남은 사람만 시작
  assert.equal((await b.get("left")).id, ia);
  await b.get("go");
  const late = new P({ name: "늦음", room: code });
  assert.equal((await late.get("bye")).why, "playing");
  b.say({ t: "done", run, s: 5, c: 1, a: 50 });
  assert.equal((await b.get("over")).rank.length, 1);
  assert.equal((await b.get("room")).host, ib);
  b.ws.close();
});

test("도중에 나간 사람은 점수가 높아도 아래로", async () => {
  const x = await pair();
  const run = await begin(x);
  x.a.say({ t: "loaded", run }); x.b.say({ t: "loaded", run });
  await x.a.get("go");
  x.a.say({ t: "score", run, s: 999999, c: 5, a: 100 });
  x.a.say({ t: "done", run, quit: true });
  x.b.say({ t: "done", run, s: 100, c: 1, a: 20 });
  assert.deepEqual((await x.b.get("over")).rank.map((r) => r.state), ["done", "quit"]);
  x.a.ws.close(); x.b.ws.close();
});

test("못 들어가는 경우: 없는 방, 다른 게임 버전, 다른 프로그램 버전, 꽉 참", async () => {
  const why = async (q) => { const p = new P({ name: "x", ...q }); const m = await p.get("bye"); await p.closed; return m.why; };
  assert.equal(await why({ room: "999999" }), "no_room");
  assert.equal(await why({ room: "12ab" }), "no_room");
  const { a, b, code } = await pair();
  assert.equal(await why({ room: code, game: "0.8.0" }), "game:0.7.1");
  assert.equal(await why({ room: code, v: 2 }), "version");
  const c = new P({ name: "c", room: code }), d = new P({ name: "d", room: code });
  await d.get("hi"); await c.get("hi");
  assert.equal(await why({ room: code }), "full");
  for (const p of [a, b, c, d]) p.ws.close();
  await new Promise((r) => setTimeout(r, 300));
  assert.equal(await why({ room: code }), "no_room");         // 다 나가면 방이 없어진다
});
