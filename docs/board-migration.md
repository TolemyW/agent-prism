# 看板迁移计划（第二步，尚未执行）

第一步只读了记录目录里现有的 `board/`，没有改它，也没有改 Herdr 应用里装好的插件。下面是迁过来的做法和要定的事。

## 现在的样子

| 部分 | 现在怎么找东西 |
|---|---|
| `board/bin/board-data.py` | 记录目录取 `argv[1]`，没给时用写死的默认路径（带用户名的家目录路径，迁移时必须去掉）。读 `hc`、`TASKS.md`、`tasks/<name>/prompt-*.md`、`bash-screen --json board`。用 `HIDDEN = {"router-board"}` 把看板自己的任务藏起来。 |
| `board/mods/router-board/main.js` | 记录目录取插件属性 `props().router`，没给时用一个写死的、带用户目录结构的默认路径；然后执行 `<记录目录>/board/bin/board-data.py <记录目录>`。也就是说**数据脚本必须放在记录目录里**，这一点迁移时要改。 |
| `board/mods/router-board-preview/` | 只读共享状态 `router-board.selected`，用 `hc read` 显示终端。 |
| `install.sh` / `uninstall.sh` | 把两个插件复制进 `${HERDR_APP_HOME:-~/.config/herdr-app}/mods/`，删旧版的 `router-board-frame`。 |
| `open.sh` / `close.sh` | `herdr-app do pane.split {... "mod":"router-board"}` / `herdr-app do router-board.close`。 |
| `acceptance/` | 验收截图，画面里有真实的任务名、主机名和页面。 |

## 迁过来以后

```
board/
  bin/board-data.py      记录目录：插件属性 records → AGENT_PRISM_RECORDS / 配置文件（lib/prism_config.py）；不再有写死的默认值
  mods/<看板插件>/        main.js、mod.json
  mods/<预览插件>/
  install.sh uninstall.sh open.sh close.sh
  README.md              示例改用中性名字（demo-task、host-a/session-1）
```

1. **安装**：`board/install.sh` 除了复制 `main.js` / `mod.json`，还把 `board-data.py` 和 `lib/prism_config.py` 一起复制进插件目录。插件执行 `<应用目录>/mods/<看板插件>/board-data.py`，不再去记录目录里找脚本。好处：插件自成一体，不依赖 agent-prism 仓库放在哪；改了代码要重跑 `install.sh`（现在也是这样）。
   另一种做法是插件属性里记 agent-prism 的路径，直接执行仓库里的脚本，省一步复制，但插件和仓库位置绑死。建议用复制。
2. **数据脚本怎么找记录目录**：`open.sh` 把 `AGENT_PRISM_RECORDS`（或配置文件里的值）作为插件属性 `records` 传进去；插件把它当参数传给 `board-data.py`；参数没有时，`board-data.py` 用 `prism_config.records()`（环境变量 → `~/.config/agent-prism/config`）。应用里执行的程序不一定继承 shell 的环境变量，所以配置文件这一层是必要的。
3. **藏起看板自己的任务**：`HIDDEN = {"router-board"}` 是这台机器上的任务名，改成按标签（例如终端带 `board=hide`）或配置项 `AGENT_PRISM_BOARD_HIDE`，默认空。
4. **不迁的东西**：`acceptance/` 截图留在记录目录（含真实信息）；需要截图就用假数据重截。
5. **记录目录这边**：迁完后把记录目录的 `board/` 备份成 `board.bak-<日期>/`，再放 `open.sh` / `close.sh` 两个薄包装，指向 agent-prism，旧的打开方式（`! <记录目录>/board/open.sh`）继续可用。

## 插件名要不要从 `router-board` 改

建议改，趁现在只有一个使用者。建议的名字是 `agent-prism-board` 和 `agent-prism-preview`（单叫 `agent-prism` 分不出是哪个插件）。

改名的代价：

| 受影响的地方 | 处理 |
|---|---|
| 应用里已经打开的看板窗格引用旧插件名 | 先 `close.sh` 关掉，卸旧装新后再 `open.sh`。卸掉旧插件时还开着的窗格会报错，直到关掉。 |
| `herdr-app do router-board.*` 命令（README 里列了 5 个） | 改成 `agent-prism-board.*`；旧命令失效。router 的 `CLAUDE.md` 里没有用到这些命令。 |
| 共享状态键 `router-board.selected`（在应用的 `shared.json` 里） | 换新键。旧键留着不影响，`uninstall` 可以顺手清掉。 |
| 看板识别 bash-screen 窗格靠窗格名「屏幕 …」 | 不受影响。 |
| `install.sh` | 加一步：删掉旧的 `router-board`、`router-board-preview`、`router-board-frame`。 |

不改名的代价：仓库公开后插件名带着「router」这个本机用法，和项目名对不上；以后再改，影响的人更多。

## 第二步的顺序（等 router 通知）

1. 确认 `router-board` agent 已收尾，记录目录的 `board/` 不再变化。
2. 复制进 agent-prism，按上面改路径、改名、去掉本机信息，扫描一遍。
3. 用 `HERDR_APP_HOME` 指向一个临时目录先装一遍，检查 `herdr-app check` 通过。
4. 经 router 同意后：关掉现有看板 → 卸旧插件 → 装新插件 → 打开 → 在应用里截图核对（截图不进仓库）。
5. 记录目录的 `board/` 换成薄包装（先备份）。
