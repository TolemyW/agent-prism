# 任务索引

一行一个任务（一个 agent）。细节、指令原文和时间线在 `tasks/<name>/`。状态：queued / running / waiting-user / blocked / done / failed / closed。

## 线程

| thread | 用户目标 | 主 agent | 任务 |
|---|---|---|---|

## 任务

`bin/dispatch.sh` 在文件末尾追加一行，所以这张表要放在最后。

| 启动 | thread | name | 项目 | 终端 | 状态 | 结果 |
|---|---|---|---|---|---|---|
