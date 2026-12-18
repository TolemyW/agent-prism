# agent-prism

English | [简体中文](README.zh-CN.md)

**Talk to one Claude Code session. Let it run all the others.**

![You give one session three jobs; a prism splits them into three agents, each in its own project: one running, one done, one waiting for you.](docs/images/hero.svg)

You have five agents open in five terminals. One has been waiting for an
approval since before lunch. One finished a while ago, and you haven't noticed.
And what exactly did you ask the third one to do?

agent-prism gives that juggling to an agent. You tell one session, the
**router**, what you want done. It picks the right project, writes the
instructions, starts an agent there, and keeps an eye on it. You hear back when
there is a result to read or a decision to make.

## What it feels like

> **You:** The login test is flaky again. Also, the API docs are out of date.
>
> **Router:** Started two agents: `fix-login-test` in `web-app`, and `api-docs` in
> `api-server`. I'll let you know.
>
> *(you get on with something else)*
>
> **Router:** `fix-login-test` is done. The test raced against the session
> cookie; the fix is 6 lines and passed 50 runs in a row. `api-docs` has a
> question: the old `/v1` pages, delete them or mark them as deprecated?
>
> **You:** Mark them.
>
> **Router:** Passed on.

The router doesn't write code itself. It stays free to talk to you, and its
memory stays on what you want rather than on test output.

## Why you might like it

- **One place to look.** Ask "how is everything going?" and get one answer, not
  a tour of your terminal tabs.
- **Nothing waits unnoticed.** An agent that finishes, gets stuck or needs an
  approval wakes the router, and the router tells you. Approvals stay yours.
- **No black boxes.** Every agent is a full Claude Code or Codex session in its
  own terminal. Open it, watch it, type into it, take over.
- **It remembers.** Goals, every instruction, your own words and the results are
  kept in plain text files that you can read, search and put under Git.
- **It survives a restart.** One command brings your Claude Code agents back with
  their conversations.
- **It is small.** A handful of scripts, with no packages to install and no
  account to create.

**What about Claude Code's own subagents?** They are great for a side job within
one session. agent-prism is for work that spans projects and days: each agent is
a session of its own, which you can open, steer, and pick up again tomorrow.

## Try it

You need [Claude Code](https://code.claude.com/docs),
[Herdr Core](https://herdr.dev/core/), which keeps the agents' terminals alive,
and Python 3.9 or later.

```sh
git clone https://github.com/TolemyW/agent-prism.git ~/src/agent-prism
~/src/agent-prism/install.sh ~/my-router --init
cd ~/my-router && hc run claude
```

The installer shows what it writes, then checks that everything works and says
how to fix what doesn't. After that, just talk to it:

> My projects are in ~/work. Add them to section 4 of CLAUDE.md, then find out why
> the tests in web-app are so slow.

The router runs an installed copy of the tools, so you can change the checkout
without disturbing it. To upgrade, run `git pull` in the checkout and the second
line again; `install.sh ~/my-router --back` returns to the version before.

If your network needs a proxy, add `--proxy http://<host>:<port>` to the second
line.

## See it all at a glance

There is an optional [task board](board/README.md) for the
[Herdr app](https://herdr.dev). It sits beside the conversation and lists every
agent, with the ones that need you on top. Select one to see its terminal live.

## Learn more

- [Guide](docs/guide.md): every command, installation options and settings
- [Task board](board/README.md)
- [Runtimes](docs/runtimes.md): how agent-prism talks to Herdr Core, and how to
  support something else

agent-prism is young. It is used daily on macOS, and has not been tested on Linux
yet. Bug reports, ideas and pull requests are welcome, in English or Chinese; see
[Development](docs/guide.md#development) for the tests.

## License

[Apache-2.0](LICENSE)
