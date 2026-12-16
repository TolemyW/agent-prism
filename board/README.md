# 任务看板（Herdr 应用插件）

只支持 Herdr：看板是 Herdr 应用的插件，显示的是 Herdr Core（`hc`）的终端。`AGENT_PRISM_RUNTIME` 是别的运行时，`install.sh` 和 `open.sh` 会报错并停下（原因见 `docs/runtimes.md`）。

放在 router 终端右侧的两个窗格：

- **上：任务看板**（插件 `agent-prism-board`），每 3 秒刷新。分两级：
  - **agent 行**：router 派出的每个 agent（`hc ls --label router=1` 里的一个终端）一行。配置项 `AGENT_PRISM_BOARD_HIDE` 里列的任务名、带标签 `board=hide` 的终端不列（比如正在改看板的那个 agent）。
  - **屏幕行**：缩进在 agent 行下面，表示这个 agent 操作的 bash-screen 屏幕（来自终端标签 `screen=<主机>/<会话>`）。没有这个标签的 agent 就没有屏幕行。几个 agent 共用一块屏幕时，每个 agent 下面都列出来，并标「共用：<另一个 agent>」。
- **下：点哪行就显示哪个**，同一个位置、同样大小，不开新标签页、不多出窗格：
  - 点 agent 行：插件 `agent-prism-preview`，显示这个 agent 的 hc 终端屏幕（`hc read`，纯文本，只读）。标题前是蓝色标签「agent 终端」，右边有「在浮窗里操作 ↗」和「看它操作的屏幕 →」。
  - 点屏幕行：**bash-screen 自己的插件窗格**（和 agent 用 bash-screen 时自动弹出的是同一个插件），定位到这台主机、这个会话，带它原有的 Take over / Hand back、1:2 / 1:1、VNC。窗格名写「屏幕 <主机> · <会话> · 由 <agent> 操作（看板上按 Enter 回到 agent）」。

正在显示的那一行有选中底色和左边一条竖线，颜色和下面的标签一样（蓝色 = agent，青色 = 屏幕）。

## 怎么换窗格，以及防止窗格失控的保护

看板每 0.15 秒看一次选中的是什么；选中的行停住 0.15 秒后，在下面那个窗格里再往下分出要显示的窗格，**等应用列出新窗格后**才关掉旧的，再把看板和新窗格之间的边框挪回原处。按住 ↓ 连续走过几行，只在停下的那一行换一次。

应用列出新窗格有延迟。早先一版没等新窗格出现就判断「下面没有窗格」，0.15 秒一次地重复分窗，几秒内开出了上百个窗格。现在的保护：

1. 同时只换一个：分窗后到新窗格出现之前不再分窗；3 秒还没出现就放弃这一次，同一个选中不再重试。
2. 1 分钟内最多换 8 次，超过就停止自动切换，看板标题栏出红字，按 r 恢复。
3. 看板下面出现两个以上它自己的窗格时，关掉多余的并停止自动切换（同样按 r 恢复）。
4. 焦点不动：应用会把焦点给新分出的窗格；换完后看板把焦点还给原来有焦点的窗格（通常是 router 终端，人正在里面打字）。原来有焦点的正是被换掉的窗格时，焦点留给顶替它的新窗格。看板所在的标签页没在显示时不分窗：那时分窗会抢走这个标签页的焦点，而看板看不到原来是哪个窗格有焦点、还不回去；要换的窗格等标签页显示出来再换。只有不再需要的 bash-screen 窗格当场关掉（见下一条），标签页显示后再在原位置、按原来的高度开回预览。
5. 屏幕行消失要及时换走：bash-screen 窗格每 1.5 秒看一次会话，看一个停掉的会话会把它重新启动。看板窗口隐藏时平常不刷新，但下面开着 bash-screen 窗格时照常每 3 秒刷新，标签去掉后照样换走。停会话用 `bin/screen-stop.py`（先去标签、等窗格换走、再停、再复查），不要在窗格还开着时直接 `bash-screen stop`。
6. 看板只认这几种窗格：插件名 `agent-prism-board`、`agent-prism-preview`，以及名字以「屏幕 」开头的 `bash-screen` 窗格。bash-screen 命令行自己弹出的窗格不碰。这些名字都是 `main.js` 顶部的常量；改名时要一起改，`tests/board-switch.test.mjs` 会检查。

`tests/board-switch.test.mjs` 用模拟的应用（新窗格延迟几拍才列出）覆盖上面几条。

**盯窗格数量**：看板把它所在标签页的窗格写进共享状态 `agent-prism-board.panes`（只有窗格 ID、插件名、是否有焦点，看板开的 bash-screen 窗格再加一个 `screen`，值是它显示的 `<主机>/<会话>`；没有标题和命令行），从外面读 `~/.config/herdr-app/shared.json` 就能看：

```sh
python3 -c 'import json,os; d=json.load(open(os.path.expanduser("~/.config/herdr-app/shared.json"))); print(d.get("agent-prism-board.panes"))'
```

数量异常增多时，`board/close.sh` 关掉看板再查。

## 安装、打开、关闭、卸载

```sh
board/install.sh            # 把两个插件装进 ${HERDR_APP_HOME:-~/.config/herdr-app}/mods/，应用即时加载，不用重启
board/open.sh [终端]         # 在该终端右侧打开看板，看板自己在下面分出预览；默认是当前所在的 hc 终端
board/close.sh              # 关掉看板和它下面的窗格
board/uninstall.sh          # 关掉看板并删掉插件；bash-screen 自己的插件不动
```

- `install.sh` 把 `board-data.py` 和 `lib/prism_config.py` 一起复制进 `agent-prism-board` 插件目录，装好的插件不依赖本仓库放在哪；改了 `board/` 或 `lib/prism_config.py` 要重跑。
- 改名前的旧插件（`router-board`、`router-board-preview`、`router-board-frame`）：`install.sh` 先关掉旧看板，再删掉它们。旧的共享状态键（`router-board.*`）留在 `shared.json` 里，不影响使用。
- 记录目录里的用法：根目录 `install.sh <记录目录> --board` 会装插件，并在 `<记录目录>/board/` 放 `open.sh`、`close.sh` 两个薄包装（原来有同名的别的文件时，`board/` 先整个改名成 `board.bak-<日期>/`）。在 router 的 Claude Code 里：`! <记录目录>/board/open.sh`。
- 需要 bash-screen 的插件 `bash-screen` 已装进应用（bash-screen 的 Herdr 应用安装会装上），否则屏幕行下面什么也没有。

**记录目录从哪来**：`open.sh` 把 `$AGENT_PRISM_RECORDS`（记录目录里的包装会设好）作为插件属性 `records` 传给看板；看板把它作为参数交给 `board-data.py`；没有这个属性时，`board-data.py` 读 agent-prism 的配置文件。应用里执行的程序不一定继承 shell 的环境变量，所以配置文件这一层是必要的。

看板带 `preview` 属性时（`open.sh` 给的），启动时会在自己下面分出一个窗格。下面没有窗格时，标题栏右边出现「打开预览」按钮；点任务或按 ↑↓ 时也会补开。每 5 秒最多补开一次。

## 按键和命令

- 点一行：下面显示它。
- 先点一下看板让它拿到键盘，然后：↑↓ 或 j/k 移动；Enter 或空格在 agent 和它操作的屏幕之间跳；o 操作选中的那一行（agent 行打开应用自带的浮窗，屏幕行放大 bash-screen 窗格）；r 立即刷新（也解除自动切换的停止）。
- 放大后看板被藏起来，按键到不了看板。还原：点顶上的「Zoomed」，或命令行 `herdr-app do pane.zoom '{"pane":"<bash-screen 窗格 ID>"}'`（`pane.zoom` 是开关，再发一次就还原；窗格 ID 在共享状态 `agent-prism-board.panes` 里）。看板在放大时再收到 o（`operate`）也会还原，但放大后看板被藏起来，应用多半不再把按键和命令送给它（实测放大后 0.3 秒发 `operate` 被回 `unknown command`；当时人是否已切走没能排除）。
- 焦点：放大时应用把焦点给 bash-screen 窗格（按 o 就是要操作屏幕）。无论从哪条路还原，看板都把焦点还给放大之前有焦点的窗格（从看板按 o 就回看板）。看板每 0.15 秒看一次窗格是否还在放大，所以「Zoomed」标记和 `pane.zoom` 也能发现。还原前人已经把焦点挪到别处，或看板所在标签页没在显示时，不动焦点。

同样的操作可以从命令行发。**只送到正在显示的看板**：看板所在的标签页没在显示时，应用会回 `unknown command`，什么也不做。

```sh
herdr-app do agent-prism-board.down     # 下一行；up 上一行
herdr-app do agent-prism-board.jump     # 在 agent 和它的屏幕之间跳
herdr-app do agent-prism-board.operate  # 操作选中的那一行（同 o）
herdr-app do agent-prism-board.preview  # 下面没有窗格就开一个
herdr-app do agent-prism-board.close    # 关掉看板和它下面的窗格（close.sh 就是这一句）
```

## 看板上有什么

**agent 行**有两行字：

1. 状态、任务名、`agent · 终端 t7`、`线程 <slug>`、第几轮、时长、上下文占用。
2. 在跑 / 卡审批时：当前动作（agent 上报的状态文字）；其他状态：`TASKS.md` 里该任务结果列「此前：」之前的那一句。

| 状态 | 怎么判断 | 样子、排序 |
|---|---|---|
| 卡审批 | hc 状态 `blocked` | 实心色块，最前 |
| 等用户 | hc 不在跑，且 `TASKS.md` 状态是 `waiting-user` | 实心色块，其次 |
| 失败 | `TASKS.md` 状态 `failed` | 实心色块，同上 |
| 待读结果 | hc 不在跑，`TASKS.md` 仍写 `running` | 空心框 |
| 在跑 | hc 状态 `working` | 空心框，闪烁 |
| 做完 | `TASKS.md` 状态 `done` / `closed` | 空心框，最后 |

- 轮次：`tasks/<name>/prompt-NN.md` 里最大的 NN。不用 hc 的 turn，因为 hc 重启后会归零。
- 时长：在跑的写「本轮 12m」（从 hc 的 `status_ms` 起算），其他写「停了多久」。
- 上下文：终端屏幕底部 Claude Code 状态栏的 `ctx:NN%`；≥45% 变黄，≥60% 变红。

**屏幕行**：`屏幕` 标签、`主机 · 会话`、`由 <agent> 操作`、共用标记，以及最近一次操作（正在操作 / 一小时内最近一次 / 1 小时内没人操作）。来自 `bash-screen --host <主机> --json board`：每台主机每次刷新只查一次，只读。bash-screen 用 `BASH_SCREEN_AGENT` 称呼调用者，没设时用「程序名-进程号」；`dispatch.sh` 启动 agent 时设成任务名，旧的 agent 则由看板按 hc 终端的前台进程号换成任务名。

## 文件

```
board/
  bin/board-data.py            读 hc、TASKS.md、tasks/*/prompt-*.md 和 bash-screen board，输出看板用的 JSON（可以在命令行直接跑）
  mods/agent-prism-board/      看板插件；也负责把下面的窗格在终端预览和 bash-screen 窗格之间换
  mods/agent-prism-preview/    agent 终端预览插件（只读）
  install.sh open.sh close.sh uninstall.sh
```

装进应用的东西：`mods/agent-prism-board/`（含 `board-data.py`、`prism_config.py`）、`mods/agent-prism-preview/`（应用会在里面加 `jsconfig.json` 和 `gpui-kit.d.ts`），以及共享状态 `agent-prism-board.selected`、`agent-prism-board.panes`。

## 数据边界

- `board-data.py` 只从 `hc get` 里取 `status.msg`、`status_ms`、`foreground.pid` 和 `task` / `thread` / `screen` / `board` 四个标签；终端的 `title` 和 `foreground.argv`（可能含命令行里的密码）在脚本里就丢掉，不进插件、不落盘。
- 上下文占用要读一次终端屏幕，只取 `ctx:NN%` 这个数，屏幕文字不保存。
- agent 终端预览显示 `hc read` 的屏幕文字，只在内存里，不写文件、不写日志。
- 共享状态 `agent-prism-board.panes` 只有窗格 ID、插件名、焦点，以及看板开的 bash-screen 窗格显示的 `<主机>/<会话>`，不含窗格标题（终端标题）和名字。
- 屏幕行下面的 bash-screen 窗格不接管时只截图；按了 Take over 之后点击和按键才发到远程屏幕。看板自己不往任何终端或会话发输入。
