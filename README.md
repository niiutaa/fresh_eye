# fresh-eyes

Get finished work reviewed by an AI that has not seen how it was made. It tries to break the work, and a second check drops what cannot be reproduced.

There are two versions:

| | Claude Code skill | Any other AI |
| :- | :- | :- |
| Use it with | Claude Code on macOS | any AI chat or coding agent |
| How | type `/fresh-eyes` | paste [two prompts](any-ai/fresh-eyes-prompt.md) into new chats |
| Isolated copy and sandbox | automatic | you make the copy; there is no sandbox |
| Reproductions run again | always | only if the AI can run code |
| Tested | yes, see [test results](docs/test-results.md) | not yet |

The rest of this page is about the Claude Code skill.

## Install

You need a [license](#license) to install and use fresh-eyes.

You need macOS, Claude Code 2.1.271 or later, Python 3.9 or later, and git.

```bash
./install.sh
```

This copies the skill to `~/.claude/skills/fresh-eyes` and the reviewer to `~/.claude/agents`. Start a new Claude Code session afterwards, also after an update.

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

It runs only when you type it.

## How it works

1. **Copy.** A script copies the project, with uncommitted and untracked files, and checks the copy against the original by hash. Secrets are left out.
2. **Brief.** The reviewer gets your exact words, the change, and the commands to install and test. The script checks the quotes against the session transcript, and a hook refuses any extra text.
3. **Review.** The reviewer tests each requirement and writes a small script for each problem it finds.
4. **Verify.** The main session runs each script again in clean copies: twice, or 20 times for intermittent problems. It also runs it on the version before the change, to label older problems.
5. **Check the tests.** The reviewer breaks the work on purpose in its copy. The script repeats each breakage in a clean copy, and the report lists the ones your tests do not notice. `--quick` skips this.
6. **Report.** Findings that did not reproduce are dropped and counted. The copies are deleted.

## What protects your files

- Every reviewer command runs in the macOS sandbox. It can write only inside the copy, and it cannot read your project, your home folder or Claude's transcripts.
- The network is limited to localhost, except while dependencies are installed.
- The file tools are limited to the copy by a hook.
- Commands stop after 5 minutes and reviewers after 30.
- If the sandbox does not work, the skill stops with "Could not review".

## Limits

- The sandbox guards against mistakes and simple attacks. It is not as strong as a virtual machine, so do not use it on code you believe is malicious.
- Services already running on localhost, such as a development database, can be reached by the reviewer. Stop them first if their data matters.
- Install scripts of dependencies run with network access.
- Ignored files are not copied. Anything that needs them, real secrets or the internet is reported as not tested.
- Claude Code adds some context to every agent, and a skill cannot turn that off. In auto mode the reviewer also sees messages you typed in the session, and in a git repository it may see your branch name and recent commit titles. It does not see what the builder wrote. It is told to rely only on the brief.
- It does not work while Claude Code's own Bash sandbox is on, because macOS sandboxes cannot be nested.
- If a session is killed during a review, its copies stay in `~/.cache/fresh-eyes` until the next run at least three hours later.

## Tests

```bash
tests/run.sh
```

This tests the scripts and the sandbox without using Claude. [docs/test-results.md](docs/test-results.md) shows the output of real reviews of sample projects, and what has not been tested yet.

`tests/e2e.sh` is meant to run the whole skill on a sample project from the command line. It uses your Claude plan, needs `claude auth login`, and has not been run yet.

## Uninstall

```bash
rm -r ~/.claude/skills/fresh-eyes ~/.claude/agents/fresh-eyes-reviewer.md ~/.cache/fresh-eyes
```

## License

Copyright (c) 2026 Nikita. All rights reserved.

fresh-eyes is not free software. You may read the code here, but any use, personal or commercial, needs a paid license or written permission, and so does copying, modifying or redistributing it. This includes the prompts for other AIs. See [LICENSE](LICENSE), and [open an issue](https://github.com/niiutaa/fresh_eye/issues) to get a license.
