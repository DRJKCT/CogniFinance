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
                       read_document_lines (plain lines: page, text, words)
                       caps: <= 150 lines and <= 60,000 chars; over-cap -> MODEL_UNRESOLVED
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
  default; `config.PROJECT_ROOT = Path(__file__).resolve().parent` and
  `config.inside_project(path)` are added in this slice and shared with the
  harness):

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

  `load_local_model_config(path=None)`: a missing file, unparseable JSON,
  `enabled` not `true`, a malformed schema, a command missing any of `{host}`,
  `{port}`, `{weights}`, or a config/weights/manifest path inside
  `config.PROJECT_ROOT` → `None` (disabled; reason logged; the app behaves as
  today). Validation covers every key (`enabled` boolean; `command` non-empty
  list of strings with the three placeholders; positive integers for the
  limits/timeouts; non-empty weights paths; `json_mode` boolean). `{host}` =
  `127.0.0.1`, `{port}` = the free loopback port the app allocates, `{weights}`
  = the weights path; no shell, no endpoint URL. Code constants (not config
  keys): `temperature = 0`, `rss_interval_s = 0.2`, `cancel_poll_s = 0.2`.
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
  when given, paths outside the repo, `context_tokens` ≥ the bound. Any failure
  → `ModelFailure("MODEL_UNAVAILABLE", …)` with a statement-free detail for the
  log (ids/codes/status only).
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
    0.2 s sampler; poll `GET /v1/models` over
    `http.client.HTTPConnection("127.0.0.1", port)` until 200 or
    `startup_timeout_s`; run the **bind-scope probe** (attempt a TCP connect to
    the machine's non-loopback IPv4 address on the allocated port; accepted →
    kill + `MODEL_UNAVAILABLE`); on any failure kill the tree and raise
    `MODEL_UNAVAILABLE` (or `MODEL_MEMORY` if the ceiling was breached during
    load). Non-Windows: no Job Object and no sampler; only `terminate()`/
    `atexit` apply (documented limitation).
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
  - Injected seams for tests: `process_factory`, `rss_reader`, `bind_probe`
    (and a fake runtime object with the same small interface for unit tests).

#### 2. `model_extract.py` (new, Qt-free, stdlib only) — selection contract, prompt, resolution, census

- **Constants and messages**: `PROMPT_VERSION = "1"`; the six `MODEL_*` codes
  and messages above are imported from `model_runtime.py` and re-exported; the
  skipped-line codes `MODEL_ROW_INVALID` and `ZERO_AMOUNT` are defined here
  alongside the reused `DATE_UNPARSEABLE`, `AMOUNT_UNPARSEABLE`,
  `UNSUPPORTED_CREDIT_ROW`, `UNMATCHED_LINE`; no statement text in details.
- **Line model and the one request.** `read_document_lines(pdf_path)` (public
  wrapper in `positional_extract`, over `_read_pages` / `cluster_lines`)
  returns the document's clustered lines in reading order:
  `[{"page": 0, "text": "...", "words": [{"text": "...", …}]}]` (plain lines;
  the Slice 0 `PageText`/`SourceSpan` layer is not consumed by this slice —
  D7). If `len(lines) > max_lines` or the prompt would exceed
  `max_prompt_chars`, `extract_with_model` raises `MODEL_UNRESOLVED` before any
  request. Line ids are base-26 letters (`a`..`z`, `aa`..) over the document's
  lines in order; a 150-line document reaches `et`. One prompt is sent for the
  whole document: `DOCUMENT LINES:` followed by `<id>: <line["words"] joined by
  single spaces>`; the role length is checked against `len(line["words"])`, so
  the prompt, the validator and the parser use one token list.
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
  only.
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
  - date order: evidence and hint rules of D3; date parse failure → skipped
    `DATE_UNPARSEABLE`; amount parse failure → skipped `AMOUNT_UNPARSEABLE`;
    parsed amount 0.00 → skipped `ZERO_AMOUNT`; balance parse failure →
    `balance=None` (`balance_check="unverified"`); opening/closing/total amount
    parse failure → ignored (no oracle claimed);
  - account type: `infer_account_type(statement_type, title_text, detected)`,
    `title_text` = first three non-empty lines' text, `detected = {"balance"}`
    if any row has a `B` role else the empty set; sign rule: `infer_sign_rule(
    account_type, detected, amount_texts)`; currency: `infer_currency(
    title_text)`. Any `UnsupportedStatementError` (`LAYOUT_UNRESOLVED`) from
    these helpers is caught and re-raised as `MODEL_UNRESOLVED` (reason logged);
  - sign rules: `credit_card_charges` drops a row with `parsed < 0` or a CR
    marker as `UNSUPPORTED_CREDIT_ROW` and uses `abs(amount)`; `cr_dr` keeps
    the printed marker sign; `balance_chain` resolves signs from the delta with
    `BALANCE_TOLERANCE` and sets `balance_check` ok/mismatch/unverified with
    the mismatch detail — the same loop as `positional_extract.extract_
    statement` (871–894), implemented here for the experiment, with a test
    feeding the same raw rows through both and asserting equal outcomes;
  - oracle: `balance_chain` when the sign rule is `balance_chain` and the
    opening balance parsed; else `statement_total` when the total line parsed;
    else `none`; `closing_balance` from the closing line;
  - census: `census_candidates(document_lines)` — the D6 model-independent
    predicate (non-boilerplate lines with a date-shaped token and a
    money-shaped token; boilerplate = title area, footer patterns, summary
    phrases with the bare-`total` rule; the model's validation lines are not
    excluded); `rows_on_document` is that count; `skipped_lines`;
    `balance_mismatches`; `opening_balance`, `closing_balance`,
    `declared_total`;
  - no anchors and no fingerprint fields; the existing `attach_statement_ids`
    formula runs on the app-derived values unchanged;
  - diagnostics: the existing keys plus `model_id`, `prompt_version`,
    `model_timing` (`hash_s`, `startup_s`, `chat_s`, `constrained`),
    `model_memory` (`peak_total_mb`, `peak_commit_mb`, `peak_working_set_mb`,
    `samples`); `producer: "model"`.
- **`extract_with_model(pdf_path, ledger, runtime, bank=None,
  statement_type="auto", cancel=None, notify=None)`** returns `(rows,
  diagnostics)` (rows = import lines from `raw_rows_to_import_lines`); raises
  `UnsupportedStatementError` for the `MODEL_*` codes and `NO_TEXT_LAYER`.
- **Codes summary:** six file-level `MODEL_*` codes with one message each
  (Component 1); six skipped-line codes (`DATE_UNPARSEABLE`,
  `AMOUNT_UNPARSEABLE`, `UNSUPPORTED_CREDIT_ROW`, `UNMATCHED_LINE`,
  `MODEL_ROW_INVALID`, `ZERO_AMOUNT`). The model's `MODEL_*` codes are not
  `LAYOUT_UNRESOLVED`; `NO_TEXT_LAYER` is unchanged.

#### 3. `row_source.py`, chain and thread wiring (modify)

- `row_source.ModelRowSource` (replaces the placeholder body;
  `producer_name = "model"`): `__init__(runtime=None, config=None, cancel=None,
  notify=None)`; `parse(path, ledger, bank=None, statement_type="auto")`:
  unconfigured (no runtime and no config) → raises `RowSourceNotConfigured`
  (Slice 0 contract preserved); configured → builds the runtime lazily on first
  use (`ModelRuntime(config)`; `start()` deferred to the first request),
  `extract_with_model(...)`, maps `ModelFailure` → `UnsupportedStatementError(
  message, code=code)`, returns `(rows, diagnostics)`; tracks consecutive
  start failures: after two, a `_disabled` flag makes later `parse()` calls
  raise `MODEL_UNAVAILABLE` without spawning; `close()` kills the child and
  resets the runtime state. `build_model_row_source(config_path=None,
  cancel=None, notify=None) -> ModelRowSource | None` is defined **only here**
  (None when the config is absent/invalid/disabled); `build_row_source("model")`
  keeps returning the unconfigured placeholder.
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
  100)`; the stage messages are `Checking local model…`, `Loading local
  model…` and `Reading <file> with the local model…`; `_progress` records
  `_last_fraction`; `run()` gets a `finally` that calls `close()` on the row
  source when present. `request_cancel()` is unchanged; the model source sees
  `self._cancelled` through its `cancel` callable. `_default_row_source()` and
  `PDFImportThread` are untouched.
- `config.py`: `LOCAL_AI_CONFIG_PATH = STATE_DIR / "local_ai.json"`,
  `PROJECT_ROOT = Path(__file__).resolve().parent`, `inside_project(path)`
  (shared with the harness).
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
- Tests: two scripted profiles selecting the same row lines with different
  role letters inside the description span (same `D`/`A` words) → identical id
  sets under the existing formula; a profile selecting different `D`/`A` words
  → different id; non-model ids unchanged (existing pinned tests stay green).
- `PageText`/`SourceSpan` are not consumed by this slice: `read_document_lines`
  returns plain lines; a follow-up may move span resolution into the seam
  (Future Improvements).

#### 5. Challenge corpus (`statement_challenge.py` + `statement_corpus.py` helpers)

- `statement_corpus.py`: additive helpers — `generate_corpus(root, specs,
  corpus_id)` (the loop inside `generate_synthetic_corpus`), public
  `make_spec`/`bank_truth`/`credit_truth`/`render_document`/`write_json`
  aliases, and a `_LAYOUTS`/`LAYOUT_COLUMNS` entry for the odd-headers `ref`
  column; `generate_synthetic_corpus` delegates; the 16-document output stays
  byte-identical (digest test unchanged).
- `statement_challenge.py`: `CHALLENGE_CORPUS_ID =
  "cognifinance_statements_challenge_v1"`; `CHALLENGE_SPECS` — six documents,
  26 truth rows, `expected_abstain_docs = 1`, all built through the same
  spec/render path (`header=()` + `row_texts`; titles carry explicit
  bank/credit-card words and currency markers; `oracle`; `expected_outcome`;
  `expected_candidates` = truth row count under the D6 census rule):
  1. `challenge_headerless_bank` — headerless, title `NORTHBANK` / `Statement
     of account` / `Chequing account`, opening balance, 6 rows (date,
     description, amount, balance), closing balance, and a dated summary line
     `Opening balance as of 2025-11-01 1,000.00` (date + money, excluded by the
     `opening balance` phrase); `oracle="balance_chain"`; 6 rows; tags
     challenge/headerless/balance_chain.
  2. `challenge_headerless_card` — headerless, title `CIBC Credit Card` /
     `Statement`, 5 rows (date, description, amount), a dated summary line
     `Payment due date 2025-12-01 Minimum payment 25.00` (excluded by the
     `payment due` / `minimum payment` phrases); `oracle="none"`; 5 rows; tags
     challenge/headerless/credit_card.
  3. `challenge_odd_headers` — headers `When | Narrative | Ref | Money |
     Running` (none in the default column vocabulary; the positional engine
     cannot bind the header), opening/closing balance, 6 rows whose description
     includes the reference column (`Narrative Ref`); `oracle="balance_chain"`;
     6 rows; tags challenge/odd_headers/balance_chain.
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
- `docs/statement_corpus.md`: add the D6 census formula and vocabulary, the D2
  description rule, the extended real-corpus composition (≥ 1 statement from a
  layout with no shipped template, `expected_outcome: "rows"`, plus ≥ 1 scanned
  statement) and the real-run decision record.
- The 16-document corpus is not modified (rows/docs/digest/labels unchanged);
  `--validate-corpus` on it is expected to be 16/16 ok under the app census
  (verified in 3a).

#### 6. Harness (`statement_eval.py`)

- **Producers**: `model` = `ModelRowSource` behind the same automatic chain
  (`AutoRowSource` with `model_source`), i.e. exactly the app's behaviour with
  a model configured; `model_only` = `ModelRowSource` directly on every
  document. Both require `--local-ai-config`; `--producer model` (or
  `model_only`) without it → exit 3 with `"producer 'model' requires
  --local-ai-config PATH"`. The producer registry is built in `main` as
  `{**PRODUCERS, "model": <factory>, "model_only": <factory>}` around the
  config path; `--producer` validation checks the union; `deterministic`,
  `template`, `positional`, `auto` are unchanged. The model runs include
  `auto` (`--producer auto,model,model_only` on the challenge corpus; the real
  run includes `auto` too) so `value` and `partial_geometry_docs` have one
  shape on both corpora.
- **Lifetime**: one row source per producer per run — the producer factory
  caches its instance; it is shared across that producer's documents and
  closed in a `finally` after the producer's document loop; `evaluate_document`
  no longer builds a source per document; producers run sequentially (two
  model producers create two children across the run, one at a time, each
  closed before the next starts). `ModelRowSource` records `model_timing` and
  `model_memory` in each document's diagnostics; the harness collects them for
  the `model` block (`chat_s` per expected-rows document, cold start from the
  first use, `peak_total_mb` over the producer's lifetime).
- **CLI**: add `--synthetic-challenge` (mutually exclusive with `--synthetic`
  and `--corpus`; generates the challenge corpus into the auto temp dir, same
  in-repo exemption as `--synthetic`) and `--local-ai-config PATH`. The
  existing `--validate-corpus` mode gains the census comparison: for each
  document it prints `id: app=N expected=M ok|MISMATCH` (the app census of D6
  against `expected_candidates`), a summary `census K/N ok`, and exits 0 when
  all match, 2 (the existing corpus-error code) on a disagreement. No
  `--check-census`; no `--write-challenge-fixtures` (`docs/local_model.md`
  gives the one-line `generate_challenge_corpus(<dir>)` recipe). Existing flags
  and exit codes (0 ok, 2 corpus/schema/path error, 3 unknown/empty producer)
  unchanged.
- **Bar**: `build_bar` and `BAR_APPLIES_TO` untouched. The bar is evaluated
  only on the 16-document bar corpus and on a non-synthetic (real) `--corpus`;
  on the challenge corpus (a synthetic corpus other than the bar corpus) the
  `bar` block reports `applies_to` unchanged, `pass: null` and the reason that
  the challenge corpus is the model decision set. The geometry producers' own
  `CENSUS_MISMATCH` behaviour is unchanged (their `rows_on_document` and the
  `expected_candidates` field keep their existing meaning).
- **Report**: per-producer table gains `model` and `model_only` rows; new
  `model` block (D13) built from the `model` summary, the `auto` summary of the
  same run, per-document outcomes, the `model_timing`/`model_memory`
  diagnostics, the census check and the corpus id; `evaluated` false on the
  16-document corpus (`SYNTHETIC_CORPUS_ID`), true otherwise; `decisive =
  (_corpus_kind(corpus) == "non_synthetic")`; census disagreement →
  `status: "inconclusive"`, `pass: null`; `failed_expected_abstain` computed in
  the block builder from the per-document outcomes (expected-abstain documents
  whose failure code is a `MODEL_*` other than `MODEL_UNRESOLVED`); a
  non-synthetic run without `auto` → `inconclusive`, reason `"auto producer not
  run"`; checks as D13; `pass = all(checks)` when evaluated and not
  inconclusive, else `null`. Markdown gains a `## Model decision` section
  (checks table, census, latency, memory `peak_total_mb`, value, reported
  metrics, status, decisive, model id/manifest sha/prompt version) and a
  per-document outcome list for `model`, `model_only` and `auto`.
- **Privacy**: real corpus (`synthetic: false`) reports and corpus stay outside
  the repo as today; the `model` block contains no statement text; a
  `local_ai.json`/weights/manifest inside `PROJECT_ROOT` is refused with exit 2
  (same helper as the app).
- **Expected fake-runtime challenge run**: `--producer auto,model,model_only`;
  `model` block `evaluated: true`, `decisive: false`, `status: "pass"`,
  `pass: true`, `census: {checked: 6, ok: 6, mismatched: 0}`, `value:
  {expected_rows_docs: 5, expected_rows_docs_resolved: 5,
  auto_abstained_expected_rows_docs: 5, model_resolved_docs: 5,
  partial_geometry_docs: 0}`, `bar.pass: null` with the challenge reason;
  `auto` abstains on all six (its own producer row); per-document for `model`:
  `challenge_headerless_bank` 6/6 correct, `Ready` 6, `balance_chain`;
  `challenge_odd_headers` 6/6, `Ready` 6, `balance_chain`;
  `challenge_headerless_card` 5/5, `Unverified` 5; `challenge_wrapped_card` 4/4
  with joined descriptions, `Unverified` 4; `challenge_cr_dr_bank` 5/5
  `Unverified` 5; `challenge_expected_abstain` abstained via `MODEL_UNRESOLVED`,
  zero rows; totals: 26 label rows, 26 extracted/paired/correct,
  `row_accuracy`/`recall`/`precision` 1.0, `silent_wrong_rows` 0, shortfall 0,
  `abstention_ok` 1, `abstention_unexpected` 0, `failed_expected_abstain` 0,
  value 5/5; `model_only` row: the same 26/26 correct.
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
  (flattened `_read_pages` lines with `page`, `text`, `words`),
  `money_tokens_in_line(line)` and `parse_amount_with_marker(text, style=None)`
  (thin wrappers over `_money_tokens` and `_parse_amount_with_marker`); no
  refactor of `extract_statement` (the sign/balance loop stays as it is; the
  model module carries its own copy and the equivalence test); `AutoRowSource`
  model step/`close`.
- `find_date_shapes` is imported by `model_extract` from its home
  `statement_templates.py`.
- `config.py`: `LOCAL_AI_CONFIG_PATH`, `PROJECT_ROOT`, `inside_project(path)`
  (the harness uses the same helper for its in-repo refusal).
- `row_source.py`: real `ModelRowSource`, `build_model_row_source`, `close()`.
- `pdf_import.py`: `PdfWorksheetThread` model wiring, stage messages, close.
- `statement_corpus.py`: helpers/generalised generation and the `ref` layout
  entry (D12).
- `Changelog.md`: `[Unreleased]` subsection `Local model extraction
  (experiment)`; no `APP_VERSION` bump.
- New docs: `docs/local_model.md` — config and manifest schemas, the
  `STATE_DIR`/`BASE_DIR` location, runtime recipes (llama.cpp `llama-server`
  with `--no-mmap`, Basalt `serve`, Ollama OpenAI endpoint), the
  `--host`/`--port`/`-c` flags, how to build the manifest and SHA-256, the
  licence gate and the `commercial_ok` override, enable/disable, the kill
  switch/Job Object/ceiling/orphan behaviour, privacy and the owner trust
  boundary, the kill criterion and how to run the harness (`--validate-corpus`
  census, challenge, real), the `generate_challenge_corpus` recipe,
  limitations (text-layer only; three sign rules; a row line is date →
  description → amount → optional balance; one model per run; no OCR; no
  partial-geometry fallback; 150-line / 60,000-char cap; Windows-only guards;
  VRAM not measured).
- New tests: `test/test_model_extract.py`, `test/test_model_runtime.py`,
  `test/test_statement_challenge.py`, helper `test/fake_model_runtime.py` (a
  stdlib OpenAI-compatible HTTP child with a deterministic selection policy
  over the prompt plus scripted modes: digit reply, malformed JSON, sloppy
  entry, omitted row, wrong amount, slow reply, memory hog, crash, redirecting,
  `0.0.0.0` bind). Modified tests: `test/test_auto_row_source.py` (chain order,
  model-only-on-abstention, `NO_TEXT_LAYER`, disabled unchanged, post-disable
  `MODEL_UNAVAILABLE`, `PdfWorksheetThread` wiring, stage messages, cancel,
  close, runtime restart, two-start-failure disable),
  `test/test_statement_eval.py` (`model`/`model_only` with `auto`, challenge
  flags, `--validate-corpus` census, `model` block pass/fail/inconclusive
  cases, bar rules, regression identity, CLI errors, one-source-per-run
  lifetime and sequential producers), `test/test_statement_corpus.py`
  (helpers, 16-document digest unchanged, challenge determinism, census and
  description rules, `_LAYOUTS` entry), `test/test_row_source.py`
  (configured/unconfigured `ModelRowSource`, close, disable).
- Focused commands (both test gates stay the gate):
  - model: `python -m pytest test/test_model_extract.py
    test/test_model_runtime.py test/test_statement_challenge.py
    test/test_auto_row_source.py test/test_statement_eval.py
    test/test_statement_corpus.py test/test_row_source.py
    test/test_worksheet.py test/test_import_worksheet_dialog.py -q`
  - 2b-1 focused and 2b-2 focused commands unchanged and still green.
  - Harness (fake runtime): `python statement_eval.py
    --synthetic-challenge --validate-corpus`;
    `python statement_eval.py --synthetic-challenge --producer
    auto,model,model_only --local-ai-config <cfg> --md <tmp>/report.md
    --json <tmp>/report.json`; regression: `--synthetic --producer
    deterministic,template,positional,auto,model --local-ai-config <cfg>`.
  - Real run (owner-supplied weights/runtime): challenge then real corpus as
    in CUJ 2/3; reports outside the repo; results recorded on the card.
