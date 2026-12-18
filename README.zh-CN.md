# agent-prism

[English](README.md) | 简体中文

**你只跟一个 Claude Code 会话说话，其他的让它去管。**

![你把三件事交给一个会话，棱镜把它们分给三个 agent，各在自己的项目里：一个在跑，一个做完了，一个在等你。](docs/images/hero.svg)

五个终端里开着五个 agent。有一个从午饭前就在等你点批准；有一个早就做完了，你没发现；至于第三个，你当时到底让它干什么来着？

agent-prism 把这份手忙脚乱也交给 agent。你只要告诉一个会话（叫它 **router**）想做什么，它会找到对应的项目，写好指令，在那里启动一个 agent，然后盯着它。等有结果要看、有决定要做的时候，它再来找你。

## 用起来是这样的

> **你**：登录测试又时好时坏了。另外 API 文档也过时了。
>
> **router**：派了两个 agent：`fix-login-test` 在 `web-app`，`api-docs` 在 `api-server`。有消息告诉你。
>
> *（你去忙别的）*
>
> **router**：`fix-login-test` 做完了。原因是测试和会话 cookie 抢时间，改了 6 行，连跑 50 次都通过。`api-docs` 有个问题要问你：旧的 `/v1` 页面，是删掉还是标成已废弃？
>
> **你**：标成已废弃。
>
> **router**：已转达。

router 自己不写代码。所以它随时能跟你说话，脑子里装的是你想要什么，而不是一屏屏的测试输出。

## 为什么值得一试

- **只看一个地方。** 问一句「现在都怎么样了」，就得到一个完整的回答，不用挨个翻终端。
- **不会有谁在角落里干等。** agent 做完、卡住或要审批时会叫醒 router，router 再告诉你。批不批准，始终由你决定。
- **没有黑箱。** 每个 agent 都是完整的 Claude Code 或 Codex 会话，有自己的终端。随时可以打开看、插一句话，或者直接接手。
- **什么都记得。** 目标、每条指令、你的原话和最后的结果，都存成普通的文本文件，能读、能搜，也能放进 Git。
- **重启也不怕。** 一条命令，就把 Claude Code agent 连同对话一起接回来。
- **足够小。** 只有几个脚本，不用装依赖包，也不用注册账号。

**跟 Claude Code 自带的 subagent 有什么不同？** subagent 适合在一个会话里顺手分出去的小活。agent-prism 适合跨项目、跨好几天的工作：每个 agent 都是独立的会话，可以打开、可以纠正方向，明天还能接着用。

## 试一下

需要先有 [Claude Code](https://code.claude.com/docs)、[Herdr Core](https://herdr.dev/core/)（让 agent 的终端一直活着）和 Python 3.9 以上。

```sh
git clone https://github.com/TolemyW/agent-prism.git ~/src/agent-prism
~/src/agent-prism/install.sh ~/my-router --init
cd ~/my-router && hc run claude
```

安装程序会列出它写了什么，再检查一遍能不能用，不行的地方会告诉你怎么修。之后直接跟它说话就行：

> 我的项目都在 ~/work 下面，把它们加进 CLAUDE.md 第 4 节。然后查一下 web-app 的测试为什么这么慢。

router 用的是装好的一份副本，所以改仓库不会影响它。要升级，就在仓库里 `git pull`，再跑一次第二行；`install.sh ~/my-router --back` 可以退回上一个版本。

网络要走代理的话，在第二行末尾加上 `--proxy http://<地址>:<端口>`。

## 一眼看全

[Herdr 应用](https://herdr.dev)里还可以装一个[任务看板](board/README.md)（可选）。它就在对话旁边，列出所有 agent，需要你处理的排在最上面；选中一个，就能实时看到它的终端。

## 了解更多

- [使用手册](docs/guide.zh-CN.md)：所有命令、安装选项和配置
- [任务看板](board/README.md)（英文）
- [运行时](docs/runtimes.md)（英文）：agent-prism 怎么和 Herdr Core 配合，以及怎么支持别的程序

agent-prism 还很年轻：在 macOS 上天天在用，Linux 上还没测过。欢迎用中文或英文报告问题、提想法、发 pull request；怎么跑测试见[开发](docs/guide.zh-CN.md#开发)。

## 许可证

[Apache-2.0](LICENSE)
