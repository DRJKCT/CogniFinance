# Local Model Extraction — Owner Guide

This guide is the owner's contract for the local-model experiment (Local AI
Slice 3, `docs/designs/local_model_extraction.md`). It covers what the
experiment does, how to configure a user-supplied local runtime and weights,
how to verify the manifest, the privacy and trust boundary, the kill criterion
and how to run the harness on the synthetic challenge corpus and the labelled
private real corpus.

**State of the record.** Slice 3a shipped the runtime, the selection contract,
the challenge corpus, the fake runtime and the harness decision block; Slice 3b
wired the model into `PdfWorksheetThread`. Slice 3c ran the real Qwen3.5-4B and
Qwen3.5-9B models on the synthetic challenge corpus after fixing a prompt
worked-example defect (`PROMPT_VERSION` `"2"`). Both challenge feasibility runs
**failed**; the labelled real corpus is not on the machine, so the real-corpus
decision is **deferred — real corpus pending** (see "Decision record (Slice
3c)" below and `docs/statement_corpus.md`). The model is **off by default** and
remains off after Slice 3 regardless; enabling it for users is a later,
separate change after the real-corpus pass.

## What the experiment does

The model is a **selector**, never a writer. The application reads the
document's lines and words, letters each word, and sends one prompt to a
user-supplied local executable on this machine over loopback. The model replies
with JSON containing only:

- base-26 line ids (`a`..`z`, `aa`, ... over the document's clustered lines),
- a role letter per word (`D` date, `A` amount, `B` balance, `I` ignore,
  `S` description word),
- a kind (`row`, `cont`, `opening`, `closing`, `total`) and an optional
  `date_order` hint (`dmy`, `mdy`, `ymd`).

The application then resolves that selection to source words and **derives
everything itself**:

- The **description** is the contiguous source words strictly between the last
  `D` word and the first `A`/`B` word on the row line, excluding CR/DR marker
  words, plus every word of the `cont` lines that follow the row. Role letters
  inside the span do not change it.
- The **amount** is the single money-shaped `A` word plus any CR/DR-shaped word
  immediately before or after it (on the row line, whatever its role letter).
- The **balance** is the single money-shaped `B` word when present.
- Every date, amount and balance is parsed by the existing money/date code;
  account type, sign rule, currency and the balance chain / statement total are
  the existing deterministic rules. The three sign rules are the only ones:
  `balance_chain`, `cr_dr`, `credit_card_charges`.
- The **census** (`rows_on_document`) is the model-independent D6 predicate
  over the document lines (a line with at least one date-shaped token and at
  least one money-shaped token, excluding only `page X of Y` / `card number`
  footers and the summary phrases; no title-area exclusion; the model's
  validation lines are not excluded).

A reply containing **any digit** is rejected whole; any digit anywhere makes
the reply unusable. Identity is the unchanged fingerprint formula
(`file_key::date::desc[:40]::amount::occurrence`): no fingerprint module or
`attach_statement_ids` call is edited, and two profiles that select the same
row lines and the same `D`/`A` words produce the same id set.

In the app the model is the **last step of the automatic chain**: deterministic
parser → matching template → positional engine → **model** → abstain. It runs
only when the three earlier steps produced no rows and the PDF has a text
layer; a clean statement never reaches it, a partial geometry read is not
retried, and an image-only PDF stays `NO_TEXT_LAYER`. (This card wires the
chain and the harness; the `PdfWorksheetThread` wiring is Slice 3b.)

`model_only` is a harness-only producer that calls the model on every document
for the head-to-head measurement; it is not an app path.

## Enablement: `STATE_DIR/local_ai.json`

Enablement is **configuration-file only** in this slice (no UI toggle, no
environment override). The config lives at:

```text
config.STATE_DIR / "local_ai.json"
```

where `config.STATE_DIR = config.BASE_DIR / "SystemState"` and `config.BASE_DIR`
is `COGNIFINANCE_BASE_DIR` or `~/CogniSuite` by default — outside the
repository. The harness takes `--local-ai-config PATH` explicitly and still
refuses a config inside the project root.

A missing file, unparseable JSON, `enabled` not `true`, a malformed schema, a
command missing any of `{host}`, `{port}`, `{weights}`, or a config path inside
the project root → the model is **disabled**; the reason is logged and the app
behaves exactly as today (no `MODEL_*` message).

```json
{
  "enabled": true,
  "runtime": {
    "command": ["C:\\path\\to\\llama-server.exe", "-m", "{weights}",
                "--host", "{host}", "--port", "{port}", "-c", "32768",
                "--load-mode", "none"],
    "max_lines": 150,
    "max_prompt_chars": 60000,
    "max_output_tokens": 4096,
    "startup_timeout_s": 90,
    "request_timeout_s": 300,
    "memory_ceiling_mb": 8192,
    "json_mode": true
  },
  "weights": {
    "path": "C:\\Users\\Jeremy\\AI\\local_model\\weights\\Qwen3.5-9B-Q4_K_M.gguf",
    "manifest": "C:\\path\\to\\model_manifest.json"
  }
}
```

Validation: `enabled` must be boolean `true`; `runtime.command` is a non-empty
list of strings containing all three placeholders; `max_lines`,
`max_prompt_chars`, `max_output_tokens`, `startup_timeout_s`,
`request_timeout_s` and `memory_ceiling_mb` are positive integers; `json_mode`
is a boolean; `weights.path` and `weights.manifest` are non-empty strings.
Missing runtime keys take the defaults shown. Code constants (not config keys):
`temperature = 0`, `rss_interval_s = 0.2`, `cancel_poll_s = 0.2`.

`{host}` is always `127.0.0.1`, `{port}` is a free loopback port the app
allocates for the child, and `{weights}` is the weights path; there is no shell
and no endpoint URL in the config.

## Manifest and weights

The manifest is a JSON file with:

| Field | Rule |
|---|---|
| `id` | non-empty string; the model id recorded in diagnostics and the `model` block |
| `family` | non-empty string |
| `revision` | non-empty string (e.g. the upstream repository + commit) |
| `quantisation` | non-empty string (e.g. `Q4_K_M`) |
| `sha256` | 64 hex; the streamed SHA-256 of the weights file (lower-case) |
| `size_bytes` | optional positive integer; when present it must equal the file size |
| `license_spdx` | non-empty string (e.g. `Apache-2.0`) |
| `commercial_ok` | boolean; must be `true` for the artifact to be enabled |
| `context_tokens` | positive integer; must be at least `max_output_tokens + ceil(max_prompt_chars / 3)` (24,096 with the defaults) |

Before the first spawn in a process the runtime verifies, in this order:
weights and manifest outside `config.PROJECT_ROOT`; readable; manifest valid;
`commercial_ok is True`; `context_tokens` at least the bound; the streamed
SHA-256 equals `sha256`; `size_bytes` matches when given. The SHA-256 is
streamed in 1 MiB chunks (a one-off multi-second read on a ~4.5 GB file) and
the successful verification is cached by path + size + mtime. Any failure is
`MODEL_UNAVAILABLE` at the first document that reaches the model (the harness
reports exit 2 for an in-repo weights or manifest path before running).

To build a manifest on Windows (PowerShell):

```powershell
$weights = "C:\Users\Jeremy\AI\local_model\weights\Qwen3.5-9B-Q4_K_M.gguf"
$sha = (Get-FileHash -Algorithm SHA256 -Path $weights).Hash.ToLower()
$size = (Get-Item $weights).Length
@{
  id = "qwen3.5-9b-q4_k_m"; family = "qwen"
  revision = "unsloth/Qwen3.5-9B-GGUF@3885219b6810b007914f3a7950a8d1b469d598a5"; quantisation = "Q4_K_M"
  sha256 = $sha; size_bytes = $size; license_spdx = "Apache-2.0"
  commercial_ok = $true; context_tokens = 32768
} | ConvertTo-Json | Set-Content -Encoding utf8 "C:\Users\Jeremy\AI\local_model\manifest_qwen3.5-9b.json"
```

**Licence check.** The manifest is the gate: `commercial_ok` must be `true`
and the owner owns that decision. The recommended set is Apache-2.0 — Qwen3.5-4B
Q4_K_M first (speed floor; fits the 4 GB GPU), then Qwen3.5-9B Q4_K_M (7–9B
target), both run in non-thinking mode (Qwen3.5 thinks by default; pass
`enable_thinking=false` through the runtime's chat-template kwargs — see the
recipe), with Granite 4.x or Mistral as fallbacks if the family fails. LFM2 (below its US$10M annual-revenue threshold), Llama and Gemma are
not in the recommended set; an artifact with `commercial_ok: false` is refused
by the manifest gate and can be run only if the owner edits the manifest and
owns the licence decision (R17). The application verifies the declared
`sha256` and `size_bytes`; it cannot verify the licence itself.

## Runtime recipes (user-supplied, outside the repository)

The runtime is a user-supplied local executable speaking OpenAI-compatible
chat completions over loopback. It must accept the argv the config gives it
(the app substitutes `{host}`, `{port}`, `{weights}`), serve `GET /v1/models`
(200 when ready) and `POST /v1/chat/completions`, and listen on
`127.0.0.1:<port>` only. Child stdout/stderr go to `DEVNULL`.

- **llama.cpp `llama-server` (recommended):** `llama-server -m {weights}
  --host {host} --port {port} -c 32768 --load-mode none`. (`--load-mode none`
  is the no-mmap recipe: load the weights into private commit so the Job
  Object memory limit covers them; older llama.cpp builds spelled it
  `--no-mmap`; build b13732 rejects `--no-mmap` and uses `-lm/--load-mode` with
  `auto|none|mmap|mlock|mmap+mlock`.) For Qwen3.5 models add the
  non-thinking switch, e.g. `--chat-template-kwargs "{\"enable_thinking\":false}"`
  (verified with build b13732; `--reasoning-format deepseek` keeps any stray
  thought tags out of `content`; the 3c run uses the
  `C:\Users\Jeremy\AI\local_model\` tree). Pass `--load-mode none` so the
  weights are private commit: the Windows Job Object memory limit then covers
  them (with mmap the file-mapped weights are not counted by the commit limit
  and only the 0.2 s sampler guards the ceiling). `-c 32768` or more gives the
  manifest's `context_tokens` bound room. Observed on the dev machine
  (2026-12-27): Qwen3.5-4B fits the 8192 MB ceiling (challenge v2 run
  `peak_total_mb` 7168.7 MB); Qwen3.5-9B does not (`peak_total_mb` 9135.3 MB in
  the v2 run; the best compliant diagnostic variant, mmap with `-c 32768`,
  reached 8319.1 MB) — see the Decision record.
- **Basalt `serve`:** `C:\Users\Jeremy\AI\Basalt\bin\basalt.exe serve --host
  {host} --port {port} ...` with the weights path substituted for `{weights}`
  (OpenAI/Anthropic HTTP; use its OpenAI-compatible endpoints).
- **Ollama:** its OpenAI-compatible endpoint (0.40) can be put behind a small
  user-supplied wrapper command that translates the argv/port; the app does not
  start an Ollama service itself (the app must own the child for the kill
  switch and memory ceiling; an endpoint URL is not accepted in the config).

The config holds a **command, not a URL**: the app cannot be pointed off the
machine. A user-supplied runtime can still write its own logs or open its own
sockets; that is the owner's trust decision (see Privacy below).

## Child lifecycle, kill switch, memory and orphan guard

- The runtime is a state machine `stopped → starting → ready → failed`. The
  child is spawned lazily on the first document that reaches the model step
  (never at app startup, never for a clean statement or a scanned PDF), reused
  across the files of one run, and terminated when the run ends (`close()` in
  the thread's `finally`), on app exit (`atexit`), on user cancel, on the single
  request timeout and on a memory-ceiling breach.
- Any kill or transport failure marks the runtime `failed`; the next file
  starts a fresh child on a fresh port. After **two consecutive start
  failures** the model is disabled for the remainder of the run: later
  model-needing files get `MODEL_UNAVAILABLE` without spawning. Files the
  pre-model chain resolves still import normally.
- **Memory ceiling:** a Windows Job Object carries `KILL_ON_JOB_CLOSE` (the
  primary orphan guard: if the app dies, the child tree dies) and the memory
  limit (`ProcessMemoryLimit` and `JobMemoryLimit` = `memory_ceiling_mb`, with
  `JOB_OBJECT_LIMIT_JOB_MEMORY` and `JOB_OBJECT_LIMIT_PROCESS_MEMORY` set). A
  0.2 s sampler of the child tree's **private commit plus working set** records
  `peak_total_mb` (with `peak_commit_mb` and `peak_working_set_mb` components
  and a sample count) and kills at `memory_ceiling_mb` as the secondary guard
  for file-mapped weights. The peak includes any breach sample. A Job Object
  memory kill is reported as `MODEL_MEMORY`. An unmeasurable tree is
  `MODEL_UNAVAILABLE` (fail-safe). GPU/VRAM is out of scope and recorded as
  "not measured".
- **Request timer:** one timer per request (`request_timeout_s`, default 300 s;
  it also covers the one-time JSON-mode fallback). There is no separate
  document deadline.
- **Cancel:** polled every 0.2 s; the child tree is killed within ~0.3 s and
  the in-flight file raises `MODEL_CANCELLED`.
- **JSON-mode fallback:** `json_mode: true` sends
  `response_format: {"type": "json_object"}`; a runtime that rejects it with
  HTTP 400 is retried once without it and `constrained: false` is recorded.
- **HTTP mapping:** 400/413 → `MODEL_UNRESOLVED` (limit or unusable request;
  the child stays alive); any other non-200 or a connect/transport failure →
  `MODEL_UNAVAILABLE`; the response content is the reply text (a reply with a
  digit or unparseable JSON is `MODEL_OUTPUT` after one retry). Failure details
  contain ids, codes, counts and HTTP statuses only — never prompt text, reply
  text, statement words or HTTP bodies.
- **Non-Windows:** no Job Object and no sampler; only `terminate()`/`atexit`
  apply (recorded limitation, not a supported experiment platform).

Messages (one per code, defined in `model_runtime.py` and re-exported by
`model_extract.py`):

| Code | User-visible message |
|---|---|
| `MODEL_UNAVAILABLE` | The local model is not available. The PDF was not imported. |
| `MODEL_TIMEOUT` | The local model did not finish in time. The PDF was not imported. |
| `MODEL_MEMORY` | The local model used too much memory and was stopped. The PDF was not imported. |
| `MODEL_OUTPUT` | The local model's answer could not be used. The PDF was not imported. |
| `MODEL_UNRESOLVED` | The local model could not read this statement. The PDF was not imported. |
| `MODEL_CANCELLED` | The local model was stopped. The PDF was not imported. |

`NO_TEXT_LAYER` is unchanged. A `MODEL_*` failure is a failed file, not a
layout abstention.

## Privacy and the owner trust boundary

- The prompt is sent only to the loopback child the app spawned, over
  `http.client.HTTPConnection("127.0.0.1", port)` — stdlib `http.client` has
  no proxy lookup and no redirect following (no `HTTP_PROXY`/`http_proxy`
  honouring, no redirect target). After readiness the parent runs a
  **bind-scope probe** to the machine's non-loopback IPv4 address on the
  allocated port: an accepted connection means the runtime is bound beyond
  loopback and is killed with `MODEL_UNAVAILABLE`; a refused probe is the pass
  case. The port-allocation race (another local process taking the port
  between allocation and bind) is accepted and documented as in the same trust
  domain as the runtime.
- The prompt and reply are not logged or persisted; failure details are
  statement-free; child output is discarded. The `model` block records the
  model id, the manifest SHA-256, the prompt version, timings, memory and
  counts — no statement text.
- Weights are hash-verified; the config, weights and manifest must stay outside
  `config.PROJECT_ROOT` (a config inside the repo disables the model; in-repo
  weights or the manifest → `MODEL_UNAVAILABLE`, harness exit 2). The private
  real corpus and its reports stay outside the repository (the harness refuses
  a non-synthetic corpus or report inside the project root).
- **Owner trust boundary:** the runtime binary is user-supplied and outside the
  package audit; the manifest hash covers the weights, not the runtime. The
  app cannot detect or prevent a runtime that writes its own logs or opens its
  own sockets (R10). That is the owner's trust decision as the party who
  supplies the runtime. The app itself makes no other network request (no
  download, no telemetry).

## The kill criterion (D13) and the `model` decision block

The kill criterion is pre-registered: it is the harness's `model` block, not
the 2b-2 geometry `bar`. `evaluated` is `("model" in producers and corpus.id !=
SYNTHETIC_CORPUS_ID)`; `decisive` is `_corpus_kind(corpus.root) ==
"non_synthetic"` (true only on the labelled real corpus; false on the
challenge corpus). The block's `census` is an independent all-document
comparison of the app census with the labels' `expected_candidates`; a
mismatch makes the run `inconclusive` (`pass: null`), not failed — reconcile
the labels or the predicate with `--validate-corpus` first.

The 13 required checks (slugs in `checks[].check`):

| # | Check | Threshold |
|---|---|---|
| 1 | `silent_wrong_rows` | `== 0` |
| 2 | `row_accuracy` | `>= 0.95` |
| 3 | `abstention_unexpected` | `== 0` |
| 4 | `abstention_ok` | `== expected_abstain_docs` |
| 5 | `failed_expected_abstain` | `== 0` (expected-abstain documents whose failure code is a `MODEL_*` other than `MODEL_UNRESOLVED`; an expected-abstain document that ends as an abstention still counts toward `abstention_ok`) |
| 6 | `shortfall` | total over expected-rows documents `<= floor(0.02 × L)` (L = label rows over those documents) **and** 0 on every balance-chain document (label `oracle == "balance_chain"`) |
| 7 | `cannot_post` | `== 0` |
| 8 | `balance_mismatches` | `== 0` on balance-chain documents (count only; the reported metric is the count over all documents) |
| 9 | `forbidden_codes` | none of `ORACLE_MISMATCH`, `CURRENCY_MISMATCH`, `PARSE_ERROR` (`CENSUS_MISMATCH` is not in this list) |
| 10 | `max_chat_s` | `<= 120` on the challenge corpus; `<= 300` on the real corpus (challenge chat_s set = expected-rows documents that actually sent a request) |
| 11 | `cold_start_s` | `<= 90` (the first model document's `hash_s + startup_s`) |
| 12 | `memory` | no `MODEL_MEMORY` kill and `peak_total_mb <= ceiling_mb` (8192 by default; max over the producer's lifetime) |
| 13 | `value` | challenge: every expected-rows document resolved; real: `auto_abstained_expected_rows_docs >= 1` and `model_resolved_docs >= 1`; an empty auto-abstained set is `inconclusive` |

`reported` (not checks): `silent_wrong_docs`, `recall`, `precision`,
`balance_mismatches` over all documents. `latency` reports `median_chat_s`,
`max_chat_s`, `budget_s`, `cold_start_s`; `memory` reports `peak_total_mb`,
`peak_commit_mb`, `peak_working_set_mb`, `ceiling_mb`, `interval_s`, and
`gpu_vram: "not measured"`; `value` reports `expected_rows_docs`,
`expected_rows_docs_resolved`, `auto_abstained_expected_rows_docs`,
`model_resolved_docs` and `partial_geometry_docs` (auto rows > 0 with
shortfall > 0 or `lines_skipped` > 0). `reason` is set only on `inconclusive`
and `not_evaluated` (e.g. "census disagreement — reconcile the label or the
predicate before the decisive run", "auto producer not run", "corpus has no
geometry-abstained readable document", "model producer not run"); `pass` is
`all(checks)` when evaluated and not inconclusive, else `null`. The challenge
state counts `Ready 12 / Unverified 14 / Cannot post 0` are a challenge-only
expectation.

A failed real run is a legitimate result: the model is not enabled (it stays
off or is removed) and the report records the failing check; the strict bar is
not softened after seeing the run. If the real corpus is not available when the
experiment runs, the challenge run is feasibility only (`decisive: false`), the
model stays off, and the decision is recorded as deferred rather than passed.

## Running the harness

The harness is Qt-free and writes reports where you point it. Real-corpus
reports and the corpus itself must stay outside the repository. Run the
commands from the repository root with the project venv; the auto synthetic
corpora are generated into the OS temp directory and removed in a `finally`
(leave `TMP`/`TEMP` unset for those runs).

```powershell
# 1. Census pre-screen: 16/16 ok on the 16-document bar corpus, 6/6 ok on the
#    challenge corpus.  The existing "Corpus valid:" line is followed by one
#    "<id>: app=N expected=M ok|MISMATCH" line per document and "census K/N ok";
#    exit 0 when all match, 2 otherwise.
python statement_eval.py --synthetic --validate-corpus
python statement_eval.py --synthetic-challenge --validate-corpus
python statement_eval.py --corpus C:\statements\validated --validate-corpus

# 2. Challenge run with the fake runtime (plumbing/feasibility, no weights).
#    Expected: exit 0; model block evaluated true, decisive false,
#    status "pass", pass true, reason null, census {checked 6, ok 6,
#    mismatched 0}, value 5/5/5/5/0; bar.pass null with reason
#    "the challenge corpus is the model decision set"; 26/26 correct;
#    Ready 12 / Unverified 14 / Cannot post 0; auto abstains on all six;
#    model_only 26/26 (the expected-abstain document abstains MODEL_UNRESOLVED).
python statement_eval.py --synthetic-challenge `
    --producer auto,model,model_only --local-ai-config <fake cfg> `
    --md <tmp>\report.md --json <tmp>\report.json

# 3. Real model, challenge corpus (feasibility): 4B first, then 9B.  The 3c
#    runs wrote the reports and logs under _gate_tmp/slice3c/ (synthetic
#    challenge data, gate temp); real-corpus reports stay outside the repo.
#    Record the model block (census, checks, latency median/max, cold start,
#    peak_total_mb, value, partial_geometry_docs, status, pass, decisive,
#    reason) and the per-document outcomes.
python statement_eval.py --synthetic-challenge --validate-corpus
python statement_eval.py --synthetic-challenge `
    --producer auto,model,model_only --local-ai-config <real cfg> `
    --md <outside>\challenge_report.md --json <outside>\challenge_report.json

# 4. Real corpus (decisive): pre-screen the geometry abstentions first, then
#    the full run.  The bar block keeps the unchanged 16-document thresholds
#    and is reported, not gated, for the model decision (state_counts is a
#    synthetic-corpus expectation).
python statement_eval.py --corpus <real dir> --validate-corpus
python statement_eval.py --corpus <real dir> --producer auto `
    --md <outside>\real_auto.md --json <outside>\real_auto.json
python statement_eval.py --corpus <real dir> `
    --producer deterministic,template,positional,auto,model,model_only `
    --local-ai-config <real cfg> `
    --md <outside>\real_report.md --json <outside>\real_report.json
```

Exit codes: `0` ok, `2` corpus/schema/path/config error (including a refused
in-repo path, a model producer named with a missing/disabled/invalid config, or
a census disagreement in `--validate-corpus`), `3` unknown/empty producer, or a
`model`/`model_only` producer named without `--local-ai-config PATH`. The
`--producer` default is the geometry producers only (`deterministic`,
`template`, `positional`, `auto`), independent of `--local-ai-config`; `model`
and `model_only` run only when named (each caches one source; producers run
sequentially, one child at a time, each closed after the run).

`--write-fixtures DIR` still writes the 16-document synthetic corpus. There is
no `--write-challenge-fixtures`; to write the challenge corpus outside the
repository for inspection, run:

```powershell
python -c "from statement_challenge import generate_challenge_corpus; generate_challenge_corpus(r'C:\statements\challenge')"
```

**16-document regression with the model enabled** (3a harness; the app-path
regression is Slice 3b):

```powershell
python statement_eval.py --synthetic `
    --producer deterministic,template,positional,auto,model `
    --local-ai-config <fake cfg> --md <tmp>\report.md --json <tmp>\report.json
```

Expected: `bar.pass: true` unchanged for `template`/`positional`/`auto`;
`model` block `evaluated: false` (`status: "not_evaluated"`, `pass: null`,
`census: {checked: 16, ok: 16, mismatched: 0}`); model rows identical to `auto`
where `auto` resolves; `scanned_empty` → `NO_TEXT_LAYER`;
`headerless_ambiguous` reported (the chain reaches the model only there; its
positive printed amounts are signed wrong without an opening balance, so the
model block's checks show the regression: 2 silent-wrong rows and the mismatch
document's 3 `Cannot post` rows, not gated); deterministic baseline unchanged
(6 attempted, 18 label rows, 15 extracted/paired, 13 correct, 2 silent-wrong,
`ORACLE_MISMATCH` 1, census 2 ok / 4 unknown, Ready 6 / Unverified 9).

## Limitations

- **Text-layer only; no OCR.** An image-only PDF stays `NO_TEXT_LAYER` and never
  reaches the model. SMB invoices and receipts are out of scope.
- **Three sign rules only** (`balance_chain`, `cr_dr`, `credit_card_charges`);
  no `default_outflow`, no `debit_credit` rule, no two-amount-column layouts.
- **Row line shape:** a row line is date → description words → amount →
  optional running balance, on one line. A row whose amount is on a separate
  line is out of scope (continuation lines carry description words only); such
  rows surface as shortfall/skipped rows, not silent-wrong rows.
- **One model per run**, from the config; no per-file model selection.
- **No partial-geometry fallback:** a layout the pre-model chain reads only
  partially (rows > 0 with shortfall/skipped lines) never reaches the model in
  the app; it is reported as `partial_geometry_docs`.
- **150-line / 60,000-character cap:** a document over either abstains
  `MODEL_UNRESOLVED` before any request. The char cap is measured on the
  rendered `DOCUMENT LINES:` payload (each line `<id>: words joined by single
  spaces`), not the system prompt. A cap-exceeding document labelled
  `expected_outcome: "rows"` counts as an unexpected abstention; it is excluded
  from the latency expectation only. There is no chunking.
- **Windows-only guards:** the Job Object (kill-on-close, memory limit), the
  tree memory sampler and the non-loopback bind probe are Windows APIs; on
  non-Windows only `terminate()`/`atexit` apply.
- **VRAM is not measured** and the 16 GB iGPU floor is a support limit, not
  tested here. The dev machine's latency is not the floor's.
- **The window-modal import dialog** is blocked for the duration of a model
  read (up to the 300 s request timeout); stage messages and Cancel are the
  mitigation (the thread wiring lands in 3b).
- **Description length:** the app-derived description is capped at 80
  characters by the existing line builder; the fingerprint uses its first 40.
- **Real-model accuracy is unknown** until the real-corpus run; a 3–8B model
  may mis-select words, dates or signs, and a wrong but parseable selection on a
  no-oracle document is a silently wrong `Unverified` row, which
  `silent_wrong_rows == 0` measures. The 2026-12-27 challenge runs bore this out
  for both Qwen3.5-4B and Qwen3.5-9B (mis-selected rows, wrong signs,
  shortfalls; 9B also exceeds the memory ceiling); real-statement accuracy
  remains unmeasured until a labelled real-corpus run (see the Decision
  record). The model is kept off if the real run fails. (R1/R2/R15.)
- **Known edge:** a credit/payment row printed with a CR/DR marker on a
  credit-card layout selects `cr_dr` through the existing `infer_sign_rule`
  (any CR/DR marker wins over `credit_card_charges`); a negative printed amount
  on a card is skipped as `UNSUPPORTED_CREDIT_ROW`. The challenge corpus prints
  card rows as positive charges.
- **A row whose amount is zero** is skipped `ZERO_AMOUNT`; a validation line
  with an unparseable amount is ignored (no oracle claimed).
- **The model can shrink its own row count only by showing shortfall:** the
  census is independent of model output, and the model's opening/closing/total
  lines are still census candidates.
- **Trust boundary:** the runtime binary is user-supplied and outside the
  package audit; it can log the prompt or open its own sockets (R10).

## Decision record (Slice 3c)

**Recorded 2026-12-27.** Owner decisions of 2026-12-27 (card 3c comments #119
and #120): the second target was revised from Qwen2.5-7B-Instruct Q4_K_M to
Qwen3.5-9B Q4_K_M; after the first real-model runs exposed a defect in the
prompt's worked example, the owner authorised a minimal prompt fix
(`PROMPT_VERSION` `"1"` -> `"2"`) and official reruns. The experiment runs
**Qwen3.5-4B Q4_K_M first, then Qwen3.5-9B Q4_K_M** (both Apache-2.0, unsloth
GGUFs, **non-thinking mode** with `--chat-template-kwargs
{"enable_thinking":false}`), llama.cpp `llama-server` b13732 (CUDA 13.5),
configs `local_ai_4b.json` / `local_ai_9b.json`. All assets (weights, manifests,
configs, runtime) are outside the repository under
`C:\Users\Jeremy\AI\local_model\`; no weights are in the repository. Asset
check of 2026-12-27 (`_gate_tmp/slice3c/assets_check.log`):
`load_local_model_config` and `verify_manifest_and_weights` pass for both
configs; the on-disk SHA-256 and size match the manifests; `license_spdx`
Apache-2.0, `commercial_ok: true`, `context_tokens: 32768` (>= 24,096); every
config, weights and manifest path is outside the repo.

| Asset | `qwen3.5-4b-q4_k_m` | `qwen3.5-9b-q4_k_m` |
|---|---|---|
| Weights file (outside the repo) | `weights\Qwen3.5-4B-Q4_K_M.gguf` | `weights\Qwen3.5-9B-Q4_K_M.gguf` |
| Revision | `unsloth/Qwen3.5-4B-GGUF@e87f176479d0855a907a41277aca2f8ee7a09523` | `unsloth/Qwen3.5-9B-GGUF@3885219b6810b007914f3a7950a8d1b469d598a5` |
| Quantisation / size (bytes) | Q4_K_M / 2,740,937,888 | Q4_K_M / 5,680,522,464 |
| Manifest SHA-256 | `00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4` | `03b74727a860a56338e042c4420bb3f04b2fec5734175f4cb9fa853daf52b7e8` |

### Prompt defect and fix (v1 -> v2)

**v1 is historical evidence only: "v1 — prompt worked-example defect,
instrument invalid".** The v1 reports and logs are kept unchanged under
`_gate_tmp/slice3c/`: `challenge_4b_report.json`, `challenge_4b_report.md`,
`challenge_4b_run.log`, `challenge_9b_report.json`, `challenge_9b_report.md`,
`challenge_9b_run.log` (all `prompt_version: "1"`). In v1 the `SYSTEM_PROMPT`
worked example showed `roles: "D S S A B"` for the five-word line
`a: day COFFEE SHOP amount running` and `"I A"` for the two-word line
`b: total amount` — spaced role strings that contradicted the rule (exactly
one letter per word, no spaces) and the validator. Qwen3.5-4B imitated the
example: every entry was dropped as `MODEL_ROW_INVALID` ("role string length
does not match the line's word count") and all six documents ended
`MODEL_UNRESOLVED` for both `model` and `model_only` (0 rows; 9/13 checks
passed, `status: "fail"`, `pass: false`). That is an instrument defect, not a
model verdict. The v1 9B run never reached the prompt: it exceeded the memory
ceiling while loading (see "9B memory evidence" below), so its `MODEL_MEMORY`
/ `MODEL_UNAVAILABLE` outcome is unaffected by the prompt fix.

**v2 fix (owner-authorised, comment #120; no other prompt tuning).**
`model_extract.py`: the worked example now uses `"roles": "DSSAB"` (five
letters for the five-word line a) and `"roles": "IA"` (two letters for the
two-word line b), followed by: "Line a has five words, so its role string has
five letters (D + S + S + A + B = DSSAB); line b has two words, so its role
string has two letters (I + A = IA). A role string never contains spaces."
`PROMPT_VERSION = "2"`. `test/test_model_extract.py` gains
`test_system_prompt_worked_example_obeys_the_one_letter_per_word_rule` (it
pulls the worked-example reply from `SYSTEM_PROMPT`: against same-word-count
lines with money-shaped amount/balance words it parses to 2 entries, 0
skipped, roles `DSSAB`/`IA` of lengths 5/2; against the literal placeholder
words only the placeholder-not-money-shaped skips occur, never a role-length
skip), and the version expectations are updated to `"2"`. The validator, the
reply contract and the kill criterion are unchanged. Verification
(`_gate_tmp/slice3c/`): `test/test_model_extract.py` **83 passed**
(`test_model_extract_v2.log`); model focused 10 files **658 passed**
(`focused_model_v2.log`); gate 1 **2174 passed, 35 skipped, 4 subtests passed**
(`gate1_v2.log`); gate 2 **569 passed** (`gate2_v2.log`); all exit 0. The new
regression test is red on the v1 prompt (`test_worked_example_red_v1.log`).

### What ran

- **Census pre-screen:** `python statement_eval.py --synthetic-challenge
  --validate-corpus` -> **exit 0**, `Corpus valid:
  cognifinance_statements_challenge_v1 — 6 documents, digest
  789d633ac00866b1f8e3141d42bbdc271b30dce50a8e3072c7559bd9f954b9b4`, one
  `<id>: app=N expected=M ok` line per document and `census 6/6 ok`; on the v2
  tree `_gate_tmp/slice3c/validate_challenge_v2.log` (v1 tree:
  `validate_challenge.log`).
- **Official real-model challenge runs (v2, prompt `"2"`):**
  `--synthetic-challenge --producer auto,model,model_only --local-ai-config
  <cfg>`, 4B first, then 9B, one after the other. Both completed (harness exit
  0). Reports/logs: `_gate_tmp/slice3c/challenge_4b_v2_report.json`,
  `challenge_4b_v2_report.md`, `challenge_4b_v2_run.log`,
  `challenge_9b_v2_report.json`, `challenge_9b_v2_report.md`,
  `challenge_9b_v2_run.log`. Only the first complete run of each model is
  recorded; nothing was retried or cherry-picked. **The recorded results below
  are these v2 runs.**
- **Real corpus:** the labelled real corpus is **not on the machine**, so no
  real-corpus run was made and no `decisive: true` block exists. The
  real-corpus decision is deferred (see Verdict).

### Challenge-corpus results (v2, feasibility only: `decisive: false`)

| Item | Qwen3.5-4B Q4_K_M | Qwen3.5-9B Q4_K_M |
|---|---|---|
| `model.id` | `qwen3.5-4b-q4_k_m` | `qwen3.5-9b-q4_k_m` |
| `model.manifest_sha256` | `00fe7986ff5f6b463e62455821146049db6f9313603938a70800d1fb69ef11a4` | `03b74727a860a56338e042c4420bb3f04b2fec5734175f4cb9fa853daf52b7e8` |
| `model.prompt_version` | `"2"` | `"2"` |
| `corpus_id` | `cognifinance_statements_challenge_v1` | `cognifinance_statements_challenge_v1` |
| `evaluated` / `decisive` / `reason` | `true` / `false` / `null` | `true` / `false` / `null` |
| `census` (checked / ok / mismatched) | 6 / 6 / 0 | 6 / 6 / 0 |
| `status` / `pass` | **`fail` / `false`** | **`fail` / `false`** |
| `latency.median_chat_s` / `max_chat_s` / `budget_s` | 1.5529 s / 2.194 s / 120 s | `null` / `null` / 120 s |
| `latency.cold_start_s` | 8.5264 s | 9.542 s |
| `memory.peak_total_mb` | 7168.7 | **9135.3** (ceiling 8192) |
| `memory.peak_commit_mb` + `peak_working_set_mb` | 5827.0 + 1341.8 | 7945.7 + 1189.6 |
| `memory.memory_kills` | 0 | **2** |
| `memory.interval_s` / `gpu_vram` | 0.2 / "not measured" | 0.2 / "not measured" |
| `value` | expected_rows_docs 5; expected_rows_docs_resolved 3; auto_abstained_expected_rows_docs 5; model_resolved_docs 3; partial_geometry_docs 0 | expected_rows_docs 5; expected_rows_docs_resolved 0; auto_abstained_expected_rows_docs 5; model_resolved_docs 0; partial_geometry_docs 0 |
| `reported` | silent_wrong_docs 1; recall 0.529; precision 1.0; balance_mismatches 0 | silent_wrong_docs 0; recall `null`; precision `null`; balance_mismatches 0 |
| `bar` | `pass: null`; reason `"the challenge corpus is the model decision set"`; `producers: {}`; thresholds unchanged (16-document thresholds as reported) | same |

The 13 checks, in the report's order (`pass`/fail as recorded in each report):

| # | Check | Threshold | 4B value | 4B | 9B value | 9B |
|---|---|---|---|---|---|---|
| 1 | `silent_wrong_rows` | `== 0` | 4 | **FAIL** | 0 | pass |
| 2 | `row_accuracy` | `>= 0.95` | 0.294 | **FAIL** | `null` | **FAIL** |
| 3 | `abstention_unexpected` | `== 0` | 2 | **FAIL** | 5 | **FAIL** |
| 4 | `abstention_ok` | `== 1` | 1 | pass | 1 | pass |
| 5 | `failed_expected_abstain` | `== 0` | 0 | pass | 1 | **FAIL** |
| 6 | `shortfall` | total `<= 0`; balance-chain 0 | total 17, balance_chain 5 | **FAIL** | total 26, balance_chain 6 | **FAIL** |
| 7 | `cannot_post` | `== 0` | 0 | pass | 0 | pass |
| 8 | `balance_mismatches` | `== 0` on balance-chain docs | 0 | pass | 0 | pass |
| 9 | `forbidden_codes` | none of `ORACLE_MISMATCH`, `CURRENCY_MISMATCH`, `PARSE_ERROR` | `["ORACLE_MISMATCH"]` | **FAIL** | `[]` | pass |
| 10 | `max_chat_s` | `<= 120` s (challenge) | 2.194 | pass | `null` | pass (vacuous: no request completed) |
| 11 | `cold_start_s` | `<= 90` s | 8.5264 | pass | 9.542 | pass (hash + killed load; never ready) |
| 12 | `memory` | no `MODEL_MEMORY` kill and `peak_total_mb <= 8192` | peak_total_mb 7168.7, memory_kills 0 | pass | peak_total_mb 9135.3, memory_kills 2 | **FAIL** |
| 13 | `value` | 5/5 expected-rows docs resolved | expected_rows_docs_resolved 3, model_resolved_docs 3 | **FAIL** | expected_rows_docs_resolved 0, model_resolved_docs 0 | **FAIL** |

Totals: **4B 7/13 passed, 6 failed; 9B 7/13 passed, 6 failed.** For both models
`reported.balance_mismatches` is 0 and `value.partial_geometry_docs` is 0.

**Per-document outcomes (v2).** `auto` is unchanged for both models: all six
documents abstain `LAYOUT_UNRESOLVED` (0 rows extracted; `abstention_ok` 1,
`abstention_unexpected` 5). `model` and `model_only` produced identical
outcomes to each other within each model run.

**Qwen3.5-4B (`model` and `model_only`, identical):** 3 of 6 documents resolved
rows; 17 label rows, 9 extracted and paired, 5 correct; recall 0.529, precision
1.0, row accuracy 0.294; 4 silent-wrong rows on 1 document; 0 flagged-wrong
rows; states `Ready` 0 / `Unverified` 9 / `Cannot post` 0; failure codes
`AMOUNT_SIGN` 4, `DIRECTION_MISMATCH` 4, `MISSED_ROW` 8, `MODEL_UNRESOLVED` 3,
`ORACLE_MISMATCH` 2; missed-row cause `UNMATCHED_LINES` 8.

| Document | Expected | Outcome | Failure | Extracted / labels | Correct | States | Codes / causes | `lines_skipped` |
|---|---|---|---|---|---|---|---|---|
| `challenge_headerless_bank` | rows | rows | — | 5/6 | 1 | Unverified=5 | `AMOUNT_SIGN`x4, `DIRECTION_MISMATCH`x4, `MISSED_ROW`x1, `ORACLE_MISMATCH`x1; `UNMATCHED_LINES`x1 | 3 |
| `challenge_headerless_card` | rows | abstained | `MODEL_UNRESOLVED` | 0/5 | 0 | none | `MODEL_UNRESOLVED`x1 | 0 |
| `challenge_odd_headers` | rows | rows | — | 1/6 | 1 | Unverified=1 | `MISSED_ROW`x5, `ORACLE_MISMATCH`x1; `UNMATCHED_LINES`x5 | 7 |
| `challenge_wrapped_card` | rows | abstained | `MODEL_UNRESOLVED` | 0/4 | 0 | none | `MODEL_UNRESOLVED`x1 | 0 |
| `challenge_cr_dr_bank` | rows | rows | — | 3/5 | 3 | Unverified=3 | `MISSED_ROW`x2; `UNMATCHED_LINES`x2 | 2 |
| `challenge_expected_abstain` | abstain | abstained | `MODEL_UNRESOLVED` | 0/0 | 0 | none | `MODEL_UNRESOLVED`x1 | 0 |

- `challenge_headerless_bank`: the 5 extracted rows are all `Unverified`; 4 of
  them are wrong with both `AMOUNT_SIGN` and `DIRECTION_MISMATCH` (these are the
  4 silent-wrong rows — default-postable `Unverified` rows, not flagged); 1 row
  is missed (`UNMATCHED_LINES`); `oracle_expected` `balance_chain` but
  `oracle_reported` `none` (`ORACLE_MISMATCH` 1); `balance_mismatches` 0.
- `challenge_odd_headers`: 1 row extracted, correct, `Unverified`; 5 rows
  missed (`UNMATCHED_LINES`); `lines_skipped` 7; `oracle_expected`
  `balance_chain` but `oracle_reported` `none` (`ORACLE_MISMATCH` 1);
  `balance_mismatches` 0.
- `challenge_cr_dr_bank`: 3 rows extracted, all 3 correct, `Unverified`; 2 rows
  missed (`UNMATCHED_LINES`); `lines_skipped` 2; oracle expected/reported
  `none`; `balance_mismatches` 0.
- `challenge_headerless_card` and `challenge_wrapped_card` (both expected rows)
  abstained `MODEL_UNRESOLVED` with 0 rows; together they account for the 2
  `abstention_unexpected` and 9 of the 17 total shortfall rows.
  `challenge_expected_abstain` abstained `MODEL_UNRESOLVED` with 0 rows, which
  counts as `abstention_ok` 1 and `failed_expected_abstain` 0.
- `challenge_4b_v2_run.log` tracebacks: the two cards end at
  `model_extract.py:718` ("no transaction rows were resolved");
  `challenge_expected_abstain` ends at `model_extract.py:657/659` (`infer_sign_rule`
  -> `LAYOUT_UNRESOLVED`, mapped to `MODEL_UNRESOLVED`). No `MODEL_OUTPUT`,
  `MODEL_TIMEOUT`, `MODEL_MEMORY` or transport failure occurred in the 4B v2
  run. The report logs no prompts or replies (D15), so the reply text is not
  recorded; the codes, counts and exception sites are the evidence.

**Qwen3.5-9B (`model` and `model_only`, identical):** 0 rows; all six documents
abstained; failure codes `MODEL_MEMORY` 2, `MODEL_UNAVAILABLE` 4; states
`Ready` 0 / `Unverified` 0 / `Cannot post` 0; `abstention_ok` 1,
`abstention_unexpected` 5, `failed_expected_abstain` 1 (the expected-abstain
document ended `MODEL_UNAVAILABLE`, a `MODEL_*` code other than
`MODEL_UNRESOLVED`).

| Document | Expected | Outcome | Failure | Extracted / labels | Correct | States |
|---|---|---|---|---|---|---|
| `challenge_headerless_bank` | rows | abstained | `MODEL_MEMORY` | 0/6 | 0 | none |
| `challenge_headerless_card` | rows | abstained | `MODEL_MEMORY` | 0/5 | 0 | none |
| `challenge_odd_headers` | rows | abstained | `MODEL_UNAVAILABLE` | 0/6 | 0 | none |
| `challenge_wrapped_card` | rows | abstained | `MODEL_UNAVAILABLE` | 0/4 | 0 | none |
| `challenge_cr_dr_bank` | rows | abstained | `MODEL_UNAVAILABLE` | 0/5 | 0 | none |
| `challenge_expected_abstain` | abstain | abstained | `MODEL_UNAVAILABLE` | 0/0 | 0 | none |

- `challenge_9b_v2_run.log`: the first two documents per producer fail
  `MODEL_MEMORY` in the start/load phase (`model_runtime.py:1066`,
  `row_source.py:308`): `peak_total_mb` 9135.3 > 8192 with 2 memory kills.
  Under the two-consecutive-start-failure rule the model is then disabled for
  the rest of the run, so the remaining four documents fail `MODEL_UNAVAILABLE`
  at `row_source.py:279` without a spawn attempt. The 9B never became ready and
  never chatted: `cold_start_s` 9.542 s is the hash plus the killed load,
  median/max chat are `null`; `max_chat_s` passes only because `null <= 120`,
  and the memory check records the failure.

### 9B memory evidence (recorded runs and diagnostic variants)

- **Recorded v2 run** (`--load-mode none -c 32768`, prompt `"2"`, ceiling
  8192 MB): `peak_total_mb` **9135.3** = `peak_commit_mb` 7945.7 +
  `peak_working_set_mb` 1189.6; `memory_kills` 2; memory check **fail**; never
  ready; never chatted.
- **Recorded v1 run** (same config, prompt `"1"`): `peak_total_mb` **9136.6**
  = 7945.7 + 1190.9; `memory_kills` 2; same `MODEL_MEMORY` 2 /
  `MODEL_UNAVAILABLE` 4 pattern.
- **Compliant diagnostic variants** (the lead's in-process diagnostics;
  `_gate_tmp/slice3c/diag/variants/report_*.json`, `run_*.log`; same weights and
  SHA-256 `03b74727...`; each variant's manifest records its own context
  >= 24,096; prompt `"1"`; **not recorded results** — every variant was
  `status: "fail"`, memory check `fail` with `memory_kills` 2 and
  `MODEL_MEMORY` 2 / `MODEL_UNAVAILABLE` 4):

| Variant (load mode / context, KV) | `peak_total_mb` | commit + working set (MB) | `memory_kills` | `cold_start_s` |
|---|---|---|---|---|
| mmap / `-c 32768` | **8319.1** (closest; 127.1 MB over 8192) | 5499.2 + 2820.8 | 2 | 9.2949 |
| mmap / `-c 32768` + KV q8 (`-ctk q8_0 -ctv q8_0`) | 8529.7 | 5499.4 + 3030.3 | 2 | 7.3798 |
| mmap / `-c 24576` | 8662.6 | 5499.8 + 3163.2 | 2 | 9.128 |
| `--load-mode none` / `-c 24576` | 8840.8 | 7666.4 + 1174.5 | 2 | 7.4371 |
| recorded: `--load-mode none` / `-c 32768` | 9136.6 (v1) / 9135.3 (v2) | 7945.7 + 1190.9 / 7945.7 + 1189.6 | 2 | 8.9223 (v1) / 9.542 (v2) |

  No tested compliant variant fits the 8192 MB ceiling; the best
  (mmap / `-c 32768`) is still 127.1 MB over. **Qwen3.5-9B Q4_K_M does not fit
  the 8192 MB `peak_total_mb` ceiling on this stack**, so the 9B fails the
  memory check under the design. No ceiling change is authorised.
- **Diagnostic-only ceiling 12288 MB** (NOT a recorded result; outside the
  repo: `C:\Users\Jeremy\AI\local_model\local_ai_9b_diag.json`; evidence
  `_gate_tmp/slice3c/diag/v2_9b_diag.log`, produced by `diag_prompt_v2.py 9b`):
  with the ceiling raised for diagnosis only, the 9B loads and chats, but shows
  the same word-count alignment failure as the 4B: valid entries on
  `challenge_cr_dr_bank` (3 rows), `challenge_headerless_bank` (5 rows; it hints
  `date_order` `mdy` on the `dmy` bank) and `challenge_odd_headers` (5 rows),
  0 rows on both card documents (entries skipped `MODEL_ROW_INVALID`:
  role-length mismatch; continuation before any row), `challenge_expected_abstain`
  abstains `MODEL_UNRESOLVED`, and shortfalls remain. This is diagnostic
  evidence only that the 9B would still fail accuracy/alignment even if the
  ceiling allowed it.

### Verdict

- **Challenge-corpus feasibility: FAIL for both models.** Qwen3.5-4B
  (`prompt_version: "2"`) `status: "fail"`, `pass: false`: 7/13 checks passed;
  failed `silent_wrong_rows` (4), `row_accuracy` (0.294),
  `abstention_unexpected` (2), `shortfall` (total 17, balance_chain 5),
  `forbidden_codes` (`ORACLE_MISMATCH`), `value` (3/5 resolved). Qwen3.5-9B
  (`prompt_version: "2"`) `status: "fail"`, `pass: false`: 7/13 checks passed;
  failed `row_accuracy` (`null`), `abstention_unexpected` (5),
  `failed_expected_abstain` (1), `shortfall` (total 26, balance_chain 6),
  `memory` (`peak_total_mb` 9135.3 > 8192, 2 kills), `value` (0/5 resolved).
  Both have `decisive: false`, `census: 6/6 ok`, `reason: null`. The v1 4B run
  is not a model verdict (prompt-defect instrument); the v2 run is.
- **Real-corpus (decisive) decision: DEFERRED — real corpus pending (Slice 2
  hand-off D15).** This is **not a pass**: no labelled real corpus exists on
  the machine, no real-corpus run was made, and the decisive criterion cannot
  be evaluated until the corpus is labelled and run. **The model stays off by
  default**; no app enablement change was made in Slice 3.

### What would still be needed

- A labelled real corpus per `docs/statement_corpus.md` ("Real-corpus hand-off
  (D15)"): at least **20 real statements** stored outside the repository
  (labels and reports are sensitive; non-identifying file names), covering
  CIBC credit card, Tangerine bank and Tangerine credit card plus any other
  bank/layout claimed, including a wrapped description, a credit-card
  statement with a printed total and a multi-page statement — and in
  particular **at least one statement from a bank/layout with no shipped
  template (`expected_outcome: "rows"`)** and **at least one scanned
  statement** (`expected_outcome: "abstain"`, `truth_rows: 0`,
  `expected_candidates: 0`). The no-template document is required for the
  `value` check (the `auto` producer must abstain on at least one readable
  expected-rows document); the scanned document exercises the
  expected-abstain path.
- The CUJ 3 run, all outside the repository: `--corpus <dir> --validate-corpus`
  (must exit 0; exit 2 on a census disagreement -> reconcile before the
  decisive run); `--corpus <dir> --producer auto` (pre-screen recording the
  geometry-abstained set and `partial_geometry_docs`); then `--corpus <dir>
  --producer deterministic,template,positional,auto,model,model_only
  --local-ai-config <cfg> --md <outside>\real_report.md --json
  <outside>\real_report.json` (`model` block `decisive: true`; the `bar` block
  is reported as-is with the unchanged 16-document thresholds and is not
  gated for the model decision; `state_counts` is a synthetic-corpus
  expectation).

### Recommended next step

1. **Do not enable the model.** Keep the default off; there is no enablement
   change. Challenge feasibility failed for both models, and the decisive
   criterion is not evaluable without a labelled real corpus.
2. **If the experiment is pursued, redesign the prompt/contract for word-count
   alignment** (owner decision, separate change). The v2 fix corrected the
   worked example, but neither model reliably produces one role letter per
   word: Qwen3.5-4B resolved rows on only 3 of 6 documents, extracted 9 of 17
   label rows and was correct on 5, with 4 silent-wrong rows on the
   balance-chain bank and 2 `ORACLE_MISMATCH` rows; the 9B diagnostic under a
   12288 MB ceiling showed the same alignment failure (0 rows on both cards,
   shortfalls, a wrong `date_order` hint).
3. **Review the memory ceiling / quantisation for 7–9B** (owner decision):
   Qwen3.5-9B Q4_K_M does not fit the 8192 MB `peak_total_mb` ceiling on this
   stack; the best compliant diagnostic variant (mmap, `-c 32768`) still peaked
   at 8319.1 MB (127.1 MB over), and every tested variant exceeded the ceiling.
   No ceiling or config change was made or authorised.
4. **Then run the labelled real corpus per CUJ 3** (`--validate-corpus`, the
   `auto` pre-screen, then the full `deterministic,template,positional,auto,
   model,model_only` run) only after that remediation and with the corpus
   above. **Only if all 13 checks pass on real statements** may the model be
   enabled, in a later change; a failed check on the real corpus means keep it
   off or remove it. The strict bar is unchanged and is not softened after
   seeing a run.
