// 진짜 workerd 로 서버를 켜서 두세 사람이 하는 흐름을 확인한다: npm test
import { describe, test, before, after } from "node:test";
import assert from "node:assert/strict";
import { spawn, spawnSync } from "node:child_process";
import { mkdtempSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import WebSocket from "ws";

const PORT = 8799, FAST = 8798;                               // FAST 는 기다리는 시간만 줄인 같은 서버
const tmp = mkdtempSync(join(tmpdir(), "enso-"));
const procs = {};
const WIN = process.platform === "win32";

async function serve(port, cwd) {
  procs[port] = spawn(process.execPath, ["node_modules/wrangler/bin/wrangler.js", "dev", "--port", String(port), "--ip", "127.0.0.1", "--inspector-port", String(port + 100),
    "--config", join(cwd, "wrangler.jsonc"), "--persist-to", join(tmp, "db" + port)], { stdio: "ignore", detached: !WIN });
  for (let i = 0; i < 160; i++) {
    try { if ((await fetch(`http://127.0.0.1:${port}/`)).ok) return; } catch {}
    await sleep(250);
  }
  throw new Error("server did not start");
}
function kill({ pid }) {                                      // 서버가 켠 프로그램까지 한꺼번에
  if (WIN) spawnSync("taskkill", ["/T", "/F", "/PID", String(pid)]);
  else try { process.kill(-pid, "SIGKILL"); } catch {}
}
async function stop(port) {
  const gone = new Promise((r) => procs[port].on("exit", r));
  kill(procs[port]);
  await gone;
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

before(async () => {
  mkdirSync(join(tmp, "fast/src"), { recursive: true });
  const code = readFileSync("src/index.js", "utf8").replace(/^const (LOAD_WAIT|SILENT|AWAY|AWAY_LOADING|FINISH_WAIT) = (\d+);/gm,
    (_, name, ms) => `const ${name} = ${ms / 10};`);
  assert.match(code, /AWAY = 4500;/);
  writeFileSync(join(tmp, "fast/src/index.js"), code);
  writeFileSync(join(tmp, "fast/wrangler.jsonc"), readFileSync("wrangler.jsonc"));
  await Promise.all([serve(PORT, process.cwd()), serve(FAST, join(tmp, "fast"))]);
});
after(() => Object.values(procs).forEach(kill));

const CHART = { hash: "a".repeat(64), size: 10, title: "곡", artist: "가수", diff: "hard", mapper: "나", stars: 5.5, notes: 100 };

class P {
  constructor(q, port = PORT, mute = false) {
    this.port = port;
    this.log = [];
    this.bin = [];
    this.waits = [];
    this.ws = new WebSocket(`ws://127.0.0.1:${port}/ws?` + new URLSearchParams({ v: 1, game: "0.7.1", ...q }));
    this.ws.on("message", (d, isBinary) => {
      if (isBinary) return this.bin.push(d);
      const m = JSON.parse(d);
      if (m.t === "hi") Object.assign(this, { id: m.id, code: m.code, key: m.key });
      this.log.push(m);
      this.check();
    });
    this.ws.on("error", () => {});
    this.closed = new Promise((r) => {                        // 닫는 인사가 오면 바로 (TCP 가 끊길 때까지 안 기다린다)
      this.ws.on("open", () => this.ws._receiver.once("conclude", r));
      this.ws.on("close", r);
    });
    if (!mute) {                                              // 게임처럼 가끔 말을 건다
      const t = setInterval(() => this.ws.readyState === 1 && this.say({ t: "ping", c: 0 }), 500);
      this.ws.on("close", () => clearInterval(t));
    }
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
  again(name = "다시") { return new P({ name, room: this.code, key: this.key }, this.port); }
}
const inRoom = (n) => (m) => m.t === "room" && m.players.length === n;
const seat = (i, f) => (m) => m.t === "room" && m.players[i] && f(m.players[i]);

async function pair(port = PORT) {
  const a = new P({ name: "에이" }, port);
  const { code, id } = await a.get("hi");
  const b = new P({ name: "비", room: code }, port);
  const ib = (await b.get("hi")).id;
  await a.get(inRoom(2));
  return { a, b, code, ia: id, ib };
}
async function begin({ a, b }) {
  a.say({ t: "pick", chart: CHART, speed: 1.2 });
  a.say({ t: "ping", c: 77 });
  await a.get((m) => m.t === "pong" && m.c === 77);           // 고른 것이 서버에 닿은 뒤에 준비한다 (나중에 닿으면 준비가 풀린다)
  b.say({ t: "ready", on: true, have: true, hash: CHART.hash });
  await a.get(seat(1, (p) => p.ready));
  a.say({ t: "start" });
  return (await Promise.all([a.get("load"), b.get("load")]))[0].run;
}
async function playing(x) {
  const run = await begin(x);
  x.a.say({ t: "loaded", run }); x.b.say({ t: "loaded", run });
  const go = await x.a.get("go");
  await x.b.get("go");
  return { run, at: go.at };
}
const bye = (...ps) => ps.forEach((p) => p.ws.close());

describe("방", { concurrency: true }, () => {                    // 방이 서로 달라서 한꺼번에 돌려도 된다
  test("한 판: 방 번호, 준비, 동시에 시작, 점수, 순위", async () => {
    const x = await pair();
    const { a, b, code, ia, ib } = x;
    assert.match(code, /^\d{6}$/);
    a.say({ t: "ping", c: 5 });
    assert.ok(Math.abs((await a.get((m) => m.t === "pong" && m.c === 5)).now - Date.now()) < 1000);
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
    bye(a, b);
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
    await assert.rejects(a.get(seat(1, (p) => p.ready), 400));
    b.say({ t: "ready", on: true, have: true, hash: CHART.hash });
    await a.get(seat(1, (p) => p.ready));
    a.say({ t: "pick", chart: CHART, speed: 1.5 });              // 배속만 바꾸면 준비만 풀리고 레벨은 있는 그대로
    const q = await b.get((m) => m.t === "room" && m.speed === 1.5);
    assert.deepEqual([q.players[1].ready, q.players[1].have], [false, true]);
    a.say({ t: "pick", chart: { ...CHART, hash: "b".repeat(64) }, speed: 1 });
    const r = await b.get((m) => m.t === "room" && m.chart?.hash[0] === "b");
    assert.equal(r.players[1].ready, false);
    assert.equal(r.host, ia);
    bye(a, b);
  });

  test("도중에 나가면 남은 사람은 끝까지 하고 방장이 넘어간다", async () => {
    const x = await pair();
    const { a, b, ia, ib, code } = x;
    const run = await begin(x);
    b.say({ t: "loaded", run });
    a.ws.close();                                               // 로딩 중에 방장이 게임을 끔 → 남은 사람만 바로 시작
    assert.equal((await b.get("left")).id, ia);
    await b.get("go");
    const late = new P({ name: "늦음", room: code });            // 치는 중에 들어오면 대기실에서 기다린다
    assert.equal((await late.get("room")).phase, "playing");
    b.say({ t: "done", run, s: 5, c: 1, a: 50 });
    assert.deepEqual((await b.get("over")).rank.map((r) => [r.id, r.name, r.state, !!r.gone]), [[ib, "비", "done", false], [ia, "에이", "left", true]]);
    const r = await late.get((m) => m.t === "room" && m.phase === "lobby");
    assert.equal(r.host, ib);
    late.say({ t: "ready", on: true, have: true, hash: CHART.hash });
    await b.get(seat(1, (p) => p.ready));
    b.say({ t: "start" });                                       // 다음 판은 같이
    const next = (await Promise.all([b.get("load"), late.get("load")]))[0].run;
    for (const p of [b, late]) p.say({ t: "loaded", run: next });
    await Promise.all([b.get("go"), late.get("go")]);
    b.say({ t: "done", run: next, s: 5, c: 1, a: 50 });
    await late.get((m) => m.t === "score" && m.state === "done");
    b.ws.close();                                                // 끝낸 뒤에 먼저 나가면 그 점수로 남고, 지난 판에 나간 사람은 없다
    await late.get("left");
    late.say({ t: "done", run: next, s: 4, c: 1, a: 50 });
    assert.deepEqual((await late.get("over")).rank.map((r) => [r.id, r.s, r.state]), [[ib, 5, "done"], [late.id, 4, "done"]]);
    bye(late);
  });

  test("방장 넘기기: 받은 사람이 곡을 고르고 시작한다", async () => {
    const x = await pair();
    const { a, b, code, ia, ib } = x;
    const host = (id) => (m) => m.t === "room" && m.host === id;
    a.say({ t: "pick", chart: CHART, speed: 1 });
    b.say({ t: "host", to: ib });                               // 방장만 넘길 수 있고, 없는 사람에게는 안 넘어간다
    a.say({ t: "host", to: 99 });
    await assert.rejects(a.get((m) => m.t === "room" && m.host !== ia, 400));
    const c = new P({ name: "씨", room: code });
    const ic = (await c.get("hi")).id;
    a.say({ t: "host", to: ib });
    const r = await c.get(host(ib));
    assert.deepEqual([r.players.map((p) => p.id), r.chart.hash], [[ib, ia, ic], CHART.hash]);
    a.say({ t: "pick", chart: CHART, speed: 2 });
    const hash = "c".repeat(64);
    b.say({ t: "pick", chart: { ...CHART, hash }, speed: 1.5 });
    assert.equal((await c.get((m) => m.t === "room" && m.speed !== 1)).chart.hash, hash);
    for (const p of [a, c]) p.say({ t: "ready", on: true, have: true, hash });
    await b.get((m) => m.t === "room" && m.players.slice(1).every((p) => p.ready));
    b.say({ t: "start" });
    await Promise.all([a, b, c].map((p) => p.get("load")));
    b.say({ t: "host", to: ia });                               // 치는 중에는 안 넘어간다
    await assert.rejects(c.get(host(ia), 400));
    c.ws.terminate();
    bye(a, b);
  });

  test("끊긴 사람에게는 방장을 못 넘긴다", async () => {
    const { a, b, ia, ib } = await pair();
    b.ws.terminate();
    await a.get(seat(1, (p) => p.off));
    a.say({ t: "host", to: ib });
    await assert.rejects(a.get((m) => m.t === "room" && m.host === ib, 400));
    const b2 = b.again();
    await a.get(seat(1, (p) => !p.off));
    a.say({ t: "host", to: ib });
    await b2.get((m) => m.t === "room" && m.host === ib);
    a.ws.close();                                               // 넘기고 나간 뒤에도 방은 그대로
    assert.equal((await b2.get(inRoom(1))).host, ib);
    bye(b2);
  });

  test("도중에 나간 사람은 점수가 높아도 아래로", async () => {
    const x = await pair();
    const { run } = await playing(x);
    x.a.say({ t: "score", run, s: 999999, c: 5, a: 100 });
    x.a.say({ t: "done", run, quit: true });
    x.b.say({ t: "done", run, s: 100, c: 1, a: 20 });
    assert.deepEqual((await x.b.get("over")).rank.map((r) => r.state), ["done", "quit"]);
    bye(x.a, x.b);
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
    bye(a, b, c, d);
    await sleep(300);
    assert.equal(await why({ room: code }), "no_room");         // 다 나가면 방이 없어진다
  });

  test("경기 중에 끊겨도 같은 자리로 돌아와서 끝까지 한다", async () => {
    const x = await pair();
    const { a, b, ib } = x;
    const { run, at } = await playing(x);
    b.say({ t: "score", run, s: 700000, c: 7, a: 90 });
    await a.get("score");
    b.ws.terminate();
    await a.get(seat(1, (p) => p.off && p.state === "playing"));
    a.say({ t: "score", run, s: 111, c: 3, a: 50 });
    await sleep(300);
    const b2 = b.again("비");
    assert.deepEqual(await b2.get("hi"), { t: "hi", id: ib, code: b.code, key: b.key, back: true });
    assert.equal((await b2.get("score")).s, 111);                // 그사이의 점수도 받는다
    assert.equal((await b2.get("go")).at, at);
    await a.get(seat(1, (p) => !p.off));
    b2.say({ t: "done", run, s: 900000, c: 9, a: 95 });
    a.say({ t: "done", run, s: 800000, c: 9, a: 95 });
    assert.deepEqual((await b2.get("over")).rank.map((r) => [r.id, r.state]), [[ib, "done"], [a.id, "done"]]);
    assert.ok(!JSON.stringify(b2.log).includes(a.key));          // 남의 열쇠는 아무에게도 안 보인다
    bye(a, b2);
  });

  test("끊긴 줄 모르는 옛 연결이 남아 있어도 돌아올 수 있다", async () => {
    const x = await pair();
    const { run } = await playing(x);
    const b2 = x.b.again();
    assert.equal((await b2.get("hi")).back, true);
    assert.equal(await x.b.closed, 4003);
    await sleep(200);
    b2.say({ t: "score", run, s: 5, c: 1, a: 10 });
    assert.equal((await x.a.get("score")).s, 5);
    bye(x.a, b2);
  });

  test("대기실에서 끊기면 준비는 남고, 돌아올 때까지 시작을 못 한다", async () => {
    const { a, b } = await pair();
    a.say({ t: "pick", chart: CHART, speed: 1 });
    await b.get((m) => m.t === "room" && m.chart);
    b.say({ t: "ready", on: true, have: true, hash: CHART.hash });
    await a.get(seat(1, (p) => p.ready));
    b.ws.terminate();
    await a.get(seat(1, (p) => p.off && p.ready));
    a.say({ t: "start" });
    await assert.rejects(a.get("load", 400));
    const b2 = b.again();
    await b2.get(seat(1, (p) => p.ready && !p.off));
    a.say({ t: "start" });
    await Promise.all([a.get("load"), b2.get("load")]);
    bye(a, b2);
  });

  test("로딩 중에 끊기면 잠깐만 기다리고 시작하고, 늦게 돌아온 사람도 바로 시작한다", async () => {
    const x = await pair(FAST);
    const run = await begin(x);
    x.b.ws.terminate();
    x.a.say({ t: "loaded", run });
    await assert.rejects(x.a.get("go", 300));
    const { at } = await x.a.get("go", 2000);
    const b2 = x.b.again();
    assert.equal((await b2.get("load")).run, run);
    assert.equal((await b2.get("go")).at, at);
    b2.say({ t: "loaded", run });
    await b2.get("go");
    bye(x.a, b2);
  });

  test("안 돌아오면: 대기실에서는 자리를 비우고, 경기는 기다렸다가 끝내고, 늦은 결과는 순위에 넣는다", async () => {
    const x = await pair(FAST);
    const { run } = await playing(x);
    x.b.ws.terminate();
    x.a.say({ t: "done", run, s: 500, c: 1, a: 50 });
    const over = await x.a.get("over", 6000);
    assert.deepEqual(over.rank.map((r) => r.state), ["done", "left"]);
    const b2 = x.b.again();
    assert.equal((await b2.get("over")).run, run);
    b2.say({ t: "done", run, s: 900, c: 1, a: 50 });
    assert.deepEqual((await x.a.get("over")).rank.map((r) => [r.id, r.s]), [[x.ib, 900], [x.ia, 500]]);
    b2.ws.terminate();
    assert.equal((await x.a.get("left", 8000)).id, x.ib);
    await x.a.get(inRoom(1));
    x.a.ws.terminate();                                         // 모두 끊긴 방도 시간이 지나면 없어진다
    await sleep(6500);
    assert.equal((await x.a.again().get("bye")).why, "no_room");
  });

  test("아무 말이 없으면 끊긴 것으로 본다", async () => {
    const a = new P({ name: "에이" }, FAST);
    const b = new P({ name: "비", room: (await a.get("hi")).code }, FAST, true);
    await a.get(inRoom(2));
    assert.equal(await b.closed, 4002);
    await a.get(seat(1, (p) => p.off));
    bye(a, b);
  });

  test("레벨 보내기: 없는 사람이 달라고 하면 있는 사람에게 가고, 조각은 그 사람에게만 간다", async () => {
    const { a, b, code, ia, ib } = await pair();
    const c = new P({ name: "c", room: code });
    await c.get("hi");
    a.say({ t: "pick", chart: CHART, speed: 1 });
    await b.get((m) => m.t === "room" && m.chart);
    b.say({ t: "ask", hash: CHART.hash });
    assert.deepEqual(await a.get("ask"), { t: "ask", hash: CHART.hash, from: ib });
    a.say({ t: "files", to: ib, hash: CHART.hash, files: [["hard.enso", 10]] });
    assert.equal((await b.get("files")).from, ia);
    const detail = { t: "files", to: ib, run: 3, n: [310, 20, 4, 6], dp: 245 };
    a.say(detail);
    assert.deepEqual(await b.get("files"), { ...detail, from: ia });
    b.say({ t: "ask", to: ia, hash: CHART.hash, f: 0, o: 0, n: 200000 });
    await a.get("ask");
    const part = Buffer.alloc(200016, 7);
    part.writeUInt32LE(ib, 0);
    a.ws.send(part);
    b.say({ t: "get", p: 50 });
    assert.deepEqual(await a.get("get"), { t: "get", id: ib, p: 50 });
    await sleep(200);
    assert.deepEqual([b.bin.length, c.bin.length], [1, 0]);
    assert.ok(b.bin[0].equals(part));
    a.ws.terminate();                                           // 보내던 사람이 끊기면 빈 목록이 와서 다시 찾는다
    await b.get(seat(0, (p) => p.off));
    b.say({ t: "ask", to: ia, hash: CHART.hash, f: 0, o: 0, n: 1 });
    assert.deepEqual((await b.get("files")).files, []);
    bye(b, c);
  });
});

test("경기 중에 서버가 다시 켜져도 같은 자리로 돌아온다", async () => {
  const x = await pair(FAST);
  const { run } = await playing(x);
  await stop(FAST);
  await serve(FAST, join(tmp, "fast"));
  const [a, b] = [x.a.again("에이"), x.b.again("비")];
  assert.deepEqual([(await a.get("hi")).id, (await b.get("hi")).id], [x.ia, x.ib]);
  await a.get((m) => m.t === "room" && m.players.every((p) => !p.off));
  a.say({ t: "done", run, s: 1, c: 1, a: 1 });
  b.say({ t: "done", run, s: 2, c: 1, a: 1 });
  assert.deepEqual((await a.get("over")).rank.map((r) => r.id), [x.ib, x.ia]);
  bye(a, b);
});
