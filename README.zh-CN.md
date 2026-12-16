# agent-prism

[English](README.md) | 简体中文

在一个对话里指挥多个编码 agent。你把任务交给一个 Claude Code 会话（下称 **router**），它在对应的项目目录里为每个任务启动一个 agent，跟踪进展，转达你的答复，最后向你汇报。

agent-prism 是 router 用的这套工具：

- **派任务**：在常驻终端里启动 Claude Code 或 Codex agent，指令原文存档，任务有记录。
- **追加指令**：发送下一条指令；agent 正忙或在等审批时拒绝发送。
- **留记录**：每个任务、每条指令和结果都是普通的 Markdown 文件。
- **恢复**：重启之后把 agent 连同对话一起接回来。
- **看进展**：可选的[任务看板](board/README.md)，装在 Herdr 应用里。

让终端一直活着的程序叫[运行时](docs/runtimes.md)，目前支持 [Herdr Core](https://herdr.dev/core/)（命令 `hc`）。

状态：早期版本。在 macOS 上日常使用，没有在 Linux 上测试过。

> 英文版 [README.md](README.md) 为准。其他文档、模板和工具的输出都是英文；router 会用你提问的语言回答。

## 快速开始

需要先有：

- zsh 和 Python 3.9 以上（只用标准库）
- [Herdr Core](https://herdr.dev/core/)（用 `hc` 0.1.23 测试过）
- 已登录的 [Claude Code](https://code.claude.com/docs)；Codex 可选

```sh
git clone https://github.com/TolemyW/agent-prism.git ~/src/agent-prism
~/src/agent-prism/install.sh ~/my-router --init
```

`~/my-router` 是你的**记录目录**：router 在这里运行，任务也记在这里。名字随意，`--init` 会建好它。agent 要走代理才能联网的，再加 `--proxy http://<地址>:<端口>`。

安装完会自动检查一遍。没有 `FAIL` 之后：

```sh
cd ~/my-router       # 先在 CLAUDE.md 第 4 节列出你的项目目录
hc run claude        # 在 Herdr Core 的终端里启动 router
```

然后把要做的事告诉 router。它必须跑在 Herdr Core 的终端里，因为 agent 做完或卡住时，是通过这个终端叫醒它的。

## 工作方式

工具和记录分开放。本仓库只有工具，记录目录里是你自己的东西：

```
~/my-router/
  CLAUDE.md              router 的规则，可以自己改
  TASKS.md               索引：线程表，以及每个任务一行
  tasks/<name>/
    task.md              基本信息、目标、时间线、结果
    prompt-01.md ...     每条指令的原文
  bin/                   薄包装，执行本仓库里的工具
```

一个任务从头到尾：

1. router 写好指令，运行 `bin/dispatch.sh`。agent 在项目目录里启动，有自己的终端，你随时可以打开接管。
2. agent 做完一轮、卡住或退出时，Herdr Core 会往 router 的终端里打一行通知。
3. router 读结果、记下来、告诉你。你的答复通过 `bin/send.sh` 转回去。审批始终由你决定。

一台机器上可以有几个记录目录。

## 工具

都在记录目录里运行。

| 命令 | 作用 |
|---|---|
| `bin/dispatch.sh <name> <项目目录> <指令文件> --thread <slug> [--kind claude\|codex] [--dry-run]` | 启动一个 agent 并建好记录 |
| `bin/send.sh <name> <消息文件> [--force-busy]` | 存档并发送追加指令；agent 正在工作或等审批时拒绝 |
| `bin/status.sh` | 列出 router 的 agent：状态、轮次、当前动作 |
| `bin/tlog.py <task.md> "<一行>"` | 往任务的时间线加一行 |
| `bin/resume.py [--dry-run] [--parent <t>] [name ...]` | 用 `claude --resume` 把 agent 接回到当前终端名下 |
| `bin/compact.py <name> [--dry-run] [--timeout 900]` | 让一个 agent 执行 `/compact`，报告前后的上下文占用 |
| `bin/screen-stop.py <主机>/<会话> [--forget] [--dry-run]` | 停掉一个 [bash-screen](https://github.com/TolemyW/bash-screen) 会话，并确认它没有再起来 |
| `bin/doctor.py [记录目录]` | 检查安装，只读 |

每个文件开头都写了它具体做什么、什么情况下会拒绝。

**resume.py** 看每个任务最新的那个终端。空闲、但挂在别的终端名下的，先结束再在这里重新启动；因为 Herdr Core 重启而结束的，先启动新的，再删掉旧条目。跳过正在工作或等审批的 agent、你主动结束的，以及标为 `closed` 的任务。

**compact.py** 看不出 agent 的输入框里有没有你没打完的草稿。有的话，命令会接在草稿后面。

**screen-stop.py** 是因为 bash-screen 的窗格只要还开着，几秒内就会把停掉的会话重新启动。它先让看板换掉窗格，再停会话，最后确认没有再起来。

## 安装

```
install.sh <记录目录> [--init] [--runtime <键>] [--proxy <url>] [--board] [--dry-run]
```

它先算出要写的每个文件、每个设置来自哪里，打印出来，再动手；`--dry-run` 只打印。选项写错、没装 Herdr 应用这类问题，在写第一个文件之前就会报错。细节见 `install.sh --help`，简单说：

- 记录目录的 `bin/` 里，每个工具对应一个包装。里面有你自己的同名文件时，先把整个 `bin/` 复制到 `bin.bak-<日期>/`；别的文件不动。
- 配置文件里没有 `AGENT_PRISM_RECORDS` 就加上。运行时和代理只在你给出时才写。
- `--init` 补上缺的东西：目录、`TASKS.md`、`tasks/`、`CLAUDE.md`。已有的文件保留。
- `--board` 把任务看板装进 Herdr 应用。

可以放心重复运行，只改过期的部分。更新 agent-prism 或挪了仓库位置之后，再跑一次。

**遇到问题**先跑 `bin/doctor.py`；包装本身坏了时，跑 `~/src/agent-prism/bin/doctor.py ~/my-router`。每行是 `ok`、`note` 或 `FAIL`，并写出怎么修。它不会打印代理地址。它在当前 shell 的 `PATH` 里找 `claude`，而 agent 用的是登录 shell 的 `PATH`。

## 配置

每个设置依次取：环境变量、配置文件、默认值。配置文件是 `~/.config/agent-prism/config`（遵循 `$XDG_CONFIG_HOME`），或 `$AGENT_PRISM_CONFIG` 指定的文件，每行一个 `KEY=value`。示例见 [templates/config.example](templates/config.example)。

| 键 | 含义 | 默认 |
|---|---|---|
| `AGENT_PRISM_RECORDS` | 记录目录。包装总是把它设成自己所在的记录目录 | 当前目录（里面要有 `TASKS.md`） |
| `AGENT_PRISM_RUNTIME` | 让 agent 的终端一直活着的[运行时](docs/runtimes.md) | `herdr-core`，目前只有这一种 |
| `AGENT_PRISM_PROXY` | agent 用的 `http_proxy` 和 `https_proxy`；agent 不读 `~/.zshrc`。空 = 不用代理 | 无 |
| `AGENT_PRISM_BOARD_HIDE` | 看板上不显示的任务，用逗号分隔 | 无 |

## 开发

```
bin/         工具
lib/         共用部分：运行时接口、设置、安装程序
board/       Herdr 应用里的任务看板
templates/   router 的规则，以及记录的格式
docs/        runtimes.md、upstream-requests.md
tests/
```

```sh
tests/run.sh                        # 工具、安装程序和 doctor
node tests/board-switch.test.mjs    # 看板换窗格的逻辑
```

测试用的是假的 `hc`、临时家目录和模拟的 Herdr 应用，不会碰你的终端和设置。

- [docs/runtimes.md](docs/runtimes.md)：运行时接口，以及怎么加一种
- [docs/upstream-requests.md](docs/upstream-requests.md)：agent-prism 绕开的 Herdr Core 和 bash-screen 的限制

欢迎用中文或英文提 issue 和 pull request。代码、注释和文档用英文。改了 `README.md` 时，请同时更新 `README.zh-CN.md`，或在 pull request 里说明还没更新。
