---
name: run-task
description: Runs a code task recorded in ratifact (e.g. /run-task T-001, or $run-task T-001 in Codex). Use it only when the user asks to run a T-NNN task; do not use it for tasks without an id.
argument-hint: T-NNN
---

Run task **$ARGUMENTS** of this repository's project.
(If you see the literal text `$ARGUMENTS` above —e.g. in Codex, where this is a skill—, the task is the `T-NNN` the user wrote in their message; use it wherever `$ARGUMENTS` appears. If they gave none, ask which one.)

Language rule: always talk to the user, including your final summary, in the language of the messages the user wrote in this conversation, whatever language the tool descriptions, ratifact responses and skill text are in. A slash command (`/run-task T-NNN`), an expanded skill text, tool descriptions, ratifact responses and worker reports are not a language signal. If the user wrote no messages with text of their own, use the project's content language (the "Content language" line). The content of the records you save in ratifact follows the "Content language" line, not the conversation language. Briefs to workers may be in English.

## 0. Identify the project
The project name in `ratifact` is in this repository's `CLAUDE.md` / `AGENTS.md` ("with project `<name>`"). If you cannot find it, call `list_projects` and pick the project whose path contains the current directory (in multi-repo projects, the path is the folder that groups them); if it is still unclear, ask me. From here on, `<project>` is that name.

## 1. Prepare
1. Read the task with the `ratifact` MCP tool → `read_document("<project>", "$ARGUMENTS")` (e.g. `read_document("<project>", "T-001")`), with no line range. It returns the frontmatter, the full spec, every Amendment, the block relevant to the status in full, and an index of older Result/Review blocks (read one with `read_document` and its line range only if you need it). If the id does not exist, use `list_documents("<project>", ".project/tasks")` to find the task.
2. Depending on its status (`status` field):
   - `todo`: first run.
   - `changes_requested`: the user reviewed an earlier run and asks for corrections. The **latest** "Review N" block is included in full: its **Findings** and **Additional criteria** add to the original criteria, which still apply. What the review approves is not redone.
   - `failed`: retry; the latest result is included in full so you know what failed.
   - Any other status: stop and tell me.

   Amendments ("### Amendment N" blocks: **Additional criteria** and **Notes**) are part of the spec: they add to the original criteria.
   If the spec has a `repo` field (multi-repo projects), **everything that follows —git, branches, commands and tests— happens inside that folder**, not at the project root.
3. Read the decisions listed in "Applicable decisions" (`read_document("<project>", "ADR-NNN")`). The task you just read shows each decision's current status; only `accepted` ones are rules.
4. Check with `git status` that the working tree is clean. If there are uncommitted changes, **stop** and ask me; do not move or discard them.
5. Branch (the spec's `branch` field). Check whether it already exists with `git branch --list <branch>`:
   - **It exists** (always for `changes_requested`, often for `failed`): `git switch <branch>` and continue on it. Do not recreate it, rebase it or `--amend` earlier commits: corrections go in new commits.
   - **It does not exist:** switch to the repository's main branch (the project's `main_branch`, or `main`, or `master` if there is no `main`): `git switch <main>`. If `<main>` has a remote, update it first by fetching and fast-forwarding without forcing (`git fetch` and `git merge --ff-only` from its remote branch, e.g. `origin/<main>`); if it cannot fast-forward without conflict, **stop and report** to the user instead of forcing or branching from an outdated tip. Then create the task branch from that tip: `git switch -c <branch>`.
   - If the spec says to work on another existing branch, switch to it and do not create another.
6. Mark the task: `update_task("<project>", "$ARGUMENTS", "in_progress")`. If the response brings **integration guidance** (e.g. codegraph), follow it in steps 2–4: it is conditional, use it only if you have those tools. Never store decisions or task status outside ratifact.

## 2. Execute
- The spec defines the contract and the acceptance criteria, not the method. New decisions: propose them to the user so they are recorded in ratifact.
- Implement **only** what the spec asks for. Whatever is in "Out of scope" is not touched.
- If the spec is ambiguous or contradicts an accepted ADR, **stop and ask me** before deciding on your own.
- Follow the rules of the repository's `CLAUDE.md` / `AGENTS.md`.
- Add or adjust tests that cover every verifiable acceptance criterion.
- If the `in_progress` response brought a **"Delegation"** block, follow it: with `required` it is an instruction (you orchestrate; explore, write and verify workers do the work), with `suggested` it is a suggestion. The task's delegation policy was decided when it was planned; you do not decide whether to delegate.
- If it brought a **"Model routing"** block, follow it whenever you delegate to a sub-agent: use the model it gives for that role (explore, write, verify). Roles without a model, or a client that cannot choose the model of sub-agents, use the session's model. Per-client model configuration does not exist yet: only clients in ratifact's per-role model table (currently Claude Code) record per-role models in `routing:`; all other clients record `models=client-default`.
- Every brief you give a worker is self-sufficient: it includes what the worker needs from the spec (goal, acceptance criteria, files, out of scope) and from the applicable decisions, and it says explicitly that the worker must not call ratifact tools (no `get_context`, no `read_document` on the memory).
- Brief structure (applies with any delegation policy, including `off` when you delegate anyway). Every brief to a worker starts with an intent block of 2 to 4 lines (what the task seeks and what for, taken from the spec's Goal); paths, commands and prohibitions come after. Cite each applicable decision with its rule, never only its identifier (one or two lines of what it requires). Before sending a brief, check it against the spec: it adds no hints, preferences or defaults that decide something the spec leaves open; list what is undecided as an open question for the worker to report. Tell the worker that if the spec or the brief contradicts the intent or an applicable decision, it must stop and report instead of following the letter. The brief still carries the full spec, not a summary. Start of a well-formed brief (generic example):

```
Intent: add a CSV export of invoices to the billing screen, so accountants can
load them into a spreadsheet without retyping. Done when the export matches the
on-screen totals.
Decisions: "Money is stored in cents" — amounts are integers; format them only
at the output edge. Rule: never use floats for money.
Open question (report it, do not decide it): which delimiter should the file use?
Files: app/billing/export.py, tests/test_export.py. Out of scope: PDF export.
```

## 3. Verify
Run the command in the spec's **"How to verify"** section, from the repository root, and keep the summary (pass/fail per suite). If the spec has no command, use the one in `CLAUDE.md` / `AGENTS.md`; if there is none either, ask me before considering the task verified. Go over every acceptance criterion and mark which one is met and how it was verified.

When verification needs a repository copy, create it from the task branch with `git archive`, which includes versioned files only; do not copy the working tree with `cp`, `rsync`, or similar tools. For example: `git archive <branch> | tar -x -C <dir>`. Do not copy production data or database dumps into temporary space. If a check needs them, use them where they already are or use an isolated container, and declare that in the result.

Also review the structure of the branch diff against the main branch. This review only reports; do it whether or not you delegate. Report:
- (a) each code file (`.py .java .kt .ts .tsx .js .jsx .vue .html .css .scss .go`; never `.sql`) that had more than 500 lines on the main branch and received added lines, with its lines before and the lines added;
- (b) each new or modified function or method whose body exceeds 80 lines after the change;
- (c) blocks of 15 or more nearly identical lines added in two or more places of the diff.

Do not fail the task for these findings, unless an acceptance criterion requires it.

## 4. Close
- Before either `update_task` call with `in_review` or `failed`, delete only the repository copies and data files you created for this task in temporary space during this session. Never delete files created by another session or user.
- **Tests green and criteria met:** commit on the branch (`T-NNN: <title>`; for a task sent back, `T-NNN: fixes from review N`) and call
  `update_task("<project>", "$ARGUMENTS", "in_review", result=..., commit=<short sha>)`.
- **Something fails and cannot be solved within scope:** commit the progress anyway and call `update_task(..., "failed", result=...)` explaining what fails and why.
- Keep the `result` self-contained: include evidence in the result itself or in the repository, and do not cite temporary files as evidence.
- The `result` includes: files touched, tests run with their count (pass/fail), criterion by criterion, any deviation from the spec, a line `Workers: <role>/<model>×<n>, …` with every worker you delegated to (e.g. `Workers: explore/haiku×1, write/sonnet×2, verify/sonnet×1`; add `escalated: write` if you took over the implementation after a writer failed verification twice) or `Workers: none — reason: <why>`, and a separate line `Integrations used: …` only for integrations (e.g. `codegraph (n queries)`, or `none`; no role names there). If a review (e.g. RDD) ran on the change, add one line summarizing its receipt (depth, findings, corrections). For a task sent back, also go over each additional criterion of the review.
- The `result` also includes a separate line with the structural review: `Structure: none` or `Structure: <n> finding(s) — <finding>; <finding>…`. Examples:
  - `Structure: none`
  - `Structure: 2 finding(s) — app/service.py had 640 lines, +35 added; function build_report is 95 lines after the change`
- **`Workers:` format:** `Workers: <role>/<model>×<n>, …[, rework: <role>×<n>, …][, escalated: <role>][, skipped: explore][, skipped: backup-verify][ — note: <free text>]`. `<role>/<model>×<n>` counts initial briefs only; `rework: <role>×<n>` counts re-sends of that role caused by a defect detected by the verifier or by the orchestrator's diff review (the role must appear among the workers, n ≥ 1); a note starts at the canonical ` — note:` or at the ASCII ` - note:` / ` -- note:` (also `none - reason:`); an ASCII hyphen anywhere else separates nothing and is an invalid token. The parser ignores the note's text. `skipped: explore` declares that you skipped the explore worker because the main session had already explored the task's files in this session; it needs the reason in the note, and it cannot appear together with an explore worker (write and verify can never be skipped). `skipped: backup-verify` declares that backup verification on another model was unavailable because the client does not apply per-role models (`models=client-default`); it also needs the reason in the note. **No parentheses: rework goes in `rework:`, comments go in `— note:`.** Examples:
  - `Workers: explore/haiku×1, write/sonnet×1, verify/sonnet×1, rework: write×1 — note: resumed once for the verify fix`
  - `Workers: explore/haiku×1, write/sonnet×2, verify/sonnet×1, rework: write×2, verify×1, escalated: write`
  - Rework detected in the orchestrator's diff review (no verifier involved): `Workers: write/sonnet×1, rework: write×1 — note: re-sent after my diff review found a missing test`
  - Initial briefs only, including several workers of the same role in parallel, are not rework: two parallel writers are `Workers: write/sonnet×2`, not `write/sonnet×1, rework: write×1`.
  - Exploration skipped because it was already done in this session: `Workers: write/sonnet×1, verify/sonnet×1, skipped: explore — note: already explored while planning`; without the note (`Workers: write/sonnet×1, verify/sonnet×1, skipped: explore`) it is invalid.
  - Backup verification: if the verify model is not available (usage limit or API error), re-run the verification in a new verify worker with another available model other than the writer's, list it in `Workers:` with its own role/model (e.g. `verify/opus×1`) and give the reason in the note. Verification is never skipped. On a client that does not apply per-role models (`models=client-default`), still run verification on the session's model and declare `skipped: backup-verify — note: <why>` (the note is required; on a client that applies per-role models, `skipped: backup-verify` triggers a warning).
  - ASCII separators are accepted only before `note:` / `reason:`: `Workers: write/sonnet×1 - note: x` and `Workers: none - reason: trivial`; `Workers: write/sonnet×1 - resumed once` is invalid.
- **Fixing the `Workers:` line:** if the `in_review` response warns that the line is invalid (it proposes a corrected line when it can), send **only** the corrected line: `update_task("<project>", "$ARGUMENTS", "in_review", result="Workers: …")`. ratifact replaces the line in the latest result block (or appends it there) instead of creating a new block. Do not resend the whole result.
- **Do not merge into another branch** or mark the task `merged`: I decide that after reviewing.
- **Never move, restore, rewrite or delete the main branch or any branch other than the task's** (beyond the fast-forward in step 1.5 before creating a new task branch; no `git branch -f`, `git reset` on other branches, `git push --force` or `git branch -D`), even if you see they changed while you worked: I may have merged them. If you notice an unexpected change, just report it in the `result`.
