# agent-prism

用一个 Claude Code 会话（下称 router）当「任务分发中枢」：用户在 router 里提任务，router 用一个[运行时](docs/runtimes.md)（现在是 Herdr Core，命令 `hc`）在各项目目录里启动 agent、跟踪、读结果、汇报。agent-prism 装的是这套做法用到的**工具**；任务**记录**（`TASKS.md`、`tasks/<name>/`）和用户自己的规则（`CLAUDE.md`）放在另一个目录，下称「记录目录」。

工具和记录分开，是为了：工具可以单独改版、测试、给别人用；记录目录只留用户自己的东西，不进这个仓库。

## 目录

```
bin/
  dispatch.sh    派任务：建记录 + 带代理和标签启动终端
  send.sh        追加指令：存档 + 发送（agent 正在工作或 blocked 时拒发）
  status.sh      列出所有 router 派出的终端（标签 router=1）
  tlog.py        往 task.md 的「## 时间线」末尾插一行
  resume.py      把 router 的 agent 接回到当前终端名下（claude --resume），带 --dry-run
  compact.py     给一个 agent 逐键输入 /compact，等它做完，报告前后的 ctx，带 --dry-run
  screen-stop.py 停掉一个 bash-screen 会话并确认它不会被看板的窗格重新起来，带 --dry-run
  doctor.py      检查装得对不对、运行时通不通，只读
lib/
  prism_runtime.py  运行时接口和 Herdr Core 的实现，bin/ 只通过它碰终端
  prism_config.py   读配置的规则
  prism_install.py  install.sh 的内容
  config.zsh        zsh 脚本用上面两个的入口
board/           任务看板（Herdr 应用插件 + 数据脚本），见 board/README.md
templates/
  CLAUDE.md        router 规则模板（通用部分）
  TASKS.md         记录目录的索引模板
  task.md          单个任务记录的格式
  config.example   本机配置示例
docs/
  runtimes.md           运行时接口、怎么加一种、对 `herdr` 命令行的评估
  upstream-requests.md  应该提给 bash-screen / Herdr Core 的通用能力
  board-migration.md    看板从记录目录迁过来时改了什么
tests/
  run.sh                  用假的 hc 和临时家目录跑全部脚本，不碰真实终端和配置
  fake-hc
  board-switch.test.mjs   看板换窗格的逻辑，用模拟的应用跑（node）
install.sh       把工具接到一个记录目录上
```

为什么这样分：`bin/` 是 router 直接调用的入口，文件名和原来一样，router 规则里的命令不用改；`lib/` 放 zsh 和 Python 工具共用的部分，只有一份；`templates/` 让新的记录目录能从零起步；看板单独一个目录，因为它装进的是另一个程序（Herdr 应用）。

## 安装

先要有：

- zsh、python3（3.9 以上，只用标准库）
- [Herdr Core](https://herdr.dev/core/)（命令 `hc`）和 Claude Code（命令 `claude`，登录过）
- 只有要看板时：Herdr 应用；要在看板里看远程屏幕时再加 bash-screen

```sh
git clone <本仓库> ~/src/agent-prism            # 位置随意；以后挪了就再跑一次 install.sh
~/src/agent-prism/install.sh ~/my-router --init
```

`~/my-router` 是记录目录，名字随意，`--init` 会建好它。访问 Claude 要走代理的，再加 `--proxy http://<地址>:<端口>`；要看板的，加 `--board`。

装完它会自己检查一遍。没有 `FAIL` 之后：

```sh
cd ~/my-router                 # 先在 CLAUDE.md 第四节写上你的项目目录
hc run claude                  # 在 Herdr Core 的终端里启动 router，agent 做完才叫得醒它
```

没做成交互式问答：要填的只有记录目录和代理两项，写在一条命令里能重跑、也能放进脚本；想先看清楚就用 `--dry-run`。

### install.sh 做什么

```
install.sh <记录目录> [--init] [--runtime <键>] [--proxy <url>] [--board] [--dry-run]
```

它先算出要写的每个文件、每个设置的值和来源，打印出来，再动手；`--dry-run` 只打印。参数错、运行时不支持看板、没装 Herdr 应用这类问题，都在写第一个文件之前就报错。

1. **包装**：在 `<记录目录>/bin/` 里给 `bin/` 的每个工具写一个薄包装，文件名相同。包装把 `AGENT_PRISM_RECORDS` 设成 `<记录目录>`，再执行 agent-prism 里的脚本。所以在记录目录里用 `bin/dispatch.sh ...`。
   - 有同名但不是它写的文件时，先把整个 `bin/` 复制到 `bin.bak-<YYYY-MM-DD>/`。别的文件不动。
   - 文件逐个「写临时文件再改名」替换，正在用的工具不会有消失的时刻。
2. **本机配置** `~/.config/agent-prism/config`：没有 `AGENT_PRISM_RECORDS` 就加上，已有的不改；给了 `--runtime`、`--proxy` 才写对应的键。代理的值不显示。
3. `--init`：缺什么补什么，记录目录、`TASKS.md`、`tasks/`、`CLAUDE.md`（router 的规则，来自 `templates/`）。已有的不动。
4. `--board`：把看板插件装进 Herdr 应用（`board/install.sh`），并在 `<记录目录>/board/` 放 `open.sh`、`close.sh` 两个薄包装；那里原来有同名的别的文件时，先把整个 `board/` 改名成 `board.bak-<YYYY-MM-DD>/`。
5. 最后运行 `bin/doctor.py`。

重复运行安全：内容没变的文件不重写。更新 agent-prism 之后再跑一次，新工具的包装就有了。

**还原**：把 `bin.bak-<日期>/` 里的文件复制回 `bin/`。

### 检查：doctor.py

```sh
bin/doctor.py                                   # 在记录目录里
~/src/agent-prism/bin/doctor.py ~/my-router     # 包装坏了或还没装时
```

只读。检查配置文件、运行时（装没装、版本、服务通不通、有没有它做不了的工具）、记录目录、包装是否过期、代理、`claude` / `codex` / zsh / bash-screen 找不找得到。每行是 `ok`、`note`（能用，但该知道）或 `FAIL`，后两种带怎么修；有 `FAIL` 时退出码是 1。代理只写「设了没有、来自哪里」。

它在当前 shell 的 `PATH` 里找 `claude`，而 agent 的终端用的是登录 shell 的 `PATH`，两边不一样时以后者为准。

## 配置

每个值依次取：环境变量 → 配置文件 → 默认值。配置文件是 `$AGENT_PRISM_CONFIG`，否则 `${XDG_CONFIG_HOME:-~/.config}/agent-prism/config`，每行 `KEY=value`（示例见 `templates/config.example`）。规则只写在 `lib/prism_config.py` 里，zsh 脚本也向它要。

| 键 | 含义 | 默认 |
|---|---|---|
| `AGENT_PRISM_RECORDS` | 记录目录 | 当前目录（要有 `TASKS.md`）；都没有就报错 |
| `AGENT_PRISM_RUNTIME` | [运行时](docs/runtimes.md)：agent 的终端由谁来跑 | `herdr-core`，目前也只有这一种 |
| `AGENT_PRISM_PROXY` | 派出的 agent 用的 `http(s)_proxy`。`hc run` 不经过交互式 shell，`~/.zshrc` 里的代理带不过去 | 空 = 不加代理。环境变量设成空串也表示不加 |
| `AGENT_PRISM_BOARD_HIDE` | 看板上不列的任务名，逗号分隔（比如正在改看板的 agent） | 空 |

记录目录里的包装总是把 `AGENT_PRISM_RECORDS` 设成自己所在的记录目录，所以一台机器上可以有几个记录目录。

## 工具

都在记录目录里运行（下面的 `bin/` 是记录目录的包装）。

```sh
bin/dispatch.sh <name> <项目目录> <prompt 文件> --thread <slug> [--kind claude|codex] [--dry-run]
bin/send.sh <name> <消息文件> [--force-busy]
bin/status.sh
python3 bin/tlog.py tasks/<name>/task.md "- 2026-01-02 10:00 一行记录"
bin/resume.py [--dry-run] [--parent <t>] [name ...]
bin/compact.py <name 或地址> [--dry-run] [--timeout 900]
bin/doctor.py [记录目录]
bin/screen-stop.py <主机>/<会话> [--forget] [--dry-run] [--wait 60] [--settle 6]
```

### resume.py：接回 / 改挂

对每个带 `router=1` 标签的任务名，看它**最新**的那个终端：

- 活着、`idle` / `done`、父终端不是当前终端：`hc kill` + `hc rm`，再在同一目录 `claude --resume <会话 ID>`，父终端设成当前终端；
- 已结束且原因是 `stopped_by_restart`（Herdr Core 重启过）：先在当前终端名下起新的，成功后再 `hc rm` 旧记录；
- 跳过：`working` / `blocked`、已经在当前终端名下、就是当前终端自己、没有 `claude.session` 标签、因别的原因结束（被 kill、自己退出）、`TASKS.md` 里状态是 `closed`。

新终端保留名字和 `task` / `thread` / `screen` 标签，带 `router=1`、`--outlive-parent`、配置里的代理和 `BASH_SCREEN_AGENT=<任务名>`（和 `dispatch.sh` 一样）。

**会话 ID 从哪来**：旧终端的 `claude.session` 标签，用 `hc get <地址>` 读。Herdr Core 在终端结束后仍保留它的标签（重启后结束的终端实测如此）；`hc ls --all --json` 的输出里没有标签；`task.md` 里的会话 ID 是人手写进时间线的自由文本，不一定有，所以不用。压缩过的会话标签和 `--resume` 参数一致，压缩不改会话 ID。

失败时打印失败原因和可以手工执行的 `hc run` 命令，接着处理下一个。

### compact.py：压缩

`hc send` 是粘贴，粘贴进 Claude Code 的 `/compact` 会被当成普通消息，所以逐键输入：`hc keys <t> / c o m p a c t enter`。之后反复 `hc wait <t>`，直到它不再 `working`，输出压缩前后状态栏里的 `ctx:`。

- 拒绝：终端不存在、不是 Claude Code、正在 `working` 或 `blocked`。
- 不检查输入框里有没有用户打了一半的草稿；有的话按键会接在草稿后面。
- 按键后 20 秒内没看到它进入 `working`，照样报告，并提示去看屏幕。

### screen-stop.py：停掉一块屏幕

Herdr 应用里的 bash-screen 窗格每 1.5 秒看一次它的会话，而 bash-screen 看一个停掉的会话时会把它重新启动。所以看板下面还开着这块屏幕的窗格时，直接 `bash-screen stop` 几秒后就被撤销。这个脚本按顺序做：

1. 从带 `screen=<主机>/<会话>` 标签的活终端上去掉这个标签，看板随之去掉屏幕行、换走窗格；
2. 等看板发布的窗格（共享状态 `agent-prism-board.panes`）里不再有这块屏幕，最多 `--wait` 秒；到时还在就**不停**，报告后退出 1（多半是看板所在窗口隐藏着，显示出来或关掉看板再跑）；
3. `bash-screen --host <主机> --session <会话> stop [--forget]`；
4. 等 `--settle` 秒，用 `bash-screen sessions` 复查它没有重新运行；又在运行就报告并退出 1。

只看得到看板自己开的窗格；bash-screen 命令行在终端旁边弹出的窗格或别的 agent 还在用这个会话时，第 4 步会发现它又起来了。

## 记录的格式

- `TASKS.md`：线程表 + 任务表，任务表必须是文件里的最后一张表（`dispatch.sh` 在文件末尾追加一行）。
- `tasks/<name>/task.md`：`dispatch.sh` 写开头的元信息、「目标」和「时间线」；完整格式见 `templates/task.md`。
- `tasks/<name>/prompt-NN.md`：每条指令原文，`dispatch.sh` / `send.sh` 存。

## 测试

```sh
tests/run.sh
node tests/board-switch.test.mjs
```

`run.sh` 把 `tests/fake-hc` 放在 `PATH` 最前面，记录目录是临时目录，覆盖派发、追加（含各种拒发）、接回（含重启后结束的终端、按 `TASKS.md` 跳过）、压缩、停屏幕、tlog，以及选运行时、运行时缺能力、安装和 doctor。不会碰真实终端。

`board-switch.test.mjs`（要 node）把看板插件放进一个模拟的应用里跑：新窗格延迟几拍才列出（真实应用就是这样），检查选中屏幕行 / agent 行时只分一次窗、旧窗格被关掉、1 分钟最多换 8 次、窗格异常增多时停止，以及两个插件都用新的名字。

## 约定

- `dispatch.sh` 和 `resume.py` 启动 agent 时设 `BASH_SCREEN_AGENT=<任务名>`，bash-screen 的操作记录直接显示任务名。
- `compact.py` 用 `/ c o m p a c t enter`（实测可用，压缩期间 hc 状态是 working）。

## 给上游的需求

见 [docs/upstream-requests.md](docs/upstream-requests.md)。
