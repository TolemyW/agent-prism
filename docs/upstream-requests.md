# 应该提给上游的通用能力（只列，不做）

agent-prism 自己只管「派任务、记录、看板」。下面这些属于屏幕工具（bash-screen）或终端工具（Herdr Core）本身，放在本项目里做会变成绕路或复制代码。依据是读 bash-screen 的 `docs/reference.md`、`herdr-app/mods/bash-screen/main.js` 和看板插件现有的绕法得出的。

## bash-screen

| # | 能力 | 现状 / 看板现在的绕法 | 建议的形态 |
|---|---|---|---|
| 1 | **运行中改远程屏幕分辨率** | `geometry` 在会话启动时定下（默认 1280×800），运行中改不了；要改只能停掉会话按新 `geometry` 重启，会关掉会话里的程序。`bash-screen res` 改的只是预览图的分辨率。 | `bash-screen geometry <宽>x<高>`：对运行中的虚拟屏幕改尺寸（X 服务器支持 RandR 时），窗口按需重排；不支持时明确报错。 |
| 2 | **让别的插件原地嵌入它的窗格** | 看板为了在同一个位置切换「agent 终端 / 屏幕」，要自己 `pane.split` 出一个 `bash-screen` 窗格、靠窗格名前缀「屏幕 …」认出它、切走时关掉再开新的，还要把边框挪回原处。 | 二选一：(a) `bash-screen` 插件接受一个「跟随共享状态」的属性（如 `props.followShared = "<键>"`，值是 `{host, session}`），同一个窗格原地换会话，不用重建；(b) 提供插件命令 `bash-screen.show {host, session}`。另外给窗格一个正式的归属标记（如 `props.owner`），别的插件不用靠名字猜哪个窗格是自己开的。 |
| 3 | **操作记录里显示 agent 名字** | bash-screen 用 `BASH_SCREEN_AGENT`，没设时用「程序名-进程号」（如 `claude-4242`）。看板按 hc 终端的前台进程号把它换成任务名，但 bash-screen 窗格自己的操作记录仍显示 `claude-4242`。 | 在 Herdr 里运行且没设 `BASH_SCREEN_AGENT` 时，用所在 hc 终端的名字（`HC_TERMINAL_ID` → 终端名）作调用者名。本项目这边已做一半：`dispatch.sh` / `resume.py` 启动时带上 `BASH_SCREEN_AGENT=<任务名>`；用户自己开的 agent 仍是 `claude-<进程号>`。 |
| 4 | **查询「这个终端最近用的是哪个会话」** | 看板要知道 agent 在操作哪块屏幕，现在靠 router 手工给终端打 `screen=<主机>/<会话>` 标签。bash-screen 内部其实已经按终端记着（`follow` 键，插件窗格据此显示该终端最近用的会话）。 | 一个只读命令或 `board --json` 里的字段，按调用者（终端 / 进程）列出最近使用的主机和会话；或者在 Herdr 里由 bash-screen 自己给调用方终端打 `screen=` 标签。 |
| 5 | **`board --json` 作为稳定接口** | `board-data.py` 依赖 `bash-screen --json board` 的字段（调用者、最近动作、时间），以及调用者名里的进程号。字段没写进文档，改了看板会悄悄坏掉。 | 在 reference 里写明 `board --json` 的字段，调用者的进程号单独成一个字段，不用从名字里解析。 |
| 6 | **接管状态对外可见** | 有人在窗格里按了 Take over 时，别的插件不知道；看板切走窗格会直接结束接管、关掉 VNC 隧道。 | 把「谁在接管哪个会话、VNC 隧道是否开着」写进应用共享状态或 `board --json`；切换窗格前，别的插件可以先提示。 |
| 7 | **只看不启动：查看器不要把停掉的会话重新建出来** | 除 `stop`、`status` 和会话已停时的 `frame` 外，每条命令都先 `ensure_session()`，会话没在运行就启动它；插件窗格每 1.5 秒跑一次 `look --viewer`。所以窗格还开着时 `stop` 会在几秒内被撤销。实测：`stop --forget` 之后约 10 秒，看板下面那个还没换走的窗格把会话重新起来了（显示服务器的启动时间和查看器最后一次出现的时间对得上），之后会话一直空跑。看板这边的绕法：`bin/screen-stop.py` 先去掉 `screen=` 标签、等看板发布的窗格里不再有这块屏幕，再 `stop`，几秒后复查；看板窗口隐藏时只要下面还有 bash-screen 窗格就照常刷新，标签去掉后能及时换走。 | `look --viewer`（以及只读的 `observe`、`windows`、`text`、`tabs`）在会话未运行时像 `frame` 一样返回 `{"running": false}`，不启动；插件窗格显示「会话已停止」并停止轮询，等人点「启动」或会话被别处启动。需要自动启动的命令保留现状。 |

## Herdr Core（`hc`）

不属于屏幕工具，但同样不该在本项目里绕：

| # | 能力 | 现状 / 绕法 |
|---|---|---|
| 1 | `hc ls --all --json` 带上标签 | 现在不带 `labels`，要逐个 `hc get <地址>`。`resume.py` 就是这么做的。 |
| 2 | 给 agent 发斜杠命令 | `hc send` 是粘贴，斜杠命令不触发；只能 `hc keys <t> / c o m p a c t enter` 逐键输入，而且看不出输入框里有没有用户的草稿。希望有 `hc send --typed` 或 `hc command <t> /compact`。 |
| 3 | 改挂父终端 | 想让 agent 归到当前 router 终端名下，只能结束再 `claude --resume` 重开（`resume.py`）。`hc reparent <t> <新父终端>` 就不用重启 agent。 |
| 4 | 读上下文占用 | `ctx:NN%` 只能从屏幕底部状态栏里抠。若 agent 状态里带上下文占用，看板和 `compact.py` 都不用读屏幕。 |
