// The pane under the agent-prism board while an agent row is selected: that agent's hc
// terminal as text, watch only. While a screen row is selected the board puts
// bash-screen's own pane in this one's place (Take over, 1:2 / 1:1, VNC), so this
// pane shows no screen itself.
import { View, div } from "gpui-kit";
import { v_flex, h_flex } from "gpui-base";
import { hc, theme, checking, nextCommand, shared, setShared, settings, window, run, panes } from "herdr";

// { kind: "agent" | "screen", address, name, screen, users, pids }, set by the board.
const SELECTED = "agent-prism-board.selected";

const HEADER = 26;
const READ_MS = 2000;
const SYNC_MS = 250;
const TEXT_LINE = 16;

export default class Preview extends View {
  init(_props, cx) {
    this.size = null;
    this.key = null; // address of the agent shown
    this.gen = 0; // bumped on every switch; replies of an older one are dropped
    this.text = null; // lines of the terminal's screen
    this.textError = null;
    this.reading = false;
    this.handle = cx.focus_handle();
    if (checking()) return;
    cx.timer.every(READ_MS, (cx) => {
      if (window()?.visible === false) return;
      this.sync(cx);
      this.read(cx);
    });
    // The board's selection arrives through shared state; noticing it costs one comparison.
    cx.timer.every(SYNC_MS, (cx) => {
      const before = this.key;
      this.sync(cx);
      if (this.key !== before) cx.notify();
    });
    cx.spawn(async (_cx) => {
      for (;;) {
        if ((await nextCommand()) === "focus") this.handle.focus();
      }
    });
    this.sync(cx);
  }

  wanted() {
    const sel = shared(SELECTED);
    return sel?.address ? sel : null;
  }

  // Starts over when another agent is selected.
  sync(cx) {
    const w = this.wanted();
    const key = w && w.kind !== "screen" ? w.address : null;
    if (key === this.key) return;
    this.key = key;
    this.gen += 1;
    this.text = null;
    this.textError = null;
    if (key) this.read(cx);
  }

  read(cx) {
    const address = this.key;
    if (this.reading || !address) return;
    this.reading = true;
    const gen = this.gen;
    cx.spawn(async (cx) => {
      let text = null, error = null;
      try {
        const r = await hc(["read", address]);
        if (r.code === 0) text = r.stdout.replace(/\s+$/, "").split("\n");
        else error = (r.stderr || "hc read failed").trim().split("\n")[0];
      } catch (e) {
        error = String(e?.message ?? e);
      }
      this.reading = false;
      if (gen !== this.gen) return;
      const changed = JSON.stringify(text) !== JSON.stringify(this.text) || error !== this.textError;
      if (text) this.text = text;
      this.textError = error;
      if (changed) cx.notify();
    });
  }

  // To the screen this agent drives: the board then puts bash-screen's pane here.
  jump(cx) {
    const sel = shared(SELECTED);
    if (!sel?.screen) return;
    setShared(SELECTED, { ...sel, kind: "screen" });
    this.sync(cx);
    cx.notify();
  }

  terminalBody(t) {
    if (!this.text) {
      return div().p(12).text_size(12).text_color(this.textError ? t.blocked : t.dim)
        .child(this.textError ?? "reading the terminal…");
    }
    const fits = this.size ? Math.max(1, Math.floor((this.size.height - HEADER - 8) / TEXT_LINE)) : 40;
    const lines = this.text.slice(-fits);
    const font = String(settings().font_family ?? "Menlo");
    return v_flex().flex_1().px(8).pt(4).overflow_hidden().font_family(font).text_size(11).text_color(t.foreground)
      .children(lines.map((l) => div().h(TEXT_LINE).flex_none().whitespace_nowrap().overflow_hidden()
        .child(l.length ? l : " ")));
  }

  render(_cx) {
    const t = theme();
    const w = this.wanted();
    const screen = w?.kind === "screen";
    const color = kindColor(screen ? "screen" : "agent", t);
    const tag = div().flex_none().px(6).rounded(4).text_size(11).bg(color).text_color(t.background)
      .child(screen ? "screen" : "agent terminal");
    const header = h_flex().h(HEADER).flex_none().px(8).gap(6).items_center().text_size(12)
      .bg(t.chrome).text_color(t.muted)
      .when(Boolean(w), (el) => el.child(tag))
      .when(Boolean(w) && !screen, (el) => el
        .child(div().flex_none().text_color(t.foreground).child(w.name))
        .child(div().flex_none().text_color(t.muted).child(w.address)))
      .when(screen, (el) => el.child(div().flex_none().text_color(t.foreground).child(String(w.screen))))
      .child(div().flex_1())
      .when(!w, (el) => el.child(div().text_color(t.dim).child("Preview")))
      .when(Boolean(w) && !screen, (el) => el
        .child(div().flex_none().text_color(this.textError ? t.blocked : t.dim)
          .child(this.textError ? "read failed" : "watch only"))
        // This pane only shows; typing to the agent happens in Herdr's own floating view,
        // the same one a click on the agent in the sidebar's tree opens.
        .child(div().id("operate").flex_none().px(6).rounded(4)
          .border(1).border_color(color).text_color(color)
          .hover((st) => st.bg(t.raised))
          .on_click((_e, _cx) => {
            const listed = panes().some((p) => p.terminal === w.address);
            run(listed ? "pane.focus" : "terminal.peek", { terminal: w.address });
          })
          .child("operate ↗")))
      .when(Boolean(w?.screen) && !screen, (el) => el.child(div().id("jump").flex_none().px(6).rounded(4)
        .text_color(kindColor("screen", t))
        .hover((st) => st.bg(t.raised))
        .on_click((_e, cx) => this.jump(cx))
        .child("its screen →")));
    const body = !w
      ? div().p(12).text_size(12).text_color(t.dim).child("Click a row on the board above: an agent's terminal shows here, a screen puts bash-screen's pane here")
      : screen
        ? div().p(12).text_size(12).text_color(t.dim).child("The board is putting bash-screen's pane here…")
        : this.terminalBody(t);
    return v_flex().id("root").size_full().bg(t.background)
      .track_focus(this.handle)
      .on_size_change((size, cx) => { this.size = size; cx.notify(); })
      .child(header)
      .child(body);
  }
}

// Same colours as the board's rows: an agent's terminal, a screen.
function kindColor(kind, t) {
  return kind === "screen" ? (t.ansi6 ?? t.done) : (t.ansi4 ?? t.accent);
}
