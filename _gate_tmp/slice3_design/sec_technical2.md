## Technical Plan (Architecture)

### Architecture and flow

```text
PDF file
  -> prepare_worksheet (unchanged)
       -> row_source.parse(path, ledger, bank, statement_type)
            AutoRowSource
              1 deterministic parser (complete-result rule: >=1 row, no skipped
                lines, rows_on_document None or == len(rows))  -> producer "deterministic"
              2 matching template                               -> producer "template:<id>"
              3 positional engine                               -> producer "positional"
              4 model step (only if model_source is not None and steps 1-3 gave no
                rows; NO_TEXT_LAYER is raised before this step; a partial read is
                not retried; after two start failures the model is disabled and a
                later model-needing file raises MODEL_UNAVAILABLE)
                    ModelRowSource.parse -> extract_with_model
                       read_document_lines (plain lines: page, text, words; words
                         passed through unchanged)
                       caps: <= 150 lines and <= 60,000 prompt chars; over-cap -> MODEL_UNRESOLVED
                       base-26 line ids over the document; one prompt over line["words"]
                       ModelRuntime.chat -> http.client to 127.0.0.1 only;
                         lazy child; bind-scope probe; Windows Job Object (kill-on-close,
                         job memory limit); 0.2 s sampler of peak_total_mb
                       reply (letters only) -> parse_reply: whole-reply retry once for
                         a digit / unparseable JSON; per-entry MODEL_ROW_INVALID drops
                       resolve_selection: app-derived description span; A run = exactly
                         one money token; CR/DR adjacent words; date order evidence;
                         parse dates/amounts/balances; infer account/sign/currency;
                         balance chain / total; census_candidates; timing/memory
                       raw_rows_to_import_lines -> (rows, diagnostics)  producer "model"
              5 abstain: LAYOUT_UNRESOLVED (no model source) | MODEL_UNRESOLVED (model gave none)
       -> row validation, attach_statement_ids (unchanged formula), matcher, coverage, states
  -> dialog review -> post_worksheet_rows (unchanged) -> run log (v1, unchanged)
```

The harness also registers `model_only`, which calls `ModelRowSource.parse`
directly on every document (no chain) for the head-to-head measurement; it is
not an app path. `ModelRowSource` is the only model entry point; the app
(`PdfWorksheetThread`) and the harness build it through
`row_source.build_model_row_source(...)` or `ModelRowSource(config=...)`. The
sign/balance loop of the positional engine is duplicated in `model_extract`
(not refactored); `parser_integration.py`, `import_rules.py` and
`attach_statement_ids` are not edited.

### Components

#### 1. `model_runtime.py` (new, Qt-free, stdlib only) — config, manifest, weights, child runtime, codes

- **Config** `local_ai.json` (path `config.LOCAL_AI_CONFIG_PATH =
  config.STATE_DIR / "local_ai.json"`; `config.STATE_DIR = BASE_DIR /
  "SystemState"`; `BASE_DIR` is `COGNIFINANCE_BASE_DIR` or `~/CogniSuite` by
  default). `config.py` gains: `PROJECT_ROOT = APP_ROOT` (one root value — the
  existing frozen-aware `APP_ROOT`, no second `__file__` root) and
  `inside_project(path, root=None)` (default `config.PROJECT_ROOT`; resolves
  symlinks exactly as `statement_eval._inside_project` does today, so the
  harness keeps its module-level `PROJECT_ROOT` and calls
  `config.inside_project(path, root=statement_eval.PROJECT_ROOT)`):

  ```json
  {
    "enabled": true,
    "runtime": {
      "command": ["C:\\...\\llama-server.exe", "-m", "{weights}",
                  "--host", "{host}", "--port", "{port}", "-c", "32768",
                  "--no-mmap"],
      "max_lines": 150,
      "max_prompt_chars": 60000,
      "max_output_tokens": 4096,
      "startup_timeout_s": 90,
      "request_timeout_s": 300,
      "memory_ceiling_mb": 8192,
      "json_mode": true
    },
    "weights": {"path": "C:\\...\\qwen2.5-7b-instruct-q4_k_m.gguf",
                "manifest": "C:\\...\\model_manifest.json"}
  }
  ```

  `load_local_model_config(path=None)` reads `config.LOCAL_AI_CONFIG_PATH`
  through the module attribute at call time when `path is None` (so tests and
  the harness can monkeypatch it). A missing file, unparseable JSON, `enabled`
  not `true`, a malformed schema, a command missing any of `{host}`, `{port}`,
  `{weights}`, or a **config** path inside `config.PROJECT_ROOT` → `None`
  (disabled; reason logged; the app behaves as today). An in-repo **weights or
  manifest** path is not a load failure: it is rejected by
  `verify_manifest_and_weights` (`MODEL_UNAVAILABLE` at the first
  model-reaching file, CUJ 6). Validation covers every key (`enabled` boolean;
  `command` non-empty list of strings with the three placeholders; positive
  integers for the limits/timeouts; non-empty weights paths; `json_mode`
  boolean). `{host}` = `127.0.0.1`, `{port}` = the free loopback port the app
  allocates, `{weights}` = the weights path; no shell, no endpoint URL. Code
  constants (not config keys): `temperature = 0`, `rss_interval_s = 0.2`,
  `cancel_poll_s = 0.2`.
- **Manifest** (`weights.manifest`):

  ```json
  {"id": "qwen2.5-7b-instruct-q4_k_m", "family": "qwen",
   "revision": "Qwen/Qwen2.5-7B-Instruct@<commit>", "quantisation": "Q4_K_M",
   "sha256": "<64 hex>", "size_bytes": 4683072672,
   "license_spdx": "Apache-2.0", "commercial_ok": true,
   "context_tokens": 32768}
  ```

  `context_tokens` must be at least `max_output_tokens + ceil(max_prompt_chars
  / 3)` (≈ 24,096 with the defaults), so a document that passes the line/char
  caps fits the context. `verify_manifest_and_weights(config)` (first use per
  process, cached by path+size+mtime; a streamed SHA-256 of a ~4.5 GB file is a
  multi-second one-off): manifest readable and valid, `commercial_ok is True`,
  `sha256` 64 hex and equal to the file's streamed hash, `size_bytes` matching
  when given, weights and manifest outside `config.PROJECT_ROOT`,
  `context_tokens` ≥ the bound. Any failure → `ModelFailure("MODEL_UNAVAILABLE",
  …)` with a statement-free detail for the log (ids/codes/status only; no HTTP
  bodies, prompt or reply text).
- **Codes and messages (defined here, the single source; `model_extract`
  imports and re-exports them):** `MODEL_UNAVAILABLE` = "The local model is not
  available. The PDF was not imported."; `MODEL_TIMEOUT` = "The local model did
  not finish in time. The PDF was not imported."; `MODEL_MEMORY` = "The local
  model used too much memory and was stopped. The PDF was not imported.";
  `MODEL_OUTPUT` = "The local model's answer could not be used. The PDF was not
  imported."; `MODEL_UNRESOLVED` = "The local model could not read this
  statement. The PDF was not imported."; `MODEL_CANCELLED` = "The local model
  was stopped. The PDF was not imported." `ModelFailure(code, detail)` carries
  the code and a statement-free detail.
- **`ModelRuntime`** (class) — owns the child and implements the state machine
  `stopped → starting → ready → failed` (D9):
  - `start()`: spawn `subprocess.Popen(argv, stdin=DEVNULL,
    stdout=DEVNULL, stderr=DEVNULL, creationflags=CREATE_NEW_PROCESS_GROUP |
    config._NO_WINDOW)`; on Windows create a Job Object with
    `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE` and `JOB_OBJECT_LIMIT_JOB_MEMORY`
    (`ProcessMemoryLimit = memory_ceiling_mb`) and assign the child; start the
    0.2 s sampler; emit the `Loading local model…` activity message (via the
    notify callback) only when a start actually runs; poll `GET /v1/models`
    over `http.client.HTTPConnection("127.0.0.1", port)` until 200 or
    `startup_timeout_s`; run the **bind-scope probe** (attempt a TCP connect to
    the machine's non-loopback IPv4 address on the allocated port; an
    **accepted** connection → the runtime is bound beyond loopback → kill +
    `MODEL_UNAVAILABLE`; a **refused** probe is the pass case); on any failure
    kill the tree and raise `MODEL_UNAVAILABLE` (or `MODEL_MEMORY` if the
    ceiling was breached during load). Non-Windows: no Job Object and no
    sampler; only `terminate()`/`atexit` apply (documented limitation; a test
    seam monkeypatches the platform flag and asserts no Job Object/sampler and
    `terminate()`/`atexit` only).
  - `chat(system, user, max_tokens)`: `POST /v1/chat/completions` over
    `http.client` to `127.0.0.1` (no proxy, no redirect); request body `model`,
    `messages`, `temperature: 0`, `max_tokens`, `stream: false`, and
    `response_format: {"type": "json_object"}` when `json_mode`; a 400 response
    to the `response_format` request is retried once without it and
    `constrained: false` is recorded; a waiting loop (0.2 s) checks cancel, the
    memory ceiling and the single 300 s deadline; kills the tree and raises
    `MODEL_CANCELLED` / `MODEL_MEMORY` / `MODEL_TIMEOUT`; HTTP 400/413 →
    `MODEL_UNRESOLVED`; other non-200 / transport failure → `MODEL_UNAVAILABLE`;
    returns `choices[0].message.content`. A daemon helper thread performs the
    HTTP call while the loop polices cancel/memory/deadline.
  - Memory: **private commit plus working set** summed over the child process
    tree (`CreateToolhelp32Snapshot` + `GetProcessMemoryInfo` on Windows),
    sampled every 0.2 s from spawn to close; `peak_total_mb` is the maximum
    sampled value (including any breach sample) and the single checked/reported
    quantity, with `peak_commit_mb` and `peak_working_set_mb` reported as
    components; the Job Object memory limit is the hard primary ceiling (with
    `--no-mmap` the weights are private commit), and the sampler kills at
    `memory_ceiling_mb` as the secondary guard for file-mapped weights; an
    unmeasurable tree → `MODEL_UNAVAILABLE` (fail-safe). VRAM/GPU is out of
    scope and recorded as not measured.
  - `close()`/`kill()`: kill the process tree, close the Job Object, stop the
    sampler; `__del__` best-effort; `atexit` kills any live child. A fresh
    `start()` after a failed/killed state is allowed (new port, new child).
  - Injected seams for tests: `process_factory`, `rss_reader`, `bind_probe`,
    `platform` (and a fake runtime object with the same small interface for
    unit tests).

#### 2. `model_extract.py` (new, Qt-free, stdlib only) — selection contract, prompt, resolution, census

- **Constants and messages**: `PROMPT_VERSION = "1"`; the six `MODEL_*` codes
  and messages above are imported from `model_runtime.py` and re-exported; the
  skipped-line codes `MODEL_ROW_INVALID` and `ZERO_AMOUNT` are defined here
  alongside the reused `DATE_UNPARSEABLE`, `AMOUNT_UNPARSEABLE`,
  `UNSUPPORTED_CREDIT_ROW`, `UNMATCHED_LINE`; no statement text in details.
  `extract_with_model` raises `ModelFailure` (from `model_runtime`); the
  `ModelRowSource` mapping to `UnsupportedStatementError` is in Component 3
  (one home).
- **Line model and the one request.** `read_document_lines(pdf_path)` (public
  wrapper in `positional_extract`, over `_read_pages` / `cluster_lines`)
  returns the document's clustered lines in reading order:
  `[{"page": 0, "text": "...", "words": [{"text": "...", …}]}]` — plain lines,
  with `words` **passed through unchanged** from `cluster_lines` (not
  re-tokenised; `len(line["words"])` is the single role-length/token list for
  the prompt, the validator and the parser). If `len(lines) > max_lines` or the
  rendered `DOCUMENT LINES:` payload exceeds `max_prompt_chars` (measured on
  the payload, not the system prompt), `extract_with_model` raises
  `MODEL_UNRESOLVED` before any request. Line ids are base-26 letters (`a`..`z`,
  `aa`..) over the document's lines in order; a 150-line document reaches `et`.
  One prompt is sent for the whole document: `DOCUMENT LINES:` followed by
  `<id>: <line["words"] joined by single spaces>`.
- **Prompt.** System prompt (fixed text, versioned by `PROMPT_VERSION`): the
  message lists the document's lines as `<id>: word word ...`; select which
  lines are transaction rows, which are description continuations, and which
  are opening/closing/total lines; for every selected line give a role string
  with one letter per word — `D` date, `A` amount, `B` balance, `I` ignore, `S`
  description word (on a row line the words between the date and the amount are
  the description; `S`/`I` there are both accepted); on a row line the `D`
  words are the date, the single `A` money-shaped word is the amount, the
  single `B` money-shaped word is the balance; a `cont` line's words all
  continue the previous row's description; an `opening`/`closing`/`total` line
  has exactly one `A` on the amount and `I` elsewhere; reply with JSON only
  (`{"date_order": "dmy"|"mdy"|"ymd", "rows": [{"line": "<id>", "kind":
  "row"|"cont"|"opening"|"closing"|"total", "roles": "<letters>"}]}`); **no
  digit may appear anywhere in the reply**; a short worked example with letters
  only. `extract_with_model` emits `Reading <file> with the local model…` via
  the notify callback before the request.
- **Reply parsing.** `parse_reply(reply_text, document_lines)`:
  - a reply containing any `[0-9]`, or JSON that cannot be parsed or has the
    wrong top-level shape (`rows` not a list), is a whole-reply failure
    (`MODEL_OUTPUT`) → retried once with a no-statement-text correction hint; a
    second failure raises `MODEL_OUTPUT` for the file;
  - per entry, a structural problem is dropped as a skipped line
    `MODEL_ROW_INVALID` (reason names the rule) and the rest of the reply is
    kept: unknown or duplicate line id, `kind` outside the five, `roles` outside
    `{D,S,A,B,I}`, `len(roles) != len(words)`, a `row` with no `D` / no
    contiguous `D` run / no `A` / more than one money-shaped `A` word / more
    than one money-shaped `B` word, a `cont` with `D`/`A`/`B` or no `S` or
    before any row, an `opening`/`closing`/`total` without exactly one
    money-shaped `A` and otherwise `I` words, or a second `opening`/`closing`/
    `total` (document-level: the first valid one wins, later ones are dropped).
- **Resolution.** `resolve_selection(document_lines, reply, ...)`:
  - for each valid entry: the date text is the `D` words joined; the amount is
    the single money-shaped `A` word plus any CR/DR-shaped word immediately
    before or after it on the row line (regardless of the word's role letter; a
    marker inside the `A` run is used as-is); the balance is the money-shaped
    `B` word if present; the **description is the contiguous source words
    strictly between the last `D` word and the first `A`/`B` word, excluding
    CR/DR marker words** (the model's role letters inside the span are
    ignored); continuation lines add all their source words to the previous
    row's description in source order; an empty description span is skipped as
    `UNMATCHED_LINE` ("no description words between the date and the amount");
  - date order: evidence and hint rules of D3 (conflicting evidence across the
    selected dates → `MODEL_OUTPUT`); date parse failure → skipped
    `DATE_UNPARSEABLE`; amount parse failure → skipped `AMOUNT_UNPARSEABLE`;
    parsed amount 0.00 → skipped `ZERO_AMOUNT`; balance parse failure →
    `balance=None` (`balance_check="unverified"`); opening/closing/total amount
    parse failure → ignored (no oracle claimed);
  - account type: `infer_account_type(statement_type, title_text, detected)`,
    `title_text` = first three non-empty lines' text, `detected = {"balance"}`
    if any row has a `B` role else the empty set; sign rule: `infer_sign_rule(
    account_type, detected, amount_texts)`; currency: `infer_currency(
    title_text)`. Any `UnsupportedStatementError` (`LAYOUT_UNRESOLVED`) from
    these helpers is caught and re-raised as `ModelFailure("MODEL_UNRESOLVED",
    …)` (reason logged);
  - sign rules: `credit_card_charges` drops a row with `parsed < 0` or a CR
    marker as `UNSUPPORTED_CREDIT_ROW` and uses `abs(amount)`; `cr_dr` keeps
    the printed marker sign; `balance_chain` resolves signs from the delta with
    `BALANCE_TOLERANCE` and sets `balance_check` ok/mismatch/unverified with
    the mismatch detail — the same loop as `positional_extract.extract_
    statement` (871–894), implemented here for the experiment, with a test
    feeding the same raw rows through both and asserting equal
    `balance_check`/state outcomes;
  - oracle: `balance_chain` when the sign rule is `balance_chain` and the
    opening balance parsed; else `statement_total` when the total line parsed;
    else `none`; `closing_balance` from the closing line;
  - census: `census_candidates(document_lines)` — the D6 model-independent
    predicate (date-shaped token and money-shaped token, excluding only footer
    lines and summary phrases; no title-area clause; the model's validation lines
    are not excluded); `rows_on_document` is that count; `skipped_lines`;
    `balance_mismatches`; `opening_balance`, `closing_balance`,
    `declared_total`;
  - no anchors and no fingerprint fields; the existing `attach_statement_ids`
    formula runs on the app-derived values unchanged;
  - diagnostics: the existing keys plus `model_id`, `prompt_version`,
    `model_timing` (`hash_s`, `startup_s`, `chat_s`, `constrained`),
    `model_memory` (`peak_total_mb`, `peak_commit_mb`, `peak_working_set_mb`,
    `samples`); `producer: "model"`. `ModelRowSource` exposes these as
    `last_diagnostics` (Component 3).
- **`extract_with_model(pdf_path, ledger, runtime, bank=None,
  statement_type="auto", cancel=None, notify=None)`** returns `(rows,
  diagnostics)` (rows = import lines from `raw_rows_to_import_lines`); raises
  `ModelFailure` for the `MODEL_*` codes and for `NO_TEXT_LAYER` (the
  `ModelFailure` code is propagated through `ModelRowSource`).
- **Codes summary:** six file-level `MODEL_*` codes with one message each
  (Component 1); six skipped-line codes (`DATE_UNPARSEABLE`,
  `AMOUNT_UNPARSEABLE`, `UNSUPPORTED_CREDIT_ROW`, `UNMATCHED_LINE`,
  `MODEL_ROW_INVALID`, `ZERO_AMOUNT`). The model's `MODEL_*` codes are not
  `LAYOUT_UNRESOLVED`; `NO_TEXT_LAYER` is unchanged.

#### 3. `row_source.py`, chain and thread wiring (modify)

- **Import order:** `positional_extract` imports `DeterministicRowSource` from
  `row_source` at module import; therefore `row_source.py` imports
  `model_extract` **lazily inside** `ModelRowSource.parse`/`build_model_row_source`
  (never at module top), and `model_extract` imports `positional_extract`
  normally. A test imports `positional_extract, row_source, model_extract` in
  that order and asserts no `ImportError`.
- `row_source.ModelRowSource` (replaces the placeholder body;
  `producer_name = "model"`): `__init__(runtime=None, config=None, cancel=None,
  notify=None)`; `parse(path, ledger, bank=None, statement_type="auto")`:
  unconfigured (no runtime and no config) → raises `RowSourceNotConfigured`
  with a message that keeps the substring "not configured" (Slice 0 contract
  and pinned tests preserved); configured → builds the runtime lazily on first
  use (`ModelRuntime(config)`; `start()` deferred to the first request), calls
  `extract_with_model(...)`, maps `ModelFailure` → `UnsupportedStatementError(
  message, code=code)`, stores `last_diagnostics` (the `(rows, diagnostics)`
  dict; the harness is the only reader) and returns `(rows, diagnostics)`;
  tracks consecutive start failures: after two, a `_disabled` flag makes later
  `parse()` calls raise `MODEL_UNAVAILABLE` without spawning; `close()` kills
  the child and resets the runtime state. `build_model_row_source(config_path=
  None, cancel=None, notify=None) -> ModelRowSource | None` is defined **only
  here** (None when the config is absent/invalid/disabled); it reads
  `config.LOCAL_AI_CONFIG_PATH` through the module attribute when `config_path
  is None`; `build_row_source("model")` keeps returning the unconfigured
  placeholder.
- `positional_extract.AutoRowSource`: `__init__(self, parser=None,
  model_source=None)`; step 4 after the positional step: only when steps 1–3
  produced no rows, `self._model_source is not None`, and the error was not
  `NO_TEXT_LAYER`: call `self._model_source.parse(path, ledger, bank=bank,
  statement_type=statement_type)`; rows → return with diagnostics (`producer`
  already `"model"`); `UnsupportedStatementError` codes propagate (a model
  `MODEL_UNRESOLVED` replaces the generic `LAYOUT_UNRESOLVED`; `NO_TEXT_LAYER`
  passes through; `MODEL_UNAVAILABLE` from a disabled runtime propagates); when
  `model_source is None` the chain raises `LAYOUT_UNRESOLVED` exactly as today.
  `close()` forwards to the model source.
- `pdf_import.PdfWorksheetThread.__init__`: when `row_source is None`:
  `model_source = build_model_row_source(cancel=lambda: self._cancelled,
  notify=self._activity)`; `AutoRowSource(parser=..., model_source=...)`.
  `_activity(message)` emits `progress_signal` with `int(self._last_fraction *
  100)`; `_progress` records `_last_fraction`; `_activity` is on the thread.
  The stage messages are emitted at: `Checking local model…` — in
  `ModelRowSource.parse` before the first start; `Loading local model…` — in
  `ModelRuntime.start()` when a start runs; `Reading <file> with the local
  model…` — in `extract_with_model` before the request. `run()` gets a
  `finally` that calls `close()` on the row source when present.
  `request_cancel()` is unchanged; the model source sees `self._cancelled`
  through its `cancel` callable. `_default_row_source()` and `PDFImportThread`
  are untouched.
- `config.py`: `LOCAL_AI_CONFIG_PATH = STATE_DIR / "local_ai.json"`,
  `PROJECT_ROOT = APP_ROOT`, `inside_project(path, root=None)` (shared with the
  harness; the harness calls it with `root=statement_eval.PROJECT_ROOT`).
- No change to `worksheet.py`, `import_worksheet_dialog.py`,
  `import_manager.py`, `import_run_log.py`, `parser_integration.py`,
  `import_rules.py`, `pdf_import.PDFImportThread`, `_default_row_source()`.

#### 4. Fingerprint and identity (unchanged; profile test only)

- No edit to `parser_integration.raw_rows_to_import_lines`,
  `import_rules.attach_statement_ids` or the formula
  `file_key::date::desc[:40]::amount::occurrence`. Under D2 the app derives
  date, amount and description from the selected source words; two model
  profiles that select the same row lines and the same `D`/`A` words therefore
  produce identical ids, and a profile selecting different `D`/`A` words
  changes `date_part`/`amount_part` and the id (R4). There is no
  `identity_anchor`, no extra key and no fingerprint risk item.
- Tests (`test/test_model_extract.py`): two scripted profiles selecting the
  same row lines with different role letters inside the description span (same
  `D`/`A` words) → identical id sets under the existing formula; a profile
  selecting different `D`/`A` words → different id; non-model ids unchanged
  (existing pinned tests stay green). Both `parser_integration.py` and
  `import_rules.py` (and `test/test_parser_integration.py`,
  `test/test_import_rules_base_currency.py`) are in the Unchanged list.
- `PageText`/`SourceSpan` are not consumed by this slice: `read_document_lines`
  returns plain lines; a follow-up may move span resolution into the seam
  (Future Improvements).

#### 5. Challenge corpus (`statement_challenge.py` + `statement_corpus.py` helpers)

- `statement_corpus.py`: additive helpers — `generate_corpus(root, specs,
  corpus_id)` (the loop inside `generate_synthetic_corpus`), public
  `make_spec`/`bank_truth`/`credit_truth`/`render_document`/`write_json`
  aliases, and one `_LAYOUTS` entry `odd_headers` (the only edit:
  `LAYOUT_COLUMNS` is derived from `_LAYOUTS`). The `odd_headers` entry has
  columns `when`, `narrative`, `ref`, `money`, `running` at fixed x positions
  and a `column_order`; none of the five keys is in `DEFAULT_COLUMNS` or any
  shipped template, so the positional engine binds no header and abstains.
  `generate_synthetic_corpus` delegates; the 16-document output stays
  byte-identical (digest test unchanged).
- `statement_challenge.py`: `CHALLENGE_CORPUS_ID =
  "cognifinance_statements_challenge_v1"`; `CHALLENGE_SPECS` — six documents,
  26 truth rows, one document with `expected_outcome: "abstain"` (the harness
  derives `expected_abstain_docs == 1`; not a manifest field), all built
  through the same spec/render path; the three headerless documents use
  `header=()` + `row_texts`; `challenge_odd_headers` uses the `odd_headers`
  layout (header drawn through it). Title/header line counts are pinned:
  doc 1 three title lines plus the dated opening-balance line; doc 2 two title
  lines plus the dated payment-due line; doc 3 two title lines, the header, an
  opening balance; doc 4 two title lines; doc 5 two title lines; doc 6 three
  title lines plus prose. `expected_candidates` = the truth row count under the
  D6 census rule (`headerless_ambiguous`-style abstain documents have their
  row count as the label; `scanned_empty` is 0 — both unchanged):
  1. `challenge_headerless_bank` — headerless, title `NORTHBANK` / `Statement
     of account` / `Chequing account`, opening balance, 6 rows (date,
     description, amount, balance), closing balance, and a dated summary line
     `Opening balance as of 2025-11-01 1,000.00` (excluded by the `opening
     balance` phrase); `oracle="balance_chain"`; 6 rows; tags
     challenge/headerless/balance_chain.
  2. `challenge_headerless_card` — headerless, title `CIBC Credit Card` /
     `Statement`, 5 rows (date, description, amount), a dated summary line
     `Payment due date 2025-12-01 Minimum payment 25.00` (excluded by the
     `payment due` / `minimum payment` phrases); `oracle="none"`; 5 rows; tags
     challenge/headerless/credit_card.
  3. `challenge_odd_headers` — headers `When | Narrative | Ref | Money |
     Running` through the `odd_headers` layout (none in the default column
     vocabulary; the positional engine cannot bind the header), opening/closing
     balance, 6 rows whose description includes the reference column
     (`Narrative Ref`); `oracle="balance_chain"`; 6 rows; tags
     challenge/odd_headers/balance_chain.
  4. `challenge_wrapped_card` — credit card, headerless, 4 rows whose
     descriptions wrap (`AMAZON` / `ORDER 5678`, `COFFEE` / `SHOP 1234`); the
     truth description is the joined source text; `oracle="none"`; 4 rows;
     tags challenge/wrapped/credit_card.
  5. `challenge_cr_dr_bank` — headerless bank, no balance, amounts printed with
     trailing `DR` / `CR`; `oracle="none"`; 5 rows; tags
     challenge/cr_dr/no_balance.
  6. `challenge_expected_abstain` — an account-summary letter (title + prose
     lines, no line with a date shape and a money token, no rows);
     `expected_outcome="abstain"`; 0 rows; tags challenge/abstain.
- `generate_challenge_corpus(root)` uses `generate_corpus`;
  `load_corpus`/`validate_corpus` unchanged (schema v1, `synthetic: true`);
  two generations byte-identical. `auto` (no model) abstains on all six; the
  model is expected to resolve 1–5 and abstain on 6.
- **Census pre-screen expectations:** `--validate-corpus` on the 16-document
  corpus → 16/16 ok (labels unchanged; `headerless_ambiguous` label 3, three
  date+money row lines; `scanned_empty` 0); on the challenge corpus → 6/6 ok
  (docs 1–2 dated summary lines excluded by phrases; doc 3's header has no
  date/money; doc 4's continuation lines carry no date; doc 6 has no
  date+money line); a text-less PDF reports `0/0 ok` without error.
- `docs/statement_corpus.md`: add the D6 census formula and vocabulary, the D2
  description rule, the extended real-corpus composition (≥ 1 statement from a
  layout with no shipped template, `expected_outcome: "rows"`, plus ≥ 1 scanned
  statement) and the real-run decision record.
- The 16-document corpus is not modified (rows/docs/digest/labels unchanged).

#### 6. Harness (`statement_eval.py`)

- **Producers and `--producer` default.** `model` = `ModelRowSource` behind the
  same automatic chain (`AutoRowSource` with `model_source`), i.e. exactly the
  app's behaviour with a model configured; `model_only` = `ModelRowSource`
  directly on every document. Both require `--local-ai-config`. `--producer`
  omitted = the **geometry producers only** (`PRODUCERS`), independent of
  `--local-ai-config`; `model`/`model_only` run only when named. The registry
  is built in `main` as `{**PRODUCERS, "model": <factory>, "model_only":
  <factory>}` around the config path; `--producer` validation checks the
  union; naming a model producer without `--local-ai-config` → exit 3 with
  `"producer 'model' requires --local-ai-config PATH"` (the message lists the
  union); naming a model producer when the config path loads to `None`/is
  invalid → exit 2 with a clear message and no run (not a silent
  `PARSE_ERROR`).
- **Lifetime.** `evaluate_document` keeps its `row_source_factory` parameter
  (existing call sites and tests unchanged); the producer factory returned to
  `evaluate_corpus` **caches** its single `ModelRowSource` instance;
  `evaluate_corpus` wraps the per-producer document loop in
  `try/finally` and calls `getattr(source, "close", None)` (the geometry
  sources have no `close()`); producers run sequentially, so two model
  producers create two children across the run, one at a time, each closed
  before the next starts. After each document the harness reads
  `source.last_diagnostics` (model producers only) and collects `model_timing`
  and `model_memory`: `cold_start_s` = the first model document's `hash_s +
  startup_s`; `chat_s` for `median_chat_s`/`max_chat_s` = expected-rows
  documents that actually sent a request (a document that failed before
  sending is excluded); `peak_total_mb` = max over the producer's lifetime.
- **Per-document result fields.** `evaluate_document` passes into
  `_score_document` two new fields from the prepared worksheet: `balance_mismatches`
  (the **count** of `data.balance_mismatches` for the file — the entries carry
  row descriptions and must not reach the report) and `lines_skipped` (from
  `FileRecord.lines_skipped`); the block builder uses them for
  `reported.balance_mismatches`, check `balance_mismatches` (0 on balance-chain
  documents, identified by the label `oracle == "balance_chain"`) and
  `partial_geometry_docs` (`auto` rows > 0 with shortfall > 0 or
  `lines_skipped` > 0). List both fields in `test/test_statement_eval.py`'s
  expected per-document keys.
- **Bar.** `build_bar` and `BAR_APPLIES_TO` keep their signature and their
  four-key output (`applies_to`, `thresholds`, `producers`, `pass`) for the
  16-document corpus and a non-synthetic `--corpus`; the eight pinned
  `build_bar(...)` calls and `test_report_top_level_shape` stay green. On the
  challenge corpus (`corpus.id == CHALLENGE_CORPUS_ID`) `build_report` overrides
  the block to `{applies_to, thresholds, producers: {}, pass: null, reason:
  "the challenge corpus is the model decision set"}` — the `reason` key is
  present only when the bar is not applicable; `render_markdown` prints the
  reason instead of `Overall bar pass: null`. On a non-synthetic corpus the bar
  keeps the unchanged 16-document thresholds and is **reported, not gated**, for
  the model decision; the record notes that `state_counts` is a synthetic-corpus
  expectation.
- **CLI.** Add `--synthetic-challenge` (mutually exclusive with `--synthetic`
  and `--corpus`; generates the challenge corpus into the auto temp dir, same
  in-repo exemption as `--synthetic`) and `--local-ai-config PATH`. The
  existing `--validate-corpus` mode gains the census comparison, **appended**
  to the existing `Corpus valid: <corpus_id> — N documents, digest <digest>`
  line (keeping "valid" and the document count): per document `id: app=N
  expected=M ok|MISMATCH` and a summary `census K/N ok`; schema validation still
  runs first; exit 0 when all match and 2 otherwise; the `--synthetic` branch
  gains the same comparison; a text-less PDF reports `0/0 ok`. No
  `--check-census`; no `--write-challenge-fixtures` (`docs/local_model.md`
  gives the one-line `generate_challenge_corpus(<dir>)` recipe). Existing flags
  and exit codes (0 ok, 2 corpus/schema/path error, 3 unknown/empty producer)
  unchanged.
- **Report.** Per-producer table gains `model` and `model_only` rows; new
  `model` block per D13: `evaluated`, `decisive`, `corpus_id`, `model`, `census`,
  `checks` (with the slugs `silent_wrong_rows`, `row_accuracy`,
  `abstention_unexpected`, `abstention_ok`, `failed_expected_abstain`,
  `shortfall`, `cannot_post`, `balance_mismatches`, `forbidden_codes`,
  `max_chat_s`, `cold_start_s`, `memory`, `value`), `latency`, `memory`, `value`,
  `reported`, `status`, `reason`, `pass`. `evaluated = ("model" in producers
  and corpus.id != SYNTHETIC_CORPUS_ID)`; `decisive = (_corpus_kind(corpus.root)
  == "non_synthetic")`; add `SYNTHETIC_CORPUS_ID` to the imports. The block's
  census is an independent all-document comparison (`census_candidates(
  read_document_lines(pdf))` against `labels.expected_candidates`; `checked` =
  number of documents) — not `summary["census_*"]`. `failed_expected_abstain`
  is computed in the block builder (expected-abstain documents whose failure
  code is a `MODEL_*` other than `MODEL_UNRESOLVED`; no `summarize_documents`
  edit). A non-synthetic run without `auto` → `inconclusive`, reason "auto
  producer not run"; a challenge run without `auto` leaves the `auto`-based
  value fields `null`. `schema_version` stays 1 and `evaluator` stays
  `"statement_eval/1"`. Markdown gains a `## Model decision` section (checks
  table, census, latency, memory `peak_total_mb`, value, reported metrics,
  status, reason, decisive, model id/manifest sha/prompt version) and a
  per-document outcome list for `model`, `model_only` and `auto`.
- **Privacy.** Real corpus (`synthetic: false`) reports and corpus stay outside
  the repo as today; the `model` block contains no statement text; a
  `local_ai.json`/weights/manifest inside the project root is refused with exit
  2 (same helper as the app; `config.inside_project(path,
  root=statement_eval.PROJECT_ROOT)`).
- **Expected fake-runtime challenge run**: `--producer auto,model,model_only`;
  `model` block `evaluated: true`, `decisive: false`, `status: "pass"`,
  `pass: true`, `reason: null`, `census: {checked: 6, ok: 6, mismatched: 0}`,
  `value: {expected_rows_docs: 5, expected_rows_docs_resolved: 5,
  auto_abstained_expected_rows_docs: 5, model_resolved_docs: 5,
  partial_geometry_docs: 0}`, `bar.pass: null` with reason
  `"the challenge corpus is the model decision set"`; `auto` abstains on all
  six (its own producer row); per-document for `model`:
  `challenge_headerless_bank` 6/6 correct, `Ready` 6, `balance_chain`;
  `challenge_odd_headers` 6/6, `Ready` 6, `balance_chain`;
  `challenge_headerless_card` 5/5, `Unverified` 5; `challenge_wrapped_card` 4/4
  with joined descriptions, `Unverified` 4; `challenge_cr_dr_bank` 5/5
  `Unverified` 5; `challenge_expected_abstain` abstained via `MODEL_UNRESOLVED`,
  zero rows; totals: 26 label rows, 26 extracted/paired/correct,
  `row_accuracy`/`recall`/`precision` 1.0, `silent_wrong_rows` 0, shortfall 0,
  `abstention_ok` 1, `abstention_unexpected` 0, `failed_expected_abstain` 0,
  `value` 5/5/5/5/0; `model_only` row: 26/26 correct (doc 6 abstains).
- **16-document regression with the model enabled**: `--synthetic --producer
  deterministic,template,positional,auto,model --local-ai-config <cfg>`:
  `bar.pass: true` unchanged; `model` block `evaluated: false`; model rows
  identical to `auto` where `auto` resolves; `scanned_empty` → `NO_TEXT_LAYER`;
  `headerless_ambiguous` reported (not gated); deterministic baseline
  unchanged.
- **`model_only` on the 16-document corpus** (optional, reported): the
  head-to-head accuracy/latency/silent-wrong of the model on the common
  layouts; `model_only` is not gated by the bar or the model criterion (the
  criterion is the chain `model` producer on the challenge/real corpora).

#### 7. Public helpers and small edits

- `positional_extract.py`: add public wrappers `read_document_lines(pdf_path)`
  (flattened `_read_pages` lines with `page`, `text`, `words`; `words` passed
  through unchanged), `money_tokens_in_line(line)`, `parse_amount_with_marker(
  text, style=None) -> tuple[Decimal | None, str | None]` and `cr_dr_marker(
  word) -> bool` (thin wrappers over `_money_tokens`, `_parse_amount_with_marker`,
  `_has_cr_dr` / `_CR_DR_SUFFIX_RE` / `_CR_DR_PREFIX_RE`); add the four new
  public names to `__all__`, existing entries unchanged; no refactor of
  `extract_statement` (the sign/balance loop stays as it is; the model module
  carries its own copy and the equivalence test); `AutoRowSource` model step/
  `close`.
- `find_date_shapes` is imported by `model_extract` from its home
  `statement_templates.py`.
- `config.py`: `LOCAL_AI_CONFIG_PATH`, `PROJECT_ROOT = APP_ROOT`,
  `inside_project(path, root=None)`; the harness calls
  `inside_project(path, root=statement_eval.PROJECT_ROOT)`.
- `row_source.py`: real `ModelRowSource`, `build_model_row_source`, `close()`,
  `last_diagnostics`, lazy `model_extract` import.
- `pdf_import.py`: `PdfWorksheetThread` model wiring, stage messages, close;
  `request_cancel` unchanged.
- `statement_corpus.py`: helpers/generalised generation and the `odd_headers`
  `_LAYOUTS` entry (D12).
- `Changelog.md`: `[Unreleased]` subsection `Local model extraction
  (experiment)`; no `APP_VERSION` bump.
- New docs: `docs/local_model.md` — config and manifest schemas, the
  `STATE_DIR`/`BASE_DIR` location, runtime recipes (llama.cpp `llama-server`
  with `--no-mmap`, Basalt `serve`, Ollama OpenAI endpoint), the
  `--host`/`--port`/`-c` flags, how to build the manifest and SHA-256, the
  licence check and the `commercial_ok` override, enable/disable, the kill
  switch/Job Object/ceiling/orphan behaviour, privacy and the owner trust
  boundary, the kill criterion and how to run the harness (`--validate-corpus`
  census, challenge, real), the `generate_challenge_corpus` recipe,
  limitations (text-layer only; three sign rules; a row line is date →
  description → amount → optional balance; one model per run; no OCR; no
  partial-geometry fallback; 150-line / 60,000-char cap; Windows-only guards;
  VRAM not measured).
- New tests: `test/test_model_extract.py` (prompt/ids/token list, reply
  parsing, description span, A-run rule, CR/DR with the marker as `I` and as
  `A`, date order incl. dotted and conflicting evidence, amount/balance/sign/
  oracle/census incl. `TOTAL FITNESS` and the summary phrases, over-cap,
  timing/memory, `ModelFailure` → `UnsupportedStatementError` mapping, two
  profile id stability under the existing formula, sign-loop equivalence,
  log-privacy `caplog` test, import-order assertion),
  `test/test_model_runtime.py` (config/manifest/weights + `context_tokens`
  bound, **in-repo config vs in-repo weights/manifest outcomes**, HTTP proxy
  env, redirecting fake, `0.0.0.0` bind → probe **accepts** → refused, child
  lifecycle, Job Object parent-kill, memory limit/sampler, timeout, cancel,
  crash, state machine/restart, two-start-failure disable, JSON-mode fallback,
  HTTP 400/413 mapping, unmeasurable tree, close, non-Windows fallback test),
  `test/test_statement_challenge.py` (challenge schema/determinism/counts/
  census rule/description rule; `auto` abstains; `--validate-corpus` 6/6 ok;
  fake-runtime model run; criterion pass/fail/inconclusive cases; separate
  one-document over-cap labelled fixture), helper `test/fake_model_runtime.py`
  (a stdlib OpenAI-compatible HTTP child with a deterministic selection policy
  over the prompt plus scripted modes: digit reply, malformed JSON, sloppy
  entry, omitted row, wrong amount, slow reply, memory hog, crash, redirecting,
  `0.0.0.0` bind, long/over-cap document).
  Modified tests: `test/test_auto_row_source.py` (chain order,
  model-only-on-abstention, `NO_TEXT_LAYER`, disabled unchanged, post-disable
  `MODEL_UNAVAILABLE`, `PdfWorksheetThread` wiring, stage messages, cancel,
  close, runtime restart, two-start-failure disable — the thread-wiring tests
  are 3b work), `test/test_statement_eval.py` (`model`/`model_only` with `auto`,
  `--producer` default, challenge flags, `--validate-corpus` census,
  `model` block pass/fail/inconclusive, bar rules, per-document fields, lifetime
  and sequential producers, CLI errors), `test/test_statement_corpus.py`
  (helpers, 16-document digest unchanged, challenge determinism, census and
  description rules, `odd_headers` entry), `test/test_row_source.py`
  (configured/unconfigured `ModelRowSource`, "not configured" message, close,
  disable).
- **Test isolation convention.** Because the pytest sandbox sets `TMP/TEMP` to
  `_gate_tmp/s1tmp` (inside the repo root), every model test that needs a fake
  config/weights/manifest monkeypatches the project-root seam
  (`config.PROJECT_ROOT` and/or `statement_eval.PROJECT_ROOT` to
  `tmp_path / "fake_project"`) and `config.LOCAL_AI_CONFIG_PATH` to a temp file;
  harness CLI tests either write the fake files outside the repo root or patch
  the seam; existing suites that construct `PdfWorksheetThread` isolate the
  default config path (a conftest autouse fixture pointing
  `config.LOCAL_AI_CONFIG_PATH` at a non-existent temp path, or an explicit
  `model_source`), so the real config card 3c writes into `STATE_DIR` cannot
  change them; `load_local_model_config`/`build_model_row_source` read the
  module attributes at call time so the monkeypatches work.
- Focused commands (both test gates stay the gate; use `python -m pytest`):
  - model: `python -m pytest test/test_model_extract.py
    test/test_model_runtime.py test/test_statement_challenge.py
    test/test_auto_row_source.py test/test_statement_eval.py
    test/test_statement_corpus.py test/test_row_source.py
    test/test_worksheet.py test/test_import_worksheet_dialog.py
    test/test_import_manager_pdf_worksheet.py -q`
  - 2b-1 focused and 2b-2 focused commands unchanged and still green (see the
    Slice 2 design Verification Plan and `slice2_handoff_summary.md`).
  - Harness (fake runtime): `python statement_eval.py
    --synthetic-challenge --validate-corpus`;
    `python statement_eval.py --synthetic-challenge --producer
    auto,model,model_only --local-ai-config <cfg> --md <tmp>/report.md
    --json <tmp>/report.json`; regression: `--synthetic --producer
    deterministic,template,positional,auto,model --local-ai-config <cfg>`;
    test logs/reports live under `_gate_tmp/slice3a/` (3a) and
    `_gate_tmp/slice3b/` (3b).
  - Real run (owner-supplied weights/runtime): challenge then real corpus as
    in CUJ 2/3; reports outside the repo; results recorded on the card.
