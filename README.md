# fresh-eyes

[![tests](https://github.com/niiutaa/fresh_eye/actions/workflows/tests.yml/badge.svg)](https://github.com/niiutaa/fresh_eye/actions/workflows/tests.yml)

Get finished work reviewed by an AI that has not seen how it was made. It tries to break the work, and a second check drops what cannot be reproduced.

It works in Claude Code, Codex, ChatGPT, Gemini CLI and other tools that support skills, and one AI can review the work of another. For a plain chat, it makes one file to paste.

| Where you work | How to start it | Who reviews |
| :- | :- | :- |
| Claude Code | `/fresh-eyes` | a separate Claude agent, or Codex with `--with codex` |
| Codex | `$fresh-eyes` | Codex or Claude Code, as a new process |
| ChatGPT desktop | `@fresh-eyes` | the same |
| Gemini CLI and other tools that read `~/.agents/skills` | ask for fresh-eyes | the same |
| claude.ai and ChatGPT on the web | upload the skill as a ZIP | a new chat, or a new agent if the chat can start one |
| Any chat without skills | paste [two prompts](any-ai/fresh-eyes-prompt.md) | that chat |

Not all of these have been tried: see [What has been tested](#what-has-been-tested).

## Install

You need a [license](#license) to install and use fresh-eyes.

You need Python 3.9 or later, git, and a sandbox:

| System | Sandbox |
| :- | :- |
| macOS | built in |
| Linux, WSL2 | bubblewrap, for example `sudo apt install bubblewrap` |
| Windows | the [Codex CLI](https://learn.chatgpt.com/docs/codex/cli) and Git for Windows. Only its sandbox is used, so this works with any AI. WSL2 is the alternative |

Without a sandbox, fresh-eyes asks before it goes on, because nothing would then protect your files.

```bash
python3 install.py
```

At the end it says which sandbox works on your computer. On Windows, use `python install.py`. It installs for the tools it finds. To choose, add `claude` (Claude Code 2.1.271 or later), `agents` (Codex, ChatGPT desktop, Gemini CLI and others) or `all`. Start a new session afterwards, also after an update.

For claude.ai or ChatGPT on the web, build the ZIP and upload `dist/fresh-eyes.zip` in the settings for skills:

```bash
python3 build.py
```

## Use

Type it in the session where the work was done, so that your original request is available:

| Command | What it reviews |
| :- | :- |
| `/fresh-eyes` | uncommitted changes, or this branch against its base branch if there are none |
| `/fresh-eyes <target>` | a file, folder, commit, branch or PR |

| Option | Effect |
| :- | :- |
| `--quick` | checks only the main requirements and the most likely failures |
| `--deep` | runs three reviewers in parallel: correctness, security and robustness |
| `--fix` | fixes the findings you select after the report |
| `--with codex`, `--with claude` | that tool reviews, as a new process, using your plan for it |
| `--export` | writes the review to one file for another AI chat. You paste back its answer, and its findings are checked on your computer |

In Codex, write `$fresh-eyes` instead of `/fresh-eyes`, and let it run the helper outside Codex's own sandbox when it asks.

It is meant to run only when you ask for it. Claude Code and Codex enforce this; in other tools it is an instruction to the AI.

## How it works

1. **Copy.** A script copies the project, with uncommitted and untracked files, and checks the copy against the original by hash. Secrets are left out.
2. **Brief.** The reviewer gets your exact words, the change, and the commands to install and test. In Claude Code, the script also checks the quotes against the session transcript, and a hook refuses any extra text.
3. **Review.** The reviewer tests each requirement and writes a small script for each problem it finds.
4. **Verify.** The main session runs each script again in clean copies: twice, or 20 times for intermittent problems. It also runs it on the version before the change, to label older problems.
5. **Check the tests.** The reviewer breaks the work on purpose in its copy. The script repeats each breakage in a clean copy, and the report lists the ones your tests do not notice. `--quick` skips this.
6. **Report.** Findings that did not reproduce are dropped and counted. The copies are deleted.

## What protects your files

- Commands run in the sandbox. They can write only inside the copy, and they cannot read your project or your home folder, except for installed tools.
- There is no internet access, except while dependencies are installed.
- Claude as a reviewer has its file tools limited to the copy by a hook. Codex as a reviewer runs in its own sandbox with the same limits.
- Commands stop after 5 minutes and reviewers after 30.
- The sandbox is tested before every review. If it does not work, nothing runs unless you agree to go on without it.
- A tool that starts its own agents, or an AI command you name yourself, is not held back by fresh-eyes. The report says what protected your files.

## Limits

- The sandbox guards against mistakes and simple attacks. It is not as strong as a virtual machine, so do not use it on code you believe is malicious.
- On macOS, services already running on localhost, such as a development database, can be reached by the reviewer. Stop them first if their data matters.
- Install scripts of dependencies run with network access.
- With Codex's sandbox, commands cannot use localhost either, so servers are reported as not tested.
- An exported file holds your code. Secrets that were recognised are left out, but check it before you paste it anywhere.
- Ignored files are not copied. Anything that needs them, real secrets or the internet is reported as not tested.
- Claude Code adds some context to every agent, and a skill cannot turn that off. In auto mode the reviewer also sees messages you typed in the session, and in a git repository it may see your branch name and recent commit titles. It does not see what the builder wrote. It is told to rely only on the brief.
- On macOS it does not work inside another sandbox, such as Claude Code's Bash sandbox or Codex's, because they cannot be nested.
- If a session is killed during a review, its copies stay in `~/.cache/fresh-eyes` until the next run at least three hours later.

## What has been tested

| | Status |
| :- | :- |
| macOS, with its own sandbox and with Codex's | tested |
| Claude Code, with Claude agents as reviewers | tested step by step, but not yet by typing `/fresh-eyes` |
| Codex as the reviewer (`--with codex`) | tested |
| `--export` and pasting back the answer | tested, with Codex standing in for a chat |
| Codex loads the skill | tested; a whole review started from Codex is not |
| Linux | script tests on GitHub, with bubblewrap. No real review yet |
| Windows | script tests on GitHub, without a sandbox. Codex's sandbox and a real review are not tested |
| Claude Code as the reviewer of another tool (`--with claude`) | not tested |
| ChatGPT, claude.ai, Gemini CLI and the two paste-in prompts | not tested |

[docs/test-results.md](docs/test-results.md) shows the output of real reviews. To run the script tests, which use no AI:

```bash
python3 tests/run.py
```

On Windows, use `python tests/run.py`. GitHub runs these tests on macOS, Linux and Windows after every push.

If something does not work, this shows which sandboxes and AI commands work on your computer:

```bash
python3 ~/.claude/skills/fresh-eyes/scripts/fresh_eyes.py doctor
```

Without Claude Code, use `~/.agents/skills` instead of `~/.claude/skills`.

`tests/e2e.sh` is meant to run the whole Claude Code skill from the command line. It needs `claude auth login` and has not been run yet.

## Uninstall

```bash
rm -rf ~/.claude/skills/fresh-eyes ~/.claude/agents/fresh-eyes-reviewer.md ~/.agents/skills/fresh-eyes ~/.cache/fresh-eyes
```

## License

Copyright (c) 2026 Nikita. All rights reserved.

fresh-eyes is not free software. You may read the code here, but any use, personal or commercial, needs a paid license or written permission, and so does copying, modifying or redistributing it. This includes the prompts for other AIs. See [LICENSE](LICENSE), and [open an issue](https://github.com/niiutaa/fresh_eye/issues) to get a license.
