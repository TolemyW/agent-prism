// The router's task board. Each agent the router started (an hc terminal with the
// label router=1) is a row; under an agent that drives a bash-screen session
// (label screen=<host>/<session>) an indented row stands for that screen. The row
// selected goes into shared state. Under the board the board keeps one pane for
// it: for an agent row the agent-prism-preview pane (the terminal, watch only),
// for a screen row bash-screen's own pane on that screen (Take over, 1:2 / 1:1,
// VNC). Switching puts the one in the other's place.
// Data comes from board-data.py, which install.sh puts beside this file; it reads
// hc, TASKS.md and `bash-screen board`, and leaves out the terminals' titles and
// command lines. The records directory is the prop `records` (open.sh gives it),
// else the agent-prism config.
import { View, div } from "gpui-kit";
import { v_flex, h_flex } from "gpui-base";
import { exec, theme, appHome, props, checking, nextCommand, shared, setShared, run, window, panes, focused } from "herdr";

const INTERVAL_MS = 3000;
const HEADER = 26;
const AGENT_ROW = 42;
const SCREEN_ROW = 24;
const INDENT = 64; // where names start: right of the state pill
// { kind: "agent" | "screen", address, name, screen, users }: what the preview shows.
const SELECTED = "agent-prism-board.selected";
// Every pane this board recognises goes by one of these names: rename them together.
const BOARD = "agent-prism-board";
const PREVIEW = "agent-prism-preview";
// The panes of the board's tab, for watching from outside (shared.json): ids and mods only.
const PANES_KEY = "agent-prism-board.panes";
// After asking for a pane under the board where there was none, wait this long before asking again.
const OPENING_MS = 5000;
// The selection must stay this long before the pane under the board is switched,
// so holding a key down does not open a pane for every row passed.
const SETTLE_MS = 150;
// How long a split may take to show its pane, and how many splits a minute at most.
const PENDING_MS = 3000;
// After o zooms the screen pane: how long the app may take to list the zoom.
const ZOOM_SEEN_MS = 800;
const SPLITS_MS = 60000;
const SPLITS_MOST = 8;
// How long to wait for the board's new height after a switch.
const RESTORE_MS = 1500;
// bash-screen panes the board put under itself are named this way; others are not touched.
const SCREEN_NAME = "Screen ";

// The screen label (<host>/<session>, or <session> on the default host) a
// bash-screen pane the board named shows; null for any other pane.
function screenOf(p) {
  if (p.mod !== "bash-screen" || !String(p.name ?? "").startsWith(SCREEN_NAME)) return null;
  const [host, session] = String(p.name).slice(SCREEN_NAME.length).split(" · ");
  if (!session) return null;
  return host === "default host" ? session : `${host}/${session}`;
}

// Order and look of each state; the first three need the person.
const STATES = {
  blocked: { rank: 0, label: "blocked", color: (t) => t.blocked, needs: true },
  waiting: { rank: 1, label: "waiting", color: (t) => t.ansi3 ?? t.blocked, needs: true },
  failed: { rank: 1, label: "failed", color: (t) => t.blocked, needs: true },
  unread: { rank: 2, label: "unread", color: (t) => t.accent, needs: false },
  running: { rank: 3, label: "running", color: (t) => t.working, needs: false },
  done: { rank: 4, label: "done", color: (t) => t.done, needs: false },
  ended: { rank: 5, label: "ended", color: (t) => t.dim, needs: false },
};

// The two kinds of thing the preview can show, each with its own colour; the
// preview pane uses the same ones in its title.
function kindColor(kind, t) {
  return kind === "screen" ? (t.ansi6 ?? t.done) : (t.ansi4 ?? t.accent);
}

export default class Board extends View {
  init(_props, cx) {
    this.tasks = [];
    this.screens = {};
    this.pids = {}; // pid -> task name, for bash-screen's agent names
    this.error = null;
    this.at = null; // when the data was read, ms
    this.busy = false;
    this.asked = 0; // when a pane under the board was last asked for where there was none
    this.placed = null; // key of what was last put under the board
    this.settling = null; // { key, since } of a selection waiting to be put there
    this.pending = null; // a split asked for, until the new pane shows up
    this.reopen = null; // { height }: a pane under the board closed in a hidden tab, to put back once shown
    this.zoom = null; // { back, screen, seen, at }: a zoom made by o, until it ends and focus goes back
    this.splits = []; // when the last splits were asked for
    this.stopped = null; // why switching stopped, after too many splits
    this.size = null; // of the board's pane
    this.restore = null; // { pane, height, at }: the board's height before a switch
    this.handle = cx.focus_handle();
    if (checking()) return;
    cx.timer.every(INTERVAL_MS, (cx) => {
      // A hidden window still reads while a bash-screen pane is under the board:
      // that pane keeps looking at its session (which starts it again if it was
      // stopped), so a screen row whose label went must still take it away.
      if (window()?.visible === false && !this.belowPanes().some((p) => p.mod === "bash-screen")) return;
      this.refresh(cx);
    });
    cx.timer.every(SETTLE_MS, (_cx) => this.settle());
    // A minute-level clock for the durations, without reading again.
    cx.timer.every(15000, (cx) => cx.notify());
    cx.spawn(async (cx) => {
      for (;;) {
        // Key commands, also reachable with `herdr-app do agent-prism-board.<command>`.
        const c = await nextCommand();
        if (c === "focus") this.handle.focus();
        else if (c === "close") this.closePanes();
        else if (c === "down") this.move(1);
        else if (c === "up") this.move(-1);
        else if (c === "jump" || c === "toggle") this.jump();
        else if (c === "preview") { this.asked = 0; this.stopped = null; this.splits = []; this.openPreview(); }
        else if (c === "operate") this.operateSelected();
        cx.notify();
      }
    });
    // With the prop `preview` (open.sh gives it), the board keeps a preview pane under itself.
    if ((props() ?? {}).preview) cx.timer.after(300, (_cx) => this.openPreview());
    this.refresh(cx);
  }

  // This copy's pane: the board pane in the shown tab, else the first one.
  ownPane() {
    const all = panes().filter((p) => p.mod === BOARD);
    const tab = focused()?.tab;
    return all.find((p) => p.focused) ?? all.find((p) => p.tab === tab) ?? all[0];
  }

  // The panes under the board that the board put there: its preview, or the
  // bash-screen pane it named. A bash-screen pane the CLI opened is not one of them.
  belowPanes(own = this.ownPane()) {
    if (!own) return [];
    return panes().filter((p) => p.tab === own.tab && (p.mod === PREVIEW
      || (p.mod === "bash-screen" && String(p.name ?? "").startsWith(SCREEN_NAME))));
  }

  hasPreview() {
    return this.belowPanes().length > 0;
  }

  // What the selection needs under the board: the preview for an agent row,
  // bash-screen's pane on the screen for a screen row. The bash-screen pane is
  // named after the screen and who drives it, which its title bar shows.
  wantedBelow() {
    const sel = shared(SELECTED);
    if (sel?.kind !== "screen" || !sel.screen) return { mod: PREVIEW, key: PREVIEW };
    const label = String(sel.screen);
    const slash = label.indexOf("/");
    const host = slash > 0 ? label.slice(0, slash) : "";
    const session = slash > 0 ? label.slice(slash + 1) : label;
    const users = sel.users?.length ? sel.users : [sel.name];
    const head = `${SCREEN_NAME}${host || "default host"} · ${session} · `;
    const name = head + `${users.length > 1 ? "shared by" : "driven by"} ${users.join(", ")}`
      + " (Enter on the board: back to the agent)";
    return { mod: "bash-screen", props: host ? { host, session } : { session }, head, name, key: name };
  }

  // Called every SETTLE_MS: finishes a switch under way, or starts one once the
  // selection has stayed the same for SETTLE_MS.
  settle() {
    if (checking()) return;
    this.publishPanes();
    if (this.restore) this.fixHeight();
    if (this.zoom) this.watchZoom();
    if (this.pending) { this.finish(); return; }
    const key = this.wantedBelow().key;
    if (key === this.placed) { this.settling = null; return; }
    if (this.settling?.key !== key) { this.settling = { key, since: Date.now() }; return; }
    if (Date.now() - this.settling.since >= SETTLE_MS) this.placeBelow(false);
  }

  // Puts what the selection needs under the board. The new pane is split off the
  // pane there, which then closes (in finish()), so the new one takes its place
  // and size. With nothing there, a pane is split off the board only when
  // `create` (a click, a key, the start with the prop `preview`), at most once in
  // OPENING_MS. Never more than one split at a time, and at most SPLITS_MOST in
  // SPLITS_MS: past that the board stops switching and says so in its header.
  placeBelow(create) {
    if (this.pending || this.stopped) return;
    const own = this.ownPane();
    if (!own) return;
    const want = this.wantedBelow();
    const [cur, ...extra] = this.belowPanes(own);
    for (const p of extra) run("pane.close", { pane: p.pane });
    // More than one or two of its own panes under the board means something went wrong:
    // stop switching instead of adding to them.
    if (extra.length > 1) {
      this.stopped = "too many panes under the board; switching stopped, press r to retry";
      return;
    }
    if (cur && cur.mod === want.mod && (want.mod === PREVIEW || String(cur.name ?? "").startsWith(want.head))) {
      if (want.name && cur.name !== want.name) run("pane.rename", { pane: cur.pane, name: want.name });
      this.placed = want.key;
      return;
    }
    // In a tab that is not shown, a split takes that tab's focus, and the board
    // cannot see which pane had it to give it back: switching waits until the tab
    // is shown. A bash-screen pane that is no longer wanted closes at once, since
    // it keeps looking at its session and so starts it again once it is stopped;
    // what is selected takes its place when the tab is shown.
    if (this.tabHidden(own)) {
      if (cur?.mod === "bash-screen") {
        run("pane.close", { pane: cur.pane });
        this.reopen = { height: this.size?.height ?? null };
        this.placed = null;
      }
      return;
    }
    if (!cur && !this.reopen) {
      if (!create || Date.now() - this.asked < OPENING_MS) return;
      this.asked = Date.now();
    }
    const now = Date.now();
    this.splits = this.splits.filter((at) => now - at < SPLITS_MS);
    if (this.splits.length >= SPLITS_MOST) {
      this.stopped = "switched too often; switching stopped, press r to retry";
      return;
    }
    this.splits.push(now);
    const reopen = Boolean(this.reopen);
    const height = this.reopen?.height ?? this.size?.height ?? null;
    this.reopen = null;
    this.pending = {
      want, own: own.pane, old: cur?.pane ?? null, at: now, height, reopen,
      before: new Set(panes().map((p) => p.pane)),
      // The app focuses a new pane; finish() gives focus back to the pane that had it.
      // Focus a zoom made by o put on the pane being replaced goes back to where it was before.
      refocus: this.zoomBack(panes().find((p) => p.focused)?.pane ?? null, cur?.pane),
    };
    run("pane.split", { direction: "down", pane: (cur ?? own).pane, mod: want.mod, ...(want.props ? { props: want.props } : {}) });
    this.finish();
  }

  // The app lists a new pane a moment after the split: once it is there, name it
  // and close the pane it replaces. Gives up after PENDING_MS, leaving what is
  // there, and does not try again for the same selection.
  finish() {
    const p = this.pending;
    const fresh = panes().find((x) => !p.before.has(x.pane) && x.mod === p.want.mod);
    if (!fresh) {
      if (Date.now() - p.at >= PENDING_MS) { this.pending = null; this.placed = p.want.key; }
      return;
    }
    this.pending = null;
    if (p.want.name) run("pane.rename", { pane: fresh.pane, name: p.want.name });
    if (p.old) run("pane.close", { pane: p.old });
    // Focus goes back where it was (usually the terminal the person types in), unless
    // it was in the pane just replaced: then the new pane in its place keeps it.
    if (p.refocus && p.refocus !== p.old && p.refocus !== fresh.pane) run("pane.focus", { pane: p.refocus });
    this.placed = p.want.key;
    // The closed pane's room goes to the board above it: move the border back.
    // After a pane closed in a hidden tab, the board had all of it: the same.
    if ((p.old || p.reopen) && p.height) this.restore = { pane: p.own, height: p.height, at: Date.now() };
  }

  // The board's tab is not the one the app shows.
  tabHidden(own) {
    const tab = focused()?.tab;
    return tab != null && tab !== own.tab;
  }

  // Once the board has grown by the closed pane's room, gives that back to the
  // pane under it, so the switch leaves both where they were. Once only.
  fixHeight() {
    const r = this.restore;
    const h = this.size?.height;
    if (h != null) {
      const diff = Math.round(h - r.height);
      if (Math.abs(diff) >= 2) {
        this.restore = null;
        run("pane.resize", { pane: r.pane, direction: diff > 0 ? "up" : "down", px: Math.abs(diff) });
        return;
      }
    }
    if (Date.now() - r.at > RESTORE_MS) this.restore = null;
  }

  // A click or key: make sure a pane is under the board. Switching it to what is
  // selected is left to settle(), so a key held down switches once.
  openPreview() {
    if (!this.hasPreview()) this.placeBelow(true);
  }

  // `herdr-app do agent-prism-board.close`: closes the board and the pane under it.
  closePanes() {
    for (const own of panes().filter((p) => p.mod === BOARD)) {
      for (const p of this.belowPanes(own)) run("pane.close", { pane: p.pane });
      run("pane.close", { pane: own.pane });
    }
  }

  // board-data.py [records]: without the prop, the script reads the agent-prism config.
  dataArgs() {
    const records = (props() ?? {}).records;
    return [`${appHome()}/mods/${BOARD}/board-data.py`, ...(records ? [String(records)] : [])];
  }

  // Publishes the board tab's panes, so a person or script can watch their number.
  // Only ids, mods, focus and, for a bash-screen pane the board named, the screen
  // label it shows (bin/screen-stop.py waits for it to go): no titles, names or command lines.
  publishPanes() {
    const own = this.ownPane();
    const list = own ? panes().filter((p) => p.tab === own.tab).map((p) => {
      const screen = screenOf(p);
      return { pane: p.pane, mod: p.mod ?? null, focused: Boolean(p.focused), ...(screen ? { screen } : {}) };
    }) : [];
    const value = { count: list.length, panes: list, splits: this.splits.length, stopped: this.stopped };
    if (JSON.stringify(value) !== JSON.stringify(shared(PANES_KEY))) setShared(PANES_KEY, { ...value, at: Date.now() });
  }

  refresh(cx) {
    if (this.busy) return;
    this.busy = true;
    cx.spawn(async (cx) => {
      let tasks = this.tasks, screens = this.screens, pids = this.pids, error = null;
      try {
        const r = await exec("python3", this.dataArgs(), { timeout: 20000 });
        const reply = parse(r.stdout.trim());
        if (reply?.ok) { tasks = reply.tasks; screens = reply.screens ?? {}; pids = reply.pids ?? {}; }
        else error = (reply?.error || r.stderr || "board-data.py failed").trim().split("\n")[0];
      } catch (e) {
        error = String(e?.message ?? e);
      }
      tasks = ordered(tasks);
      const changed = JSON.stringify([tasks, screens]) !== JSON.stringify([this.tasks, this.screens])
        || error !== this.error;
      this.tasks = tasks;
      this.screens = screens;
      this.pids = pids;
      this.error = error;
      this.at = Date.now();
      this.busy = false;
      this.keepSelection();
      this.publishPanes();
      if (changed) cx.notify();
    });
  }

  // Every row, in order: an agent, then the screen it drives, if any.
  lines() {
    const out = [];
    for (const task of this.tasks) {
      out.push({ kind: "agent", task });
      if (task.screen) out.push({ kind: "screen", task });
    }
    return out;
  }

  // The selection as the preview needs it.
  select(line) {
    const task = line.task;
    const users = task.screen ? (this.screens[task.screen]?.users ?? [task.name]) : [];
    setShared(SELECTED, {
      kind: line.kind, address: task.address, name: task.name, screen: task.screen ?? null, users, pids: this.pids,
    });
  }

  // The row that is selected now, or -1.
  selectedIndex(lines) {
    const sel = shared(SELECTED);
    return lines.findIndex((l) => l.kind === (sel?.kind ?? "agent") && l.task.address === sel?.address);
  }

  // A task restarted in a new terminal keeps its name, not its address; a task that
  // no longer has a screen falls back to its agent row; with nothing left, the first row.
  keepSelection() {
    const lines = this.lines();
    if (!lines.length) return;
    const sel = shared(SELECTED);
    const kind = sel?.kind ?? "agent";
    const line = lines.find((l) => l.kind === kind && l.task.address === sel?.address)
      ?? lines.find((l) => l.kind === kind && l.task.name === sel?.name)
      ?? lines.find((l) => l.kind === "agent" && l.task.name === sel?.name)
      ?? lines[0];
    const want = { kind: line.kind, address: line.task.address, screen: line.task.screen ?? null };
    const users = line.task.screen ? (this.screens[line.task.screen]?.users ?? []) : [];
    if (sel?.kind !== want.kind || sel?.address !== want.address || (sel?.screen ?? null) !== want.screen
      || JSON.stringify(sel?.users ?? []) !== JSON.stringify(users)
      || JSON.stringify(sel?.pids ?? {}) !== JSON.stringify(this.pids)) this.select(line);
  }

  move(by) {
    const lines = this.lines();
    if (!lines.length) return;
    const i = this.selectedIndex(lines);
    this.select(lines[Math.max(0, Math.min(lines.length - 1, i < 0 ? 0 : i + by))]);
    this.openPreview();
  }

  // Opens the agent in Herdr's own floating view, where the person can type to it:
  // the same as a click on it in the sidebar's agent tree. The board sends nothing
  // to the terminal itself.
  operate(address) {
    const listed = panes().some((p) => p.terminal === address);
    run(listed ? "pane.focus" : "terminal.peek", { terminal: address });
  }

  // The selected row's way to act: an agent row opens the agent's floating view; a
  // screen row makes the bash-screen pane under the board fill the tab. The board
  // is hidden then; the app's "Zoomed" chip at the top brings the panes back.
  operateSelected() {
    const sel = shared(SELECTED);
    if (!sel?.address) return;
    if (sel.kind !== "screen" || !sel.screen) { this.operate(sel.address); return; }
    if (this.wantedBelow().key !== this.placed) this.placeBelow(true);
    const pane = this.belowPanes().find((p) => p.mod === "bash-screen");
    if (!pane) return;
    // o again while it fills the tab: back to how it was (watchZoom() gives focus back).
    if (pane.zoomed) { run("pane.zoom", { pane: pane.pane }); return; }
    // The app focuses the zoomed pane, which is the point of o. Remember where focus was,
    // to give it back when the zoom ends, whichever way (o, the app's "Zoomed" mark, pane.zoom).
    this.zoom = { back: panes().find((p) => p.focused)?.pane ?? null, screen: pane.pane, seen: false, at: Date.now() };
    run("pane.zoom", { pane: pane.pane });
  }

  // The pane to give focus back to after a switch that replaces `old`: `focus`, unless
  // that is the screen pane a zoom made by o focused; then the pane before the zoom.
  zoomBack(focus, old) {
    const z = this.zoom;
    if (!z || !old || z.screen !== old || focus !== old) return focus;
    this.zoom = null;
    return z.back && panes().some((p) => p.pane === z.back) ? z.back : focus;
  }

  // Called every SETTLE_MS while a zoom made by o is on: once the screen pane is no
  // longer zoomed, focus goes back to the pane that had it before. Only when the focus
  // is still on the screen pane (the person has not moved it) and the board's tab is shown.
  watchZoom() {
    const z = this.zoom;
    const now = panes();
    const screen = now.find((p) => p.pane === z.screen);
    if (!screen) { this.zoom = null; return; }
    if (screen.zoomed) { z.seen = true; return; }
    // The app lists the zoom a moment late, and a short zoom can end before it is
    // ever listed: past ZOOM_SEEN_MS, not zoomed counts as ended either way.
    if (!z.seen && Date.now() - z.at < ZOOM_SEEN_MS) return;
    this.zoom = null;
    const own = this.ownPane();
    if (!z.back || z.back === z.screen || !own || this.tabHidden(own)) return;
    if (!screen.focused || !now.some((p) => p.pane === z.back)) return;
    run("pane.focus", { pane: z.back });
  }

  // Between an agent and the screen it drives.
  jump() {
    const sel = shared(SELECTED);
    const task = this.tasks.find((x) => x.address === sel?.address);
    if (!task?.screen) return;
    this.select({ kind: sel.kind === "screen" ? "agent" : "screen", task });
    this.openPreview();
  }

  key(event, cx) {
    const k = event.key;
    if (event.modifiers.platform) return;
    if (k === "down" || k === "j") this.move(1);
    else if (k === "up" || k === "k") this.move(-1);
    else if (k === "enter" || k === "space") this.jump();
    else if (k === "r") { this.stopped = null; this.splits = []; this.refresh(cx); }
    else if (k === "o") this.operateSelected();
    cx.notify();
  }

  // How a row shows that the preview below is showing it: the selected background
  // and a bar on the left in the colour of what is shown.
  frame(el, id, kind, selected, t, onClick) {
    return el.id(id).flex_none().px(8).border_l(3)
      .border_color(selected ? kindColor(kind, t) : "#00000000")
      .bg(selected ? t.selected : t.background)
      .hover((st) => st.bg(selected ? t.selected : t.hover))
      .on_click((_e, cx) => { this.handle.focus(); onClick(); this.openPreview(); cx.notify(); });
  }

  agentRow(task, selected, t) {
    const s = STATES[task.state] ?? STATES.ended;
    const color = s.color(t);
    const age = task.since_ms ? fmt(Date.now() - task.since_ms) : "";
    const time = task.state === "running" ? `for ${age}` : age ? `${age} ago` : "";
    const second = task.state === "running" || task.state === "blocked"
      ? (task.doing || task.result || "")
      : (task.result || task.doing || "");
    // Filled when the person is needed, outlined otherwise.
    const pill = div().flex_none().w(56).px(4).rounded(4).text_size(11).border(1).border_color(color)
      .flex().justify_center()
      .when(s.needs, (el) => el.bg(color).text_color(t.background))
      .when(!s.needs, (el) => el.text_color(color))
      .when(task.state === "running", (el) => el.loop("opacity", { from: 0.45, to: 1, period: 1200 }))
      .child(s.label);
    // The thread says which project this is, so it comes first and is never cut. When the
    // row is too narrow, address and turn go first, then time and context, then the name.
    const thread = task.thread || task.name;
    const where = [`terminal ${task.address}`, task.turn != null ? `turn ${task.turn}` : null].filter(Boolean).join(" · ");
    return this.frame(v_flex().h(AGENT_ROW).justify_center().gap(2), `agent-${task.address}`, "agent", selected, t,
      () => this.select({ kind: "agent", task }))
      .child(h_flex().gap(8).items_center().text_size(12)
        .child(pill)
        .child(div().flex_none().text_color(t.foreground).when(s.needs, (el) => el.font_semibold()).child(thread))
        .when(thread !== task.name, (el) => el.child(div().flex_shrink(1).min_w(0).truncate().text_color(t.muted).child(task.name)))
        .child(div().id(`operate-${task.address}`).flex_none().px(6).rounded(4).text_size(11)
          .border(1).border_color(kindColor("agent", t)).text_color(kindColor("agent", t))
          .hover((st) => st.bg(t.raised))
          .on_click((_e, cx) => {
            cx.stop_propagation();
            this.select({ kind: "agent", task });
            this.operate(task.address);
            cx.notify();
          })
          .child("operate ↗"))
        .child(div().flex_1().min_w(0).truncate().text_color(t.dim).child(where))
        .child(div().flex_shrink(1000).min_w(0).w(72).truncate().text_color(task.state === "running" ? t.working : t.dim).child(time))
        .child(div().flex_shrink(1000).min_w(0).w(40).truncate().text_color(ctxColor(task.ctx, t)).child(task.ctx != null ? `${task.ctx}%` : "")))
      .child(div().pl(INDENT).text_size(12).truncate()
        .text_color(task.state === "running" ? t.muted : t.dim).child(second));
  }

  screenRow(task, selected, t) {
    const info = this.screens[task.screen] ?? {};
    const host = info.host ?? task.screen.split("/")[0];
    const session = info.session ?? task.screen.split("/").slice(1).join("/");
    const others = (info.users ?? []).filter((n) => n !== task.name);
    let last;
    if (info.busy) last = `now: ${info.busy}`;
    else if (info.last) last = `last: ${info.last.who ?? "?"} ${info.last.what ?? ""} · ${ago(info.last.ago)} ago`;
    else if (info.error) last = "cannot read the action log";
    else if (info.running === false) last = "the session is not running";
    else last = "no action in the last hour";
    const color = kindColor("screen", t);
    return this.frame(h_flex().h(SCREEN_ROW).items_center().gap(8).text_size(12), `screen-${task.address}`, "screen",
      selected, t, () => this.select({ kind: "screen", task }))
      .child(div().flex_none().w(INDENT - 8).text_color(t.dim).flex().justify_end().child("└"))
      .child(div().flex_none().px(4).rounded(4).text_size(11).border(1).border_color(color).text_color(color)
        .child("screen"))
      .child(div().flex_none().text_color(t.foreground).child(`${host} · ${session}`))
      .child(div().flex_none().text_color(t.dim).child(`driven by ${task.name}`))
      .when(others.length > 0, (el) => el.child(div().flex_none().px(4).rounded(4).text_size(11)
        .bg(t.ansi3 ?? t.raised).text_color(t.background).child(`shared with ${others.join(", ")}`)))
      .child(div().flex_1().truncate().text_color(info.last?.ok === false ? t.blocked : t.dim).child(last));
  }

  render(_cx) {
    const t = theme();
    const sel = shared(SELECTED);
    const counts = {};
    for (const x of this.tasks) counts[x.state] = (counts[x.state] ?? 0) + 1;
    const needs = (counts.blocked ?? 0) + (counts.waiting ?? 0) + (counts.failed ?? 0);
    const summary = [
      needs ? `${needs} need you` : null,
      counts.unread ? `${counts.unread} unread` : null,
      counts.running ? `${counts.running} running` : null,
      counts.done ? `${counts.done} done` : null,
    ].filter(Boolean).join(" · ");
    const header = h_flex().h(HEADER).flex_none().px(8).gap(8).items_center().text_size(12)
      .bg(t.chrome).text_color(t.muted)
      .child(div().text_color(t.foreground).child("Tasks"))
      .child(div().flex_1().truncate().text_color(needs ? (t.ansi3 ?? t.blocked) : t.muted).child(summary))
      .child(div().text_color(this.error ? t.blocked : t.dim)
        .child(this.error ? "read failed" : this.at ? clock(this.at) : "reading…"))
      .when(Boolean(this.stopped), (el) => el.child(div().text_color(t.blocked).child(this.stopped)))
      // The preview pane was closed: a way to get it back.
      .when(!checking() && !this.hasPreview(), (el) => el.child(div().id("open-preview").px(6).rounded(4)
        .text_color(t.foreground).bg(t.raised).hover((st) => st.bg(t.hover))
        .on_click((_e, cx) => { this.asked = 0; this.openPreview(); cx.notify(); })
        .child("Open preview")));
    const rows = this.lines().map((l) => {
      const selected = (sel?.kind ?? "agent") === l.kind && sel?.address === l.task.address;
      return l.kind === "agent" ? this.agentRow(l.task, selected, t) : this.screenRow(l.task, selected, t);
    });
    const body = this.error && !this.tasks.length
      ? div().p(12).text_size(12).text_color(t.blocked).child(this.error)
      : !this.tasks.length
        ? div().p(12).text_size(12).text_color(t.dim).child(this.at ? "The router has no agents running" : "reading…")
        : v_flex().id("rows").flex_1().overflow_y_scrollbar().children(rows);
    const help = v_flex().flex_none().px(8).py(3).gap(1).text_size(11).text_color(t.dim)
      .child(h_flex().h(16).gap(6).items_center()
        .child(div().flex_none().text_color(kindColor("agent", t)).child("agent"))
        .child(div().flex_none().child("one per row; indented under it, the"))
        .child(div().flex_none().text_color(kindColor("screen", t)).child("screen"))
        .child(div().flex_1().truncate().child("it drives · ↑↓ move · Enter jumps between the two")))
      .child(div().h(16).truncate()
        .child("Agent: its terminal below, watch only; o opens it to type in. Screen: bash-screen's pane below (Take over, 1:2 / 1:1); o zooms it, \"Zoomed\" at the top ends that"));
    return v_flex().id("root").size_full().bg(t.background)
      .track_focus(this.handle)
      .on_size_change((size, _cx) => { this.size = size; })
      .on_key_down((event, cx) => this.key(event, cx))
      .child(header).child(body).child(help);
  }
}

function rank(task) {
  return (STATES[task.state] ?? STATES.ended).rank;
}

// Tasks of one thread together; threads, and the tasks in each, by who needs the person
// most, then by what changed last.
function ordered(tasks) {
  const first = (a, b) => rank(a) - rank(b) || (b.since_ms ?? 0) - (a.since_ms ?? 0);
  const threads = new Map();
  for (const task of [...tasks].sort(first)) {
    const key = task.thread || task.name;
    threads.set(key, [...(threads.get(key) ?? []), task]);
  }
  return [...threads.values()].flat(); // a Map keeps the order in which its keys came
}

function ctxColor(ctx, t) {
  if (ctx == null) return t.dim;
  if (ctx >= 60) return t.blocked;
  if (ctx >= 45) return t.ansi3 ?? t.muted;
  return t.dim;
}

function fmt(ms) {
  const s = Math.max(0, Math.floor(ms / 1000));
  if (s < 60) return `${s}s`;
  if (s < 3600) return `${Math.floor(s / 60)}m`;
  if (s < 86400) return `${Math.floor(s / 3600)}h${Math.floor((s % 3600) / 60)}m`;
  return `${Math.floor(s / 86400)}d`;
}

function ago(seconds) {
  const s = Number(seconds) || 0;
  if (s < 60) return `${s}s `;
  if (s < 3600) return `${Math.floor(s / 60)}m `;
  return `${Math.floor(s / 3600)}h `;
}

function clock(ms) {
  return new Date(ms).toLocaleTimeString([], { hour12: false });
}

function parse(text) {
  try {
    return JSON.parse(text);
  } catch (_e) {
    return null;
  }
}
