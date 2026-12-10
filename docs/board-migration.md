# 看板迁移记录

看板原来放在记录目录的 `board/` 里，插件叫 `router-board` / `router-board-preview`。现在迁进本仓库的 `board/`，插件改名为 `agent-prism-board` / `agent-prism-preview`。用法见 `board/README.md`。

## 改了什么

| 原来 | 现在 |
|---|---|
| 插件到「记录目录/board/bin/board-data.py」找数据脚本；没给记录目录时用写死的、带用户目录结构的默认路径 | `install.sh` 把 `board-data.py` 和 `prism_config.py` 复制进插件目录；记录目录依次取插件属性 `records`、`AGENT_PRISM_RECORDS`、配置文件 |
| 数据脚本写死藏起看板自己的任务名 | 配置项 `AGENT_PRISM_BOARD_HIDE`（逗号分隔）或终端标签 `board=hide` |
| `bash-screen board` 以 `router-board` 的名义查询 | 以 `agent-prism-board` 的名义 |
| 插件名、共享状态键 `router-board.selected`、命令 `herdr-app do router-board.*` | 全部换成 `agent-prism-board*`；按插件名匹配的地方都改用 `main.js` 顶部的常量 |
| 没有从外面数窗格的办法 | 共享状态 `agent-prism-board.panes`（窗格 ID、插件名、焦点）；另加一条保护：看板下面出现两个以上它自己的窗格时停止自动切换 |

换窗格的两条保护（等新窗格出现再关旧的；1 分钟最多换 8 次）原样保留，由 `tests/board-switch.test.mjs` 覆盖。

## 改名的代价（已付）

- 重装时先关掉旧看板（`install.sh` 自动执行 `herdr-app do router-board.close`），再删旧插件，再装新插件、重新打开。
- 旧命令 `herdr-app do router-board.*` 失效。
- 旧共享状态键 `router-board.selected` / `.view` / `.debug` 留在应用的 `shared.json` 里，不影响使用。

## 没迁的

- 验收截图（`acceptance/`）：画面里有真实的任务名、主机和页面，留在记录目录的 `board.bak-<日期>/` 里。
