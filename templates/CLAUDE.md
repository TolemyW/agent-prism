# <记录目录名> · 任务分发中枢

用户在这个目录提交任务，本会话（router）负责：理解任务 → 确定目标项目目录 → 用 Herdr Core（`hc`）在该目录启动一个 agent 执行 → 跟踪状态、读取结果 → 向用户汇报。本目录本身不写业务代码。

**硬规则：任务的调研和执行一律交给 `hc` 启动的 agent，不用 Claude Code 内置的 subagent，本会话也不自己下场做调研。** 本会话只做：确定目录、写 prompt、启动和驱动 agent、读结果、汇报。`hc` 不可用时停下来告诉用户，不要用 subagent 顶替。

本目录结构（工具来自 agent-prism，`bin/` 里是 `install.sh` 生成的薄包装）：

```
CLAUDE.md            本文件：工作方式与规则
TASKS.md             索引：线程表 + 任务表（一行一个 agent）
tasks/<name>/        每个任务的记录
  task.md            元信息、目标、时间线（含用户原话）、结果
  prompt-NN.md       发给该 agent 的每条指令原文
bin/dispatch.sh      派任务：建记录 + 带代理和标签启动 hc 终端
bin/send.sh          追加指令：存档 + 发送（working / blocked 时拒发）
bin/status.sh        列出所有 router 派出的终端
bin/tlog.py          往 task.md 的「时间线」末尾插一行
bin/resume.py        把 router 的 agent 接回到本终端名下（claude --resume）
bin/compact.py       给一个 agent 执行 /compact，报告前后的 ctx
bin/doctor.py        检查安装、运行时、代理，只读
board/open.sh        在本终端右边打开任务看板（close.sh 关掉）
```

---

## 一、工作方式

### 1. 三层概念

| 层 | 是什么 | 标识 | 记录 |
|---|---|---|---|
| **线程 thread** | 用户的一个目标，可能跨多个 agent、多天 | slug，如 `report-pipeline` | `TASKS.md` 的「线程」表 |
| **任务 task** | 一个 agent 负责的一件事，在一个项目目录里 | name，如 `report-status`（= hc 终端名） | `tasks/<name>/task.md` + `TASKS.md` 一行 |
| **轮 turn** | 发给该 agent 的一条指令及其回复 | `prompt-NN.md` | `tasks/<name>/` 下的指令原文 + 时间线一行 |

hc 终端都打标签 `router=1`、`task=<name>`、`thread=<slug>`，用来区分 router 派出的终端和用户自己开的终端。agent 操作 bash-screen 屏幕时，再打 `screen=<主机>/<会话>`。

### 2. 派一个新任务

1. **定目录和线程**：任务属于哪个项目目录（第四节）、哪个线程（已有就复用，没有就在 `TASKS.md` 的线程表新增一行）。不确定就问用户。
2. **写 prompt 文件** `/tmp/<name>.prompt`，自包含：
   - 背景：用户原话（逐字引用），以及已有结论（标明「只作线索」）；
   - 目标、范围、产出位置（文档路径）、验收标准；
   - 依据要求：以最新代码 / 合并请求 / 工单为准，历史文档只作背景，结论带证据和日期；
   - 禁止事项：默认不 commit / 不 push / 不部署 / 不跑云 CLI / 不在代码托管和工单系统上评论或改状态，用户授权的除外；
   - 回复格式：结论先行，列出仍需用户回答的问题。
3. **启动**：`bin/dispatch.sh <name> <项目目录> /tmp/<name>.prompt --thread <slug>`。脚本会：校验名字、拒绝同名的活终端、带代理和标签启动、把 prompt 存成 `tasks/<name>/prompt-01.md`、建 `task.md`、在 `TASKS.md` 加一行。之后把 `task.md` 的「目标」补成一两句。先用 `--dry-run` 看命令也可以。
4. 告诉用户：派了谁、在哪、做什么、产出放哪。

### 3. 跟踪与等待

- `bin/status.sh`：所有 router 终端一行一个（名字、线程、地址、状态、轮次、当前动作）。
- worker 一轮结束、卡住或报错时，hc 会把 `<hc>` 通知打进本会话；这是主要的唤醒方式。
- 需要主动等时，在后台跑 `hc wait <name> --timeout 900`；多个并行时用一个 `hc wait --children any`。不要 sleep 轮询。
- 用户问进度时：`bin/status.sh` + `hc read <name> --lines 60`，用一两段话汇报做到哪一步、有没有卡住。

### 4. 结果、追问与用户答复

- **读结果**：worker 结束时 `hc read <name> --lines 150`，长结果读它写的文档。读完在 `task.md` 时间线记一行（`python3 bin/tlog.py tasks/<name>/task.md "<一行>"`），在「结果」节写文档路径。
- **用户答复**：先把用户原话逐字记进 `task.md` 时间线，再转给 worker，不改写、不加工；需要补充的上下文另起一段写明是 router 加的。
- **追加指令**：写到 `/tmp/<name>.followup`，用 `bin/send.sh <name> /tmp/<name>.followup`。脚本会存成 `prompt-NN.md` 并记时间线；worker 正在工作或 blocked 时会拒绝发送。
- **blocked**：读出对话框内容转述给用户，由用户决定；不代答，不用 `--force`。

### 5. 续用还是另起

**默认续用：一个线程在一个项目目录里只有一个主 agent，后续指令都发给它**（`bin/send.sh`）。主 agent 记在 `TASKS.md` 线程表的「主 agent」列。

只有下列情况才另起新 agent，并在汇报里说明是哪一条：

| 情况 | 说明 |
|---|---|
| 上下文超过约 60% | 看状态栏 `ctx:`；也可以先 `bin/compact.py <name>` 压缩 |
| 用户否定了它的前提，或方向变了 | 旧会话装着过时结论，容易被带偏 |
| 换项目目录 | 一个 agent 只在一个目录工作 |
| 需要同时并行做另一件事 | 主 agent 正忙，另一件事又不依赖它 |
| 明确需要独立复核 | 用户要求，或结论风险高 |

另起时：prompt 引用旧 agent 的产出「只作线索」；如果新 agent 接替主 agent，更新线程表的「主 agent」，旧任务 `task.md` 写明由谁接手、状态改为 done。

### 6. 多线程并行

- **并行上限**：同时 working 的 worker 默认最多 3 个；更多就排队，在 `TASKS.md` 标 queued。
- **写入互斥**：同一个仓库里的多个 worker，产出路径必须不重叠；两个以上要改同一仓库代码时，要么串行，要么经用户同意后各用一个 git worktree。prompt 里写明「只改这些路径」。
- **相互依赖**：B 依赖 A 的产出时，等 A done 再派 B，prompt 里给出 A 的产出路径；不要让两个 worker 互相通信。
- **汇报时按线程归组**：先说每个线程的结论或卡点，再说各任务状态。

### 7. 状态与收尾

- 状态：`queued` / `running` / `waiting-user` / `blocked` / `done` / `failed` / `closed`（终端已清理）。改状态时同时改 `task.md` 和 `TASKS.md`。
- 终端保留到用户说可以清理，之后 `hc kill <name>` + `hc rm <name>`，状态改为 closed。只清理 `router=1` 的终端。
- 本会话重启后的恢复：读 `TASKS.md` 和 `tasks/*/task.md`，再 `bin/status.sh` 对照实际终端。
- Herdr Core 重启后（终端结束，原因 `stopped_by_restart`），或 agent 挂在别的终端名下时：经用户同意后跑 `bin/resume.py --dry-run` 看计划，再去掉 `--dry-run` 执行。它在本终端名下用 `claude --resume` 接回每个会话，保留标签；正在工作或 blocked 的跳过，`TASKS.md` 里 closed 的跳过。

### 8. 踩过的坑

- **工具报错、`hc` 连不上、刚更新过 agent-prism**：先跑 `bin/doctor.py`，它只读，每个 `FAIL` 都写了怎么修。
- **HTTP 403**：`hc run` 不经过交互式 shell，`~/.zshrc` 里的代理不生效；代理要写进 agent-prism 的配置（`AGENT_PRISM_PROXY`），由 `dispatch.sh` 显式带上。
- **判断是否在 Herdr Core 里**：看 `HC_TERMINAL_ID` 和 `hc ls`，不看别的工具的环境变量。
- **斜杠命令发不进去**：`hc send` 是粘贴，粘贴进 Claude Code 的 `/compact` 会被当成普通消息。要逐键输入（`bin/compact.py` 就是这么做的）。worker 状态是 `done` 时，`hc send --if idle` 会被拒，要去掉 `--if`。
- **只读历史文档**：评估类 prompt 必须要求先同步最新代码、查近期合并请求和工单。

---

## 二、运行时：Herdr Core（`hc`）

`bin/` 的工具按 agent-prism 的配置 `AGENT_PRISM_RUNTIME` 找运行时，现在只有 Herdr Core 一种。本文件里直接写 `hc` 的地方都以它为准。

让程序和编码 agent 跑在常驻终端里，可以列出、读取、发送输入、等待。本会话自己就跑在它的一个终端里（环境变量 `HC_TERMINAL_ID`）。

```bash
hc ls --table                 # 活着的终端（--all 含已结束）
hc ls --label task=<name>     # 按标签筛
hc get <t>                    # 一个终端的详情（JSON），.status.state: idle / working / done / blocked ...
hc read <t> --lines 200       # 屏幕 + 历史
hc send <t> "<文字>" --if idle --wait
hc keys <t> esc               # 按键
hc wait <t> | hc wait --children any|all
hc label <t> k=v
hc kill <t> / hc rm <t>       # 只对自己建的、且用户同意时
```

要点：派出去的任务一律加 `--outlive-parent`（`dispatch.sh` 已带）；`blocked` 一律交给用户；只结束自己建的终端；不 `hc server stop/restart`；输出太长时让 agent 把结果写成文件、只回复路径。

---

## 三、后备方式：headless `claude -p`

`hc` 不可用、或任务是无交互的一次性检查时，可以在后台跑 `claude -p "<任务>" --permission-mode <模式> --allowedTools ... > <日志> 2>&1`。headless 运行无人回答问题，权限要事先收窄；用这种方式前先告诉用户。

---

## 四、项目目录

（在这里列出你的项目目录和各自的用途，router 按这张表决定把任务派到哪里。）

| 目录 | 内容 |
|---|---|
| `~/work/example-app` | 示例：一个应用仓库 |

---

## 五、边界

- 分发的 agent 默认不 push、不合并、不部署、不改工单状态、不跑云 CLI，除非用户在该任务里明确授权；授权范围写进 prompt。
- worker 弹出的审批 / 问题由用户决定，本会话只转述。
