# Tightening briefs

Four briefs on the state of CogniFinance, written 2026-12-12 at the point where
feature work is declared finished. They are in dependency order: each one assumes
the one before it.

| File | Question it answers | Read it when |
|---|---|---|
| [01-state-of-the-program.md](01-state-of-the-program.md) | What is actually here, measured? | First. It is the evidence base for the other three. |
| [02-what-to-fix-first.md](02-what-to-fix-first.md) | What is broken today, ranked by consequence? | Before touching any code. |
| [03-architecture-verdict.md](03-architecture-verdict.md) | Is the structure sound, and where does it leak? | Before planning any refactor. |
| [04-what-is-safe-next.md](04-what-is-safe-next.md) | What can be changed without breaking something unrecoverably? | Before starting work. |

## How these were produced

Read-only inspection of the working tree, one full test-suite run on this machine,
and six independent reviews by fresh-context reviewers with no access to each
other or to this conversation (design critic, zoom-out, comprehension,
implementation readiness, structural, code-base details). Where a reviewer
contradicted a measurement, the contradiction was resolved against the files and
the corrected figure is used. Unverified claims are marked as such.

Nothing in the tree was changed. The board daemon at `http://127.0.0.1:4777`
was started for the review and is still running.

## The one-paragraph verdict

The features are in, and the ledger's core is in better shape than the rest of
the program suggests. The problem is not the product; it is that this checkout
cannot be diffed against the history that exists on GitHub, cannot be rebuilt
from its declared dependencies, and cannot honestly report its own health. Two of
the seven known defects sit on the passphrase-recovery path and one of them makes
that path unreachable today, so the recovery feature a user would reach for on
their worst day has never been exercised end to end. Fixing the defects is a
week. Making the program safe to change is the same week, spent on different
things, and it is the half that the defect list leaves out.

## What is out of scope here

No code was changed, no board card was moved, and nothing was committed. These
briefs propose; they do not act. Brief 4 names the point at which acting becomes
worthwhile.

## Corrections after author review (2026-12-12)

Three statements in the first draft were wrong, or true only in a narrower sense
than they were written. They are corrected here so the record shows what changed
and why.

1. **"There is no version control."** Wrong as written. The repository and its
   history are maintained on GitHub, and `Changelog.md` records what changed. What
   is true is narrower: this checkout's `.git` directory is a stub (only `hooks/`,
   no `HEAD`, no objects, no config), and so is the October copy under
   `CogniFinance BackUp\Oct_5_2026\`. Nothing on this machine can diff against the
   committed history, so the *local* rollback story is the one that is missing.
   Briefs 1 and 4 were revised. The recommendation changed from `git init` followed
   by a fresh commit — which would fork the real history — to attaching this folder
   to the existing history: `git init`, add the remote, `git fetch`, then
   `git reset origin/main` (mixed, never `--hard`), which adopts the 34 public
   commits and leaves the working tree, including the four days of unpushed work,
   intact.
2. **The changelog.** The first draft implied it is not a change record. It is:
   detailed, honest, and written by someone who can see the code. Two limits are
   still worth knowing: it carries no dates, so ordering relies on version
   numbers, and no entry mentions any of the live defects.
3. **The keys are not a finding.** The initial draft flagged the RSA key at
   `test/ui/ssh-key-2026-11-30.key` as a stray credential to remove. The author's
   position is that these are local test keys: not uploaded, not backed up, safe,
   and deliberately left in place, possibly to be uploaded by a later automation.
   The briefs do not recommend deleting or rotating them. On 2026-12-12 the author
   asked for one guard anyway: `test/ui/ssh-key-*.key` is now an ignore entry in
   `.gitignore`. The key files themselves are untouched. Confirm which key it is before deleting
   it, and check whether an older commit already contains it.
