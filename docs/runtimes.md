# 运行时

运行时是让 agent 的终端一直活着的那个程序。agent-prism 自己不管终端：启动、读屏、发消息都交给运行时。现在支持一种：

| `AGENT_PRISM_RUNTIME` | 是什么 |
|---|---|
| `herdr-core`（默认） | [Herdr Core](https://herdr.dev/core/)，命令是 `hc`，在 0.1.23 上验证 |

不写这个键就是 `herdr-core`。写了别的值，每个工具都会报 `unknown runtime` 并停下，什么都不改。

名字容易混：`herdr` 是另一个程序（终端里的分屏工具，[herdr.dev/tui](https://herdr.dev/tui/)），不是 Herdr Core，目前不支持，评估见最后一节。

## 接口

`bin/` 的工具只通过 `lib/prism_runtime.py` 碰终端，`hc` 的命令和字段名只出现在这个文件的 `HerdrCore` 类里。Python 工具直接调用；zsh 工具运行同一个文件（`need`、`state`、`send`、`launch` 四个子命令），所以没有第二份实现。

| 操作 | 谁用 | `hc` 怎么做 | 通用吗 |
|---|---|---|---|
| `launch` 启动：名字、目录、标签、环境变量、父终端；父终端退出后继续跑 | dispatch、resume | `hc run --bg --json --outlive-parent`；没有环境变量选项，前面加 `env K=V` | 启动、命名通用；标签、父终端不一定有 |
| `find` 按标签列出，可含已结束的 | status、resume、screen-stop | `hc ls [--all] --label`，再逐个 `hc get` | 列出通用；保留已结束的终端是 Herdr Core 的 |
| `get` 看一个终端：状态、标签、目录、父终端、结束原因、会话 ID | dispatch、send、resume、compact | `hc get` | 存在与否通用；agent 状态要运行时认得 agent |
| `read` 读屏 | compact | `hc read` | 通用 |
| `send` 粘贴并提交 | send | `hc send`（会等用户没打完的草稿） | 通用；等草稿是 Herdr Core 的 |
| `keys` 按键 | compact | `hc keys` | 通用 |
| `wait` 等到不再工作 | compact | `hc wait --timeout` | 要运行时认得 agent |
| `set_label` 改标签，空值 = 去掉 | screen-stop | `hc label` | 不一定有 |
| `kill` / `remove` 结束 / 忘掉 | resume | `hc kill` / `hc rm` | 结束通用；分两步是因为 Herdr Core 保留已结束的 |
| `check` 自查，只读 | doctor | `hc --version`，再看 socket 有没有应答 | 每个运行时自己写 |
| `self_address` 我在哪个终端里 | resume、doctor | 环境变量 `HC_TERMINAL_ID` | 通用，变量名不同 |

另有三项不是操作，而是性质（`FEATURES`）：

| 性质 | 谁用 | 说明 |
|---|---|---|
| `parent` | resume | 启动时能指定父终端 |
| `session` | resume | 知道 Claude Code 的会话 ID，终端结束后还知道。`hc` 放在标签 `claude.session` 里 |
| `herdr-app` | 看板 | 终端能在 Herdr 应用里显示 |

**没有做成操作的一项：完成通知。** agent 做完、卡住或退出时，Herdr Core 会自己往父终端打一行 `<hc …>`，router 就是这样被叫醒的。没有工具调用它，所以不在接口里；但换一个没有这项能力的运行时，router 就得自己等。

## 缺能力时

`TOOL_NEEDS` 写明每个工具要用哪些操作。工具一开始就检查，缺了就报错并停下，此时还没写记录、没发东西：

```
agent-prism: the runtime X does not support compact.py; missing: keys, wait (see docs/runtimes.md)
```

`bin/doctor.py` 会把当前运行时用不了的工具都列出来。

## 看板不走这一层

看板是 Herdr 应用里的插件：窗格、焦点、终端浮窗都由应用提供，显示的也只能是 Herdr Core 的终端。给它套一层接口换不来别的运行时的支持，所以 `board/` 里直接用 `hc`。`install.sh --board`、`board/install.sh`、`board/open.sh` 在运行时没有 `herdr-app` 性质时会报错并停下。

## 加一个运行时

1. 在 `lib/prism_runtime.py` 里写一个 `Runtime` 的子类，实现做得到的操作；做不到的不写，工具会自己报「不支持」。
2. 改动类的操作要在 `would_run()` 里只记下命令、不执行（照 `HerdrCore._change` 做），`--dry-run` 靠它。
3. 加进 `RUNTIMES`，在本文件开头的表里加一行。
4. 测试照 `tests/fake-hc` 做一个假命令。

## 评估：`herdr` 命令行（没有实现）

**结论：基本操作够用，能做，但 router 靠它叫醒的「完成通知」没有现成的，看板也用不了。有人要用时再做。**

依据是 0.9.5 的公开文档（2026-12-16 读的 [llms.txt](https://herdr.dev/llms.txt) 所列 CLI reference、Agent automation、Session state、Socket API），没有安装、没有运行过，下面都是文档的说法。

| 需要的 | `herdr` 有什么 | 结论 |
|---|---|---|
| 启动 | `workspace create` / `tab create`（`--cwd`、`--env`），再 `agent start <名字> --kind claude --pane <id> -- <参数>` | 能，要两步；要等到 agent 就绪才返回，默认最多 30 秒 |
| 名字 | `[a-z][a-z0-9_-]{0,31}`，活着的 agent 之间唯一 | 能；不能以数字开头，agent 退出后名字就没了 |
| 标签 | `pane report-metadata --token K=V`，`pane get/list` 里能读到；值最长 80 字符 | 能；没有按标签筛选，要自己过滤。重启后还在不在：没查到 |
| 状态 | `idle` / `working` / `blocked` / `done` / `unknown` | 能；文档提醒没见过的对话框可能被认成 `idle` |
| 读屏、发送、按键、等待 | `agent read`、`agent prompt`（`blocked` 时拒绝）、`agent send-keys`、`agent wait` | 能；发送时等用户草稿：没查到 |
| 结束 | `pane close` | 能 |
| 已结束的终端和结束原因 | 没查到 | 缺，`resume.py` 靠它判断该接回哪些 |
| 重启后接回 | 装了它的 Claude Code 集成后，会自己 `claude --resume` | 能，自带，用不着 `resume.py` |
| 父子关系 | 没查到 | 缺 |
| 会话 ID | `pane get` 的 `agent_session`，要先装集成 | 能 |
| 完成通知打进父终端 | 没查到；有事件订阅 `events.subscribe` 和桌面提醒 | 缺，要另写一个常驻的监听脚本 |
| 看板 | 不是 Herdr 应用的终端 | 不支持 |

工作量估计：运行时子类约 150 行、假 `herdr` 和测试约 150 行，派发、追加、状态、压缩就能用；完成通知的监听脚本另加约 100 行。`resume.py` 会明说不支持。
