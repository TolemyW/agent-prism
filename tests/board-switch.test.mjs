// Unit tests for the board's pane switching, against a simulated Herdr app.
// The app lists a new pane a few ticks after `pane.split`, as the real one does;
// that delay once made an earlier version split 158 times in a few seconds.
// usage: node tests/board-switch.test.mjs
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import assert from "node:assert/strict";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const boardSrc = readFileSync(join(root, "board/mods/agent-prism-board/main.js"), "utf8");
const previewSrc = readFileSync(join(root, "board/mods/agent-prism-preview/main.js"), "utf8");
const BOARD = "agent-prism-board", PREVIEW = "agent-prism-preview";
const TICK = 150; // SETTLE_MS

// ---- a simulated app
function makeApp({ listDelayTicks = 2 } = {}) {
  const app = {
    clock: 1_000_000, tick: 0, panes: [], shared: {}, calls: [], waiting: [], seq: 0, timers: [],
    listDelayTicks,
  };
  app.add = (p) => { app.panes.push({ tab: "tab1", name: null, focused: false, terminal: null, title: "x", ...p }); };
  app.run = (name, args = {}) => {
    app.calls.push([name, args]);
    if (name === "pane.split") {
      const id = `pnew${++app.seq}`;
      app.waiting.push({ at: app.tick + app.listDelayTicks, pane: { pane: id, mod: args.mod, tab: "tab1", props: args.props } });
    } else if (name === "pane.close") {
      app.panes = app.panes.filter((p) => p.pane !== args.pane);
    } else if (name === "pane.focus") {
      for (const p of app.panes) p.focused = p.pane === args.pane;
    } else if (name === "pane.zoom") {
      // A toggle; as in the app, zooming a pane focuses it, and ending the zoom leaves focus there.
      const p = app.panes.find((x) => x.pane === args.pane);
      if (p) {
        p.zoomed = !p.zoomed;
        if (p.zoomed) for (const x of app.panes) x.focused = x === p;
      }
    } else if (name === "pane.rename") {
      const p = app.panes.find((x) => x.pane === args.pane);
      if (p) p.name = args.name;
    }
    return null;
  };
  app.advance = () => {
    app.tick += 1;
    app.clock += TICK;
    // As in the app, a new pane takes the focus when it shows up.
    for (const w of app.waiting.filter((w) => w.at <= app.tick)) {
      for (const p of app.panes) p.focused = false;
      app.add({ ...w.pane, focused: true });
    }
    app.waiting = app.waiting.filter((w) => w.at > app.tick);
  };
  app.splits = () => app.calls.filter(([n]) => n === "pane.split").length;
  app.below = () => app.panes.filter((p) => p.mod === PREVIEW || p.mod === "bash-screen");
  app.focused = () => app.panes.find((p) => p.focused)?.pane;
  return app;
}

function loadBoard(app, kit = {}) {
  const herdr = {
    exec: async () => ({ stdout: "{}", stderr: "", code: 0 }), theme: () => ({}), appHome: () => "/app",
    props: () => ({}), checking: () => false, nextCommand: () => new Promise(() => {}),
    shared: (k) => app.shared[k], setShared: (k, v) => { app.shared[k] = v; return null; },
    run: app.run, window: () => ({ visible: app.visible !== false }), panes: () => app.panes.map((p) => ({ ...p })),
    focused: () => ({ tab: app.shownTab ?? "tab1" }),
  };
  class View {}
  const body = boardSrc
    .replace(/^import .*$/gm, "")
    .replace("export default class Board", "class Board") + "\nreturn { Board, ordered };";
  const { Board, ordered } = new Function("View", "div", "v_flex", "h_flex", ...Object.keys(herdr), body)(
    View, kit.div ?? (() => ({})), kit.v_flex ?? (() => ({})), kit.h_flex ?? (() => ({})), ...Object.values(herdr));
  const board = new Board();
  board.ordered = ordered;
  const cx = { focus_handle: () => ({ focus() {} }), timer: { every(ms, fn) { app.timers.push([ms, fn]); }, after() {} }, spawn() {}, notify() {} };
  board.init({}, cx);
  return board;
}

const realNow = Date.now;
function scenario(name, opts, fn) {
  const app = makeApp(opts);
  Date.now = () => app.clock;
  try {
    app.add({ pane: "pterm", terminal: "t1", focused: true });
    app.add({ pane: "pboard", mod: BOARD });
    app.add({ pane: "ppreview", mod: PREVIEW });
    const board = loadBoard(app);
    board.tasks = [
      { address: "t5", name: "demo-task", screen: "host-a/session-1", state: "waiting" },
      { address: "t6", name: "other-task", screen: null, state: "done" },
    ];
    board.screens = { "host-a/session-1": { users: ["demo-task"] } };
    board.select({ kind: "agent", task: board.tasks[0] });
    const run = (ticks, each, bound = true) => {
      for (let i = 0; i < ticks; i++) {
        each?.(i); app.advance(); board.settle();
        if (bound) assert.ok(app.below().length <= 2, `${name}: ${app.below().length} panes under the board`);
      }
    };
    fn({ app, board, run });
    console.log(`ok    ${name}`);
  } finally {
    Date.now = realNow;
  }
}

// ---- tests
scenario("no switch while the selection needs what is already there", {}, ({ app, run }) => {
  run(40);
  assert.equal(app.splits(), 0);
});

scenario("screen row: one split, old preview closed, bash-screen pane named", { listDelayTicks: 5 }, ({ app, board, run }) => {
  board.select({ kind: "screen", task: board.tasks[0] });
  run(60); // 9 s, with the app listing the new pane 0.75 s late
  assert.equal(app.splits(), 1);
  const below = app.below();
  assert.equal(below.length, 1);
  assert.equal(below[0].mod, "bash-screen");
  assert.ok(below[0].name.startsWith("Screen host-a · session-1 · driven by demo-task"));
  assert.deepEqual(below[0].props, { host: "host-a", session: "session-1" });
  assert.equal(app.panes.length, 3);
});

scenario("back to the agent row: the preview returns, bash-screen pane closed", {}, ({ app, board, run }) => {
  board.select({ kind: "screen", task: board.tasks[0] });
  run(20);
  board.select({ kind: "agent", task: board.tasks[0] });
  run(20);
  assert.equal(app.splits(), 2);
  assert.deepEqual(app.below().map((p) => p.mod), [PREVIEW]);
  assert.equal(app.panes.length, 3);
});

scenario("switching leaves the focus on the terminal the person types in", { listDelayTicks: 3 }, ({ app, board, run }) => {
  assert.equal(app.focused(), "pterm");
  board.select({ kind: "screen", task: board.tasks[0] });
  run(20);
  assert.equal(app.focused(), "pterm");
  board.select({ kind: "agent", task: board.tasks[0] });
  run(20);
  assert.equal(app.focused(), "pterm");
  assert.equal(app.splits(), 2);
});

scenario("focus on the board stays on the board", {}, ({ app, board, run }) => {
  app.run("pane.focus", { pane: "pboard" });
  board.select({ kind: "screen", task: board.tasks[0] });
  run(20);
  assert.equal(app.focused(), "pboard");
});

scenario("focus in the replaced pane moves to the pane in its place", {}, ({ app, board, run }) => {
  app.run("pane.focus", { pane: "ppreview" });
  board.select({ kind: "screen", task: board.tasks[0] });
  run(20);
  assert.equal(app.panes.find((p) => p.focused)?.mod, "bash-screen");
});

scenario("a key held down switches once, at the row where it stops", {}, ({ app, board, run }) => {
  run(10, () => board.move(1)); // moving every tick never settles
  assert.equal(app.splits(), 0);
  run(20);
  assert.ok(app.splits() <= 1);
});

scenario("a pane the app lists only after PENDING_MS: no second split", { listDelayTicks: 30 }, ({ app, board, run }) => {
  board.select({ kind: "screen", task: board.tasks[0] });
  run(200); // 30 s
  assert.equal(app.splits(), 1);
});

scenario("flipping rows all minute: at most 8 splits, then it stops and says so", { listDelayTicks: 1 }, ({ app, board, run }) => {
  run(400, (i) => { if (i % 4 === 0) board.jump(); }); // 60 s, a switch asked for every 0.6 s
  assert.ok(app.splits() <= 8, `splits ${app.splits()}`);
  assert.ok(board.stopped, "stopped is set");
  assert.ok(app.panes.length <= 4);
});

scenario("several of its panes under the board: it stops instead of adding", {}, ({ app, board, run }) => {
  app.add({ pane: "pextra1", mod: PREVIEW });
  app.add({ pane: "pextra2", mod: PREVIEW });
  board.select({ kind: "screen", task: board.tasks[0] });
  run(10, null, false);
  assert.equal(app.splits(), 0);
  assert.ok(board.stopped);
  assert.equal(app.below().length, 1, "the extra ones are closed");
});

scenario("bash-screen panes the CLI opened are not touched", {}, ({ app, board, run }) => {
  app.add({ pane: "pcli", mod: "bash-screen", name: "bash-screen" });
  board.select({ kind: "screen", task: board.tasks[0] });
  run(20);
  assert.ok(app.panes.some((p) => p.pane === "pcli"));
});

scenario("close: the board and only its own panes go", {}, ({ app, board }) => {
  app.add({ pane: "pcli", mod: "bash-screen", name: "bash-screen" });
  board.closePanes();
  assert.deepEqual(app.panes.map((p) => p.pane).sort(), ["pcli", "pterm"]);
});

scenario("the pane list it publishes has no titles or names", {}, ({ app, run }) => {
  run(2);
  const v = app.shared["agent-prism-board.panes"];
  assert.equal(v.count, 3);
  for (const p of v.panes) assert.deepEqual(Object.keys(p).sort(), ["focused", "mod", "pane"]);
});

scenario("a screen pane is published with its screen label only", {}, ({ app, board, run }) => {
  board.select({ kind: "screen", task: board.tasks[0] });
  run(40);
  const v = app.shared["agent-prism-board.panes"];
  const shown = v.panes.filter((p) => p.screen);
  assert.equal(shown.length, 1);
  assert.equal(shown[0].screen, "host-a/session-1");
  assert.deepEqual(Object.keys(shown[0]).sort(), ["focused", "mod", "pane", "screen"]);
  assert.ok(!JSON.stringify(v).includes("driven by"), "the pane name leaked into the published list");
  board.select({ kind: "agent", task: board.tasks[0] });
  run(40);
  assert.equal(app.shared["agent-prism-board.panes"].panes.filter((p) => p.screen).length, 0);
});

scenario("a screen on the default host is published as its session name", {}, ({ app, board, run }) => {
  const task = { address: "t7", name: "third-task", screen: "session-2", state: "idle" };
  board.tasks.push(task);
  board.screens["session-2"] = { users: ["third-task"] };
  board.select({ kind: "screen", task });
  run(40);
  assert.deepEqual(app.shared["agent-prism-board.panes"].panes.filter((p) => p.screen).map((p) => p.screen), ["session-2"]);
});

scenario("a hidden window keeps reading only while a screen pane is under the board", {}, ({ app, board, run }) => {
  const [, every] = app.timers.find(([ms]) => ms === 3000);
  let reads = 0;
  board.refresh = () => { reads++; };
  app.visible = false;
  every({});
  assert.equal(reads, 0, "read with a hidden window and only the preview below");
  board.select({ kind: "screen", task: board.tasks[0] });
  run(40);
  every({});
  assert.equal(reads, 1, "did not read with a hidden window and a screen pane below");
});

// In a hidden tab no pane has the app's focus; the app still gives a new pane that tab's focus.
const hide = (app) => { app.shownTab = "tab2"; app.tabFocus = app.focused(); for (const p of app.panes) p.focused = false; };
const show = (app) => { app.shownTab = undefined; for (const p of app.panes) p.focused = p.pane === app.tabFocus; };

scenario("hidden tab: a screen pane no longer wanted closes at once, nothing is split", {}, ({ app, board, run }) => {
  board.select({ kind: "screen", task: board.tasks[0] });
  run(40);
  const splits = app.splits();
  board.size = { height: 400 };
  hide(app);
  board.select({ kind: "agent", task: board.tasks[0] });
  run(40);
  assert.equal(app.splits(), splits, "split in a hidden tab");
  assert.equal(app.below().length, 0, "the bash-screen pane is still open");
  assert.equal(app.shared["agent-prism-board.panes"].panes.filter((p) => p.screen).length, 0);
  show(app);
  let restored = null;
  run(40, () => { if (board.restore) restored = board.restore.height; });
  assert.equal(restored, 400, "the board's height before the close is not put back");
  assert.equal(app.splits(), splits + 1);
  assert.deepEqual(app.below().map((p) => p.mod), [PREVIEW]);
  assert.equal(app.focused(), "pterm", "focus not given back once the tab is shown");
});

scenario("hidden tab: a preview stays until the tab is shown, then switches", {}, ({ app, board, run }) => {
  hide(app);
  board.select({ kind: "screen", task: board.tasks[0] });
  run(40);
  assert.equal(app.splits(), 0, "split in a hidden tab");
  assert.deepEqual(app.below().map((p) => p.pane), ["ppreview"]);
  show(app);
  run(40);
  assert.equal(app.splits(), 1);
  assert.deepEqual(app.below().map((p) => p.mod), ["bash-screen"]);
  assert.equal(app.focused(), "pterm");
});

// o on a screen row zooms its bash-screen pane; when the zoom ends, focus goes back.
const zoomOn = (app, board, run) => {
  board.select({ kind: "screen", task: board.tasks[0] });
  run(40);
  const screen = app.below()[0].pane;
  board.operateSelected();
  run(2);
  assert.ok(app.panes.find((p) => p.pane === screen).zoomed, "not zoomed");
  assert.equal(app.focused(), screen, "the zoomed pane should have focus while zoomed");
  return screen;
};

scenario("zoom: o again ends it and gives focus back", {}, ({ app, board, run }) => {
  const screen = zoomOn(app, board, run);
  board.operateSelected();
  run(3);
  assert.ok(!app.panes.find((p) => p.pane === screen).zoomed, "o again did not end the zoom");
  assert.equal(app.focused(), "pterm");
});

scenario("zoom: ended by the app (the Zoomed mark, pane.zoom), focus still goes back", {}, ({ app, board, run }) => {
  const screen = zoomOn(app, board, run);
  app.run("pane.zoom", { pane: screen });
  run(3);
  assert.equal(app.focused(), "pterm");
});

scenario("zoom: from the board, focus goes back to the board", {}, ({ app, board, run }) => {
  board.select({ kind: "screen", task: board.tasks[0] });
  run(40);
  app.run("pane.focus", { pane: "pboard" });
  const screen = app.below()[0].pane;
  board.operateSelected();
  run(2);
  app.run("pane.zoom", { pane: screen });
  run(3);
  assert.equal(app.focused(), "pboard");
});

scenario("zoom: a zoom that ends before the board sees it still gives focus back", {}, ({ app, board, run }) => {
  board.select({ kind: "screen", task: board.tasks[0] });
  run(40);
  const screen = app.below()[0].pane;
  board.operateSelected();
  app.run("pane.zoom", { pane: screen }); // ended at once: no tick saw it zoomed
  assert.equal(app.focused(), screen);
  run(10);
  assert.equal(app.focused(), "pterm");
});

scenario("zoom: the screen row going right after a zoom gives focus to the pane before it", {}, ({ app, board, run }) => {
  board.select({ kind: "screen", task: board.tasks[0] });
  run(40);
  const screen = app.below()[0].pane;
  board.operateSelected();
  app.run("pane.zoom", { pane: screen });
  board.select({ kind: "agent", task: board.tasks[0] }); // its label went
  run(40);
  assert.deepEqual(app.below().map((p) => p.mod), [PREVIEW]);
  assert.equal(app.focused(), "pterm", "the new preview took the focus the zoom had put on the screen pane");
});

scenario("zoom: focus moved by the person, or the tab hidden, is left alone", {}, ({ app, board, run }) => {
  let screen = zoomOn(app, board, run);
  app.run("pane.zoom", { pane: screen });
  app.run("pane.focus", { pane: "pboard" });
  run(3);
  assert.equal(app.focused(), "pboard");
  app.run("pane.focus", { pane: "pterm" });
  screen = zoomOn(app, board, run);
  app.run("pane.zoom", { pane: screen });
  app.shownTab = "tab2";
  const before = app.calls.length;
  run(3);
  assert.ok(!app.calls.slice(before).some(([n]) => n === "pane.focus"), "focused a pane in a hidden tab");
});

// ---- the agent row, wide and narrow: elements that remember their styles, and the part of
// flex layout the row uses. The app's own layout is not run here; a character counts 7 px.
const element = (kind) => {
  const el = { kind, style: {}, children: [] };
  return new Proxy(el, { get: (o, k, self) => k in o ? o[k]
    : k === "child" ? (c) => { o.children.push(c); return self; }
    : k === "when" ? (on, f) => on ? f(self) : self
    : (...a) => { o.style[k] = a[0] ?? true; return self; } });
};
const kit = { div: () => element("div"), v_flex: () => element("v"), h_flex: () => element("h") };
const textOf = (el) => el.children.map((c) => typeof c === "string" ? c : textOf(c)).join("");
function layout(line, width) {
  const items = line.children.map((el) => {
    const s = el.style, text = textOf(el);
    const natural = s.w ?? text.length * 7 + (s.px ?? 0) * 2;
    const item = { text, natural, size: s.flex_1 ? 0 : natural, grow: s.flex_1 ? 1 : 0,
      shrink: s.flex_none ? 0 : (s.flex_shrink ?? 1), min: s.truncate || s.min_w === 0 ? 0 : natural };
    item.base = item.size;
    return item;
  });
  const free = () => width - (line.style.gap ?? 0) * (items.length - 1) - items.reduce((n, i) => n + i.size, 0);
  if (free() > 0) for (const i of items) i.size += i.grow ? free() : 0;
  for (let n = 0; n < 20 && free() < -0.01; n++) {
    const open = items.filter((i) => i.shrink && i.size > i.min);
    const weight = open.reduce((n, i) => n + i.shrink * i.base, 0);
    if (!weight) break;
    const over = -free();
    for (const i of open) i.size = Math.max(i.min, i.size - over * i.shrink * i.base / weight);
  }
  return { items, over: Math.max(0, -free()) };
}
const row = (task, width) => {
  const app = makeApp();
  const board = loadBoard(app, kit);
  const line = board.agentRow({ address: "t5", state: "waiting", turn: 7, ctx: 41, since_ms: Date.now() - 60000, ...task }, false, {}).children[0];
  const { items, over } = layout(line, width);
  const at = (text) => items.find((i) => i.text === text);
  return { items, over, texts: items.map((i) => i.text), at, cut: (text) => at(text).size < at(text).natural - 0.5 };
};
const site = { thread: "website-redesign", name: "checkout-form" };
const WHERE = "terminal t5 · turn 7";

{
  const r = row(site, 700);
  assert.deepEqual(r.texts, ["waiting", "website-redesign", "checkout-form", "operate ↗", WHERE, "1m ago", "41%"]);
  for (const text of r.texts) assert.ok(!r.cut(text), `cut in a wide board: ${text}`);
  console.log("ok    wide board: thread, then task, and nothing is cut");
}
{
  const r = row(site, 500);
  assert.ok(r.cut(WHERE));
  for (const text of ["website-redesign", "checkout-form", "1m ago", "41%"]) assert.ok(!r.cut(text), `cut too early: ${text}`);
  console.log("ok    narrower board: address and turn are cut first");
}
{
  const r = row(site, 340);
  assert.ok(r.at(WHERE).size === 0 && r.at("1m ago").size < 5 && r.cut("checkout-form"));
  assert.ok(r.at("checkout-form").size > 10 && !r.cut("website-redesign") && r.over === 0);
  console.log("ok    narrow board: then time, context and the task; the thread is whole");
}
{
  const texts = (task) => row(task, 700).texts.slice(1, 3);
  assert.deepEqual(texts({ thread: "website", name: "website" }), ["website", "operate ↗"]);
  assert.deepEqual(texts({ thread: null, name: "website" }), ["website", "operate ↗"]);
  console.log("ok    a task named like its thread, or without one, shows one name");
}
{
  const { ordered } = loadBoard(makeApp());
  const tasks = [["a1", "a", "running", 9], ["b1", "b", "done", 8], ["c1", "c", "running", 7], ["b2", "b", "waiting", 1],
    ["a2", "a", "unread", 2], ["d1", null, "blocked", 0]].map(([name, thread, state, since_ms]) => ({ name, thread, state, since_ms }));
  assert.deepEqual(ordered(tasks).map((x) => x.name), ["d1", "b2", "b1", "a2", "a1", "c1"]);
  console.log("ok    threads stay together, those that need the person first");
}

// ---- both mods use the same selection key
const key = (src) => src.match(/const SELECTED = "([^"]+)"/)[1];
assert.equal(key(boardSrc), key(previewSrc));
assert.equal(key(boardSrc), "agent-prism-board.selected");
console.log("ok    both mods use the same selection key");
console.log("\nall passed");
