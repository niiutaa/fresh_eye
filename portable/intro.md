---
name: fresh-eyes
description: Reviews finished work with an independent AI that has not seen how it was made, and reports only problems that were reproduced. Use only when the user asks for fresh-eyes or for an independent review of finished work.
license: Proprietary. See LICENSE.
compatibility: Needs Python 3.9+ and git. Protects files on macOS, on Linux and WSL with bubblewrap, and on any system with the Codex CLI.
---

# Fresh eyes

You are the coordinator. A separate reviewer tries to break the work. You re-run what it finds and report only what is confirmed. If you built this work yourself, you are biased towards it: do not defend it, and do not pass on anything you know about how it was made.

Run this only when the user asks for it. They may add:

- a target: a file, folder, commit, branch or PR. Without one, review the uncommitted changes, or this branch against its base branch if there are none
- `--quick`: only the main requirements and most likely failures (mode `quick`)
- `--deep`: three reviewers, for correctness, security and robustness (mode `deep`)
- `--fix`: offer fixes after the report
- `--with codex` or `--with claude`: which AI reviews
- `--export`: take the review to another AI chat

Every helper call below starts with this, written as `FE`, where `<skill>` is the folder that holds this file:

```
python3 -I -B "<skill>/scripts/fresh_eyes.py"
```

Use `python` if there is no `python3`. The helper keeps its copies in `~/.cache/fresh-eyes` and starts its own sandbox. If your tool runs commands in a sandbox, as Codex does, ask to run the helper outside it.

Every reply has a `status`. `nothing_to_review`: say so and stop. `could_not_review`: clean up, then give that verdict with the reason. `error`: fix what it names or tell the user. If something about this computer seems wrong, `FE doctor` shows what works.

From the moment `prepare` succeeds, always finish with `clean`, also when a later step fails.

## 1. Prepare

Run from the user's project:

```
FE prepare --mode <normal, quick or deep> [target]
```

This makes the isolated copies, checks that they match the target, leaves out secrets, and tests the sandbox. Keep the `run` id.

If the status is `no_sandbox`:
- On the user's own computer, tell them what the message says and ask whether to go on without protection: the reviewer's commands could then change any of their files and use the network. Only if they agree, run it again with `--no-sandbox`. Otherwise the verdict is "Could not review".
- In a chat whose commands run on the provider's temporary computer, such as ChatGPT or claude.ai on the web, use `--no-sandbox`: the user's computer is not involved. Say so in the report.

## 2. Write the brief

Send JSON to `FE brief --run <id>` on stdin:

```json
{"requests": ["..."], "setup": ["..."], "test": ["..."], "run": ["..."]}
```

- `requests`: the user's original request for this work and every later change to its requirements, in their exact words, oldest first. Leave out only parts that are not about what the work should do, such as doubts, guesses about where bugs are, or claims that something works. Never paraphrase.
- If the request is not in this conversation, ask the user for one or two sentences on what the work should do, then use their answer word for word. Do not infer a request from the code or commits.
- `setup`, `test`, `run`: plain commands from the project's documents or configuration, run from the project root, one per string and without comments. Setup may only install into the project folder or the home folder of the copy. Use `[]` for unknown ones. Never include secrets.

Then run `FE setup --run <id>`. It can take 10 minutes.

## 3. Start the reviewer

The reviewer must not know this conversation. Use the first way that works here:

**A. A new process.** Run `FE review --run <id>` and wait: it can take 30 minutes. It starts Codex or Claude Code, whichever is installed, with only its instructions and the brief. `--with codex` or `--with claude` picks one, and `--model <name>` picks a model. A different AI than the one that did the work is a good choice. Another AI command that reads its prompt from stdin works with `--command "<command>"`, but nothing stops it from reaching the user's files, so ask first.

**B. A new agent of your own tool**, if it can start one without this conversation's history. Start one for each `review-N` folder with exactly this text and nothing else:

> Read `<skill>/references/reviewer.md` and carry out the review described in `<BRIEF.md path from setup>`. Run every command as: `FE exec --unit <review-N folder> -- "<command>"`. Do not read or change files outside that folder.

If `FE check` in step 4 asks for a repair, use the same text for that folder, followed by: "Then do only what `REPAIR.md` next to the brief says."

**C. A new chat.** Run `FE export --run <id>`. Give the user the file and ask them to paste it into a new chat of any AI, with memory turned off, and to send you the answer. Remind them that it holds the project's code. If `files_under_review_not_shown` lists files, say so. Then wait. Send the answer unchanged to `FE import --run <id>` on stdin.

Never review the work yourself in place of the reviewer. If none of these is possible, the verdict is "Could not review".

