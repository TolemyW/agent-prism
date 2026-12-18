# 使用手册

[English](guide.md) | 简体中文

这里是 agent-prism 的详细说明。第一次来，先看 [README](../README.zh-CN.md)。工具的输出、模板和其他文档都是英文；router 会用你提问的语言回答。

## 工作方式

工具和记录分开放。本仓库只有工具，安装时复制出一个固定版本；记录目录里是你自己的东西：

```
~/my-router/
  CLAUDE.md              router 的规则，可以自己改
  TASKS.md               索引：线程表（你写），任务表（工具生成）
  tasks/<name>/
    task.json            事实：目标、会话、状态、结果……
    task.md              时间线和结果，自由文本
    prompt-01.md ...     每条指令的原文
  bin/                   薄包装，执行装好的那个版本
```

一个任务从头到尾：

1. router 写好指令，运行 `bin/dispatch.sh`。agent 在项目目录里启动，有自己的终端，你随时可以打开接管。
2. agent 做完一轮、卡住或退出时，Herdr Core 会往 router 的终端里打一行通知。
3. router 读结果、记下来、告诉你。你的答复通过 `bin/send.sh` 转回去。审批始终由你决定。

一台机器上可以有几个记录目录。

### 每个事实只存一处

一个任务的事实只在 `tasks/<name>/task.json` 里。由工具写，人也能直接看：

| 字段 | 含义 |
|---|---|
| `name`、`goal`、`thread`、`project`、`created` | 做什么、在哪做 |
| `agent`、`session` | `claude` 或 `codex`，以及会话编号 |
| `status` | `queued`、`running`、`waiting-user`、`done`、`failed` 或 `closed` |
| `waiting` | 在等谁的什么 |
| `result` | 一句话结果 |
| `archived` | 终端是什么时候收起的 |
| `processes` | 它起的服务：端口或检查命令，怎么起、怎么停 |
| `labels`、`heard_until` | 接回时要恢复的终端标签；用户直接说的话记到了什么时候 |

- `TASKS.md` 里的任务表由这些文件生成，在两行标记之间，不要手改；其余部分归你写。
- 只在此刻成立的东西（地址、是否在工作）从运行时读，不写进文件。
- 每次改动都会在 `task.md` 的时间线里留一行。

所以终端、会话和进程都可以换掉，凭记录就能把任务接回来。

## 工具

都在记录目录里运行。

| 命令 | 作用 |
|---|---|
| `bin/dispatch.sh <name> <项目目录> <指令文件> --thread <slug> [--goal <文字>] [--kind claude\|codex] [--queue] [--dry-run]` | 启动一个 agent 并建好记录；`--queue` 只建记录 |
| `bin/send.sh <name> <消息文件> [--force-busy]` | 存档并发送追加指令；agent 正在工作或等审批时拒绝。任务状态回到 `running` |
| `bin/status.sh` | 列出 router 的 agent：状态、轮次、当前动作、你直接对它说过的话、它在等什么 |
| `bin/task.py set <name> [--status <s>] [--waiting <谁：什么>] [--result <文字>] [--goal <文字>] [--thread <slug>]` | 改事实 |
| `bin/task.py show <name>` | 看事实，以及终端现在的情况 |
| `bin/task.py archive <name> [--without-session] [--dry-run]` | 归档：记下会话编号，停掉它的进程，移除终端 |
| `bin/task.py said <name> [--noted]` | 看你在它终端里直接打的话；`--noted` 表示已经记下 |
| `bin/task.py procs [<name>]`、`proc-add`、`proc-rm` | 列出登记的进程和是否还活着；登记；从清单里去掉 |
| `bin/task.py render` | 手改过 `task.json` 后，重新生成 `TASKS.md` 里的任务表 |
| `bin/tlog.py <task.md> "<一行>"` | 往任务的时间线加一行 |
| `bin/resume.py [--dry-run] [--parent <t>] [name ...]` | 用 `claude --resume` 把 agent 接回到当前终端名下；写明名字时，归档过的也能接回 |
| `bin/compact.py <name> [--dry-run] [--timeout 900]` | 让一个 agent 执行 `/compact`，报告前后的上下文占用 |
| `bin/screen-stop.py <主机>/<会话> [--forget] [--dry-run]` | 停掉一个 [bash-screen](https://github.com/TolemyW/bash-screen) 会话，并确认它没有再起来 |
| `bin/doctor.py [记录目录]` | 检查安装，只读 |

每个文件开头都写了它具体做什么、什么情况下会拒绝。

**task.py archive** 先确认会话文件在；不在就接不回来，所以什么都不改，除非加上 `--without-session`（比如 Codex 任务，它的会话没有记录）。然后对还活着的登记进程执行停止命令，有一个停不下来就保留终端。状态改成 `closed`，原来是 `waiting-user` 的不变。

**resume.py** 按记录接回，不依赖运行时还记不记得那个终端。不写名字时，接回因重启丢了终端、或挂在别的终端名下的未完成任务；跳过正在工作或等审批的 agent、你主动结束的，以及归档或关闭的任务。想接回这些，写明名字就行。它不会启动服务，只打印启动命令。

**status.sh** 把会话里不是由 `dispatch.sh`、`send.sh` 或别的终端发来的消息算作「直接说的话」。没发出去的草稿、斜杠命令、在对话框里选的答案不算。

**进程**要由 router 或你登记：

```sh
bin/task.py proc-add web-tests dev-server --port 5173 --start 'npm run dev' --stop 'npm run stop'
```

没有端口的，用 `--check '<命令>'`，活着时这条命令要成功。命令会原样保存和显示，不要写密码。

**compact.py** 看不出 agent 的输入框里有没有你没打完的草稿。有的话，命令会接在草稿后面。

**screen-stop.py** 是因为 bash-screen 的窗格只要还开着，几秒内就会把停掉的会话重新启动。它先让看板换掉窗格，再停会话，最后确认没有再起来。

## 安装

```
install.sh <记录目录> [--init] [--runtime <键>] [--proxy <url>] [--board] [--back] [--dry-run]
```

它先算出要写的每个文件、每个设置来自哪里，打印出来，再动手；`--dry-run` 只打印。选项写错、没装 Herdr 应用这类问题，在写第一个文件之前就会报错。细节见 `install.sh --help`，简单说：

- 记录目录的 `bin/` 里，每个工具对应一个包装。里面有你自己的同名文件时，先把整个 `bin/` 复制到 `bin.bak-<日期>/`；别的文件不动。
- 配置文件里没有 `AGENT_PRISM_RECORDS` 就加上。运行时和代理只在你给出时才写。
- `--init` 补上缺的东西：目录、`TASKS.md`、`tasks/`、`CLAUDE.md`。已有的文件保留。
- `--board` 把任务看板装进 Herdr 应用。

可以放心重复运行，只改过期的部分。

### 版本

记录目录用的是 `~/.local/share/agent-prism/versions/`（遵循 `$XDG_DATA_HOME`）里的固定副本，不直接用仓库。所以 router 在工作时，你也可以在仓库里开发。

| | |
|---|---|
| 升级 | `git pull`，再跑一次 `install.sh ~/my-router` |
| 退回上一个版本 | `install.sh ~/my-router --back`；再跑一次就是撤销 |
| 看在用哪个 | `bin/doctor.py`：当前版本、和仓库差多少、上一个版本 |

一个版本就是仓库的最后一次提交，没提交的改动不会带进去。没有 Git 时（比如下载的压缩包），就是文件当时的样子。仓库本身坏了时，用 `~/my-router/bin/.version/install.sh ~/my-router --back` 也能退回。退回不会改动记录和看板。旧版本会一直留着，需要时手动删。

### 还没有 `task.json` 的旧记录

只有早先版本的 agent-prism 建的记录目录需要这一步：那时事实记在 `TASKS.md` 和 `task.md` 里，`tasks/<name>/` 下没有 `task.json`。新建的记录目录用不到。

```sh
tools/migrate.py ~/my-router            # 只显示会做什么、哪些要人看
tools/migrate.py ~/my-router --write    # 执行
```

迁移之前，要写记录的工具会停下并提示。原文一句不丢：放不进 `task.json` 的，原样放到 `task.md` 末尾；旧文件复制到 `before-migration-<日期>/`。

**遇到问题**先跑 `bin/doctor.py`；包装本身坏了时，跑 `~/src/agent-prism/bin/doctor.py ~/my-router`。每行是 `ok`、`note` 或 `FAIL`，并写出怎么修。它不会打印代理地址。它在当前 shell 的 `PATH` 里找 `claude`，而 agent 用的是登录 shell 的 `PATH`。

## 配置

每个设置依次取：环境变量、配置文件、默认值。配置文件是 `~/.config/agent-prism/config`（遵循 `$XDG_CONFIG_HOME`），或 `$AGENT_PRISM_CONFIG` 指定的文件，每行一个 `KEY=value`。示例见 [templates/config.example](../templates/config.example)。

| 键 | 含义 | 默认 |
|---|---|---|
| `AGENT_PRISM_RECORDS` | 记录目录。包装总是把它设成自己所在的记录目录 | 当前目录（里面要有 `TASKS.md`） |
| `AGENT_PRISM_RUNTIME` | 让 agent 的终端一直活着的[运行时](runtimes.md) | `herdr-core`，目前只有这一种 |
| `AGENT_PRISM_PROXY` | agent 用的 `http_proxy` 和 `https_proxy`；agent 不读 `~/.zshrc`。空 = 不用代理 | 无 |
| `AGENT_PRISM_BOARD_HIDE` | 看板上不显示的任务，用逗号分隔 | 无 |

## 开发

```
bin/         工具
lib/         共用部分：任务事实、运行时接口、agent 种类、设置、版本、安装程序
tools/       migrate.py，迁移旧记录
board/       Herdr 应用里的任务看板
templates/   router 的规则，以及记录的格式
docs/        本手册、runtimes.md、upstream-requests.md、todo.md
tests/
```

```sh
tests/run.sh                        # 工具、安装程序和 doctor（需要 zsh）
node tests/board-switch.test.mjs    # 看板换窗格的逻辑（需要 Node.js）
```

测试用的是假的 `hc`、临时家目录和模拟的 Herdr 应用，不会碰你的终端和设置。

- [docs/runtimes.md](runtimes.md)：运行时接口，以及怎么加一种
- [docs/upstream-requests.md](upstream-requests.md)：agent-prism 绕开的 Herdr Core 和 bash-screen 的限制
- [docs/todo.md](todo.md)：已知的缺口

欢迎用中文或英文提 issue 和 pull request。代码、注释和文档用英文。`README.md` 和本手册有中文版，改动时请两边一起更新，或在 pull request 里说明哪些还没翻译。
