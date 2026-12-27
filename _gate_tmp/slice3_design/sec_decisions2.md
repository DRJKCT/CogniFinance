## Decisions

- **D1 — The reply is letter-coded selection, never values.** The model replies
  with JSON: `{"date_order": "dmy"|"mdy"|"ymd", "rows": [{"line": "<id>",
  "kind": "row"|"cont"|"opening"|"closing"|"total", "roles": "<letters>"}]}`.
  Line ids are base-26 letters (`a`..`z`, `aa`..) over the document's clustered
  lines in reading order; the document is capped at 150 lines (D5). `roles` has
  one letter per word of the selected line, where the line's words are
  `line["words"]` (the same list the prompt renders and the parser reads; not
  re-tokenised): `D` date, `A` amount, `B` balance, `I` ignore, `S` description
  word. `S`/`I` are accepted on a row line and are ignored for the app-derived
  description extent (D2); `S` is required on a `cont` line, where `D`/`A`/`B`
  are invalid. Any digit anywhere in the reply rejects the whole response
  (`MODEL_OUTPUT`, after one retry — D5). The model selects the row lines, the
  date/amount/balance words, the continuation lines and the validation lines;
  the description is app-derived (D2). Rationale: brief line 49 ("no model
  output contains a digit" is testable); a numeric row id, a character offset
  or a model-chosen description extent each break that invariant or let the
  model steer identity. Rejected alternatives: numeric ids; character offsets;
  model-chosen description; free-text or schema-filled values.
- **D2 — The application parses every value, derives the description and owns
  every rule.** Roles are resolved to source words (the line's word list is the
  single token list for prompt, role length and parsing). On a row line the
  date is the `D` words (one contiguous run), the amount is the single
  money-shaped `A` word, the balance is the single money-shaped `B` word if
  present, and the **description is the contiguous source words strictly
  between the last `D` word and the first `A`/`B` word**, excluding CR/DR
  marker words; the model's role letters inside that span do not change the
  description. Every word of each `cont` line joins the previous row's
  description in source order. Any CR/DR-shaped word immediately before or
  after the amount token is part of the amount text regardless of its role
  letter; the CR/DR marker predicate is the engine's
  (`positional_extract.cr_dr_marker(word)`, a thin public wrapper over
  `_has_cr_dr` / `_CR_DR_SUFFIX_RE` / `_CR_DR_PREFIX_RE`). Dates go through
  `parse_date` with the per-order tuple and the order-free formats (D3);
  amounts and balances go through the public wrappers
  `parse_amount_with_marker(text, style=None) -> tuple[Decimal | None,
  str | None]` and `parse_amount` (CR/DR markers, locale auto style) — a
  money-shaped token fails only when its parsed `Decimal` is `None`; account
  type through `infer_account_type(statement_type, title_text, detected)` where
  `title_text` is the first three non-empty lines' text and `detected` is
  `{"balance"}` when any row has a `B` role, else the empty set; sign through
  `infer_sign_rule(account_type, detected, amount_texts)` where `amount_texts`
  are the row amount texts (CR/DR markers included) — the three rules only:
  `balance_chain`, `cr_dr`, `credit_card_charges`; currency through
  `infer_currency(title_text)`. The balance chain and statement-total checks
  are the existing ones; the sign/balance loop is re-implemented in
  `model_extract` for the experiment (the positional engine is not edited) and
  a test feeds the same raw rows through both implementations and asserts the
  same `balance_check`/state outcomes. Every helper abstention
  (`UnsupportedStatementError` with `LAYOUT_UNRESOLVED`) raised inside
  `resolve_selection` is mapped to `MODEL_UNRESOLVED`. There is no
  `default_outflow`, no `debit_credit` rule and no model-chosen currency.
- **D3 — Date order is app-inferred and pinned; the hint is advisory.** Per
  order, the numeric formats tried **first** are: `dmy` = `%d/%m/%Y`,
  `%d.%m.%Y`, `%d-%m-%Y`; `mdy` = `%m/%d/%Y`, `%m-%d-%Y`; `ymd` = `%Y-%m-%d`,
  `%Y/%m/%d`. The order-free formats tried afterwards are `%d %b %Y`, `%b %d
  %Y`, `%d %b %y`, `%d-%b-%Y`, `%b %d`; the slashed and dotted defaults are not
  in the fallback list. Evidence: month-name and ISO dates are order-free; a
  slashed date is ambiguous unless a component is greater than 12; a dotted
  date (`11.05.2025`) counts as `dmy` evidence and parses as 11 May. If the
  selected dates carry unambiguous evidence the evidence decides and a
  disagreeing `date_order` is ignored; if the evidence itself conflicts across
  selected dates (one date only `dmy`, another only `mdy`) the reply is
  rejected as `MODEL_OUTPUT`; if the document is ambiguous the hint is required
  (missing hint → `MODEL_OUTPUT`) and used; a date that parses under no format
  is a skipped row (`DATE_UNPARSEABLE`). Tests cover `11/05/2025` under
  `dmy`/`mdy`/`ymd`, the dotted date (`11.05.2025` → 11 May), a contradicted
  hint (ignored) and conflicting evidence (`MODEL_OUTPUT`).
- **D4 — The model is the last step of the automatic chain, tried only on
  geometry abstention with text.** Order: deterministic → matching template →
  positional → model → abstain. Steps 1–3 are unchanged; a row set from any
  earlier step is never overridden; `NO_TEXT_LAYER` is raised before the model
  is considered (image-only PDFs never reach it); a partial read (rows > 0 with
  shortfall or skipped lines) is *not* retried by the model — that is out of
  scope for this experiment and is reported as `partial_geometry_docs` (D13).
  With no model source (`model_source is None`) the chain raises
  `LAYOUT_UNRESOLVED` exactly as today. `extract_with_model` raises
  `ModelFailure` (code + statement-free detail) for the `MODEL_*` codes;
  `ModelRowSource.parse` maps a `ModelFailure` to
  `UnsupportedStatementError(message, code=code)` and the chain propagates it
  as the file's failure code and message, not as `LAYOUT_UNRESOLVED`; a model
  `MODEL_UNRESOLVED` replaces the generic layout abstention. After two
  consecutive start failures the model is disabled for the remainder of the
  run: a later file that needs the model raises `MODEL_UNAVAILABLE` (no spawn
  attempted), while files the pre-model chain resolves import normally (D9).
  The harness's `model_only` producer runs the model on every document
  independently of the chain to give the head-to-head measurement against the
  pre-model chain (D12).
- **D5 — One request per document; whole-reply rejection only for a digit or
  unparseable JSON; per-entry drops otherwise.** The document's line model is
  sent as **one request**; `max_lines` (default 150) and `max_prompt_chars`
  (default 60,000, measured on the rendered `DOCUMENT LINES:` payload, not the
  system prompt) are hard caps — a document over either raises
  `MODEL_UNRESOLVED` before anything is sent. A reply containing any digit, or
  JSON that cannot be parsed / has the wrong top-level shape (`rows` not a
  list), is retried once with a no-statement-text correction hint; if it fails
  again the **file** raises `MODEL_OUTPUT` (zero rows). Per entry, a structural
  problem is dropped as a skipped line `MODEL_ROW_INVALID` (reason names the
  rule) and the rest of the reply is kept: unknown or duplicate line id, a role
  letter outside `{D,S,A,B,I}`, a role length different from the line's word
  count, a `row` with no `D`, no contiguous `D` run or no `A`, a `row` whose `A`
  run does not contain exactly one money-shaped token or whose `B` run contains
  more than one money-shaped token, a `cont` with `D`/`A`/`B` or no `S` or
  before any row, an `opening`/`closing`/`total` with anything other than
  exactly one money-shaped `A` and `I`'s, or a second `opening`/`closing`/
  `total` (document-level: the first valid one wins, later ones are dropped).
  Content rules: a selected row whose date does not parse is skipped
  (`DATE_UNPARSEABLE`); whose amount does not parse is skipped
  (`AMOUNT_UNPARSEABLE`); whose amount is 0.00 is skipped (`ZERO_AMOUNT`); a
  credit/payment row on a card layout is skipped (`UNSUPPORTED_CREDIT_ROW`); an
  unparseable balance leaves `balance=None` (`balance_check="unverified"`); an
  empty description span is skipped (`UNMATCHED_LINE`, reason "no description
  words between the date and the amount"); opening/closing/total lines with an
  unparseable amount are ignored (no oracle claimed). After resolution, zero
  rows, an undeterminable account type, an undeterminable sign rule or an
  over-cap document raise `MODEL_UNRESOLVED`. The six `MODEL_*` messages
  (Component 1, re-exported in Component 2) and the six skipped-line codes
  (Component 2) are listed there; the digit invariant is absolute and never
  dropped per entry.
- **D6 — Census is app-derived, model-independent and pre-registered; a census
  disagreement is inconclusive, not a failure.** `census_candidates(
  document_lines)` counts lines that contain at least one date-shaped token and
  at least one money-shaped token, excluding only: footer lines matching `page
  X of Y` or `card number`; and lines whose normalised text contains one of the
  summary phrases `opening balance`, `closing balance`, `previous balance`,
  `balance brought forward`, `balance carried forward`, `new balance`,
  `payment due`, `minimum payment`, `statement period`, `amount due`, `total
  purchases`, `total payments`, `total amount`, `total due`, `total for`; a
  bare `total` matches only when `total` is the line's first word and no other
  alphabetic word appears before the first money token (so `Total 1,234.56`
  matches and `TOTAL FITNESS 05/11/2025 20.00` does not). There is **no
  title-area exclusion in the census**: the first three non-empty lines are
  used only as `title_text` for the account/type and currency inference (D2),
  and a title/header line simply is not a candidate unless it carries both a
  date shape and a money token — dropping the title-area clause is what makes
  the predicate agree with the labels (a CIBC title+header line, a Tangerine
  title/header, and `challenge_headerless_card`'s two-line title do not
  swallow their first row). The model's `opening`/`closing`/`total` lines are
  **not** excluded either: a candidate line the model marks as a validation
  line still counts in the census, so the model cannot shrink its own
  denominator and a mis-marked row shows as shortfall. The census is a pure
  function of the document lines (model output is never an input).
  `rows_on_document` for the model path is this count; the shortfall (`max(0,
  rows_on_document − rows)`) flows to the worksheet exactly as it does for
  positional rows. `expected_candidates` keeps its existing meaning (the
  transaction-row count per `docs/statement_corpus.md`; `headerless_ambiguous`
  is 3 — its three row lines — `scanned_empty` is 0), so the geometry
  producers' census and `CENSUS_MISMATCH` are unchanged; the guide gains the
  formula, the vocabulary and the D2 description rule. The existing
  `--validate-corpus` mode gains the census comparison, **appended** to the
  existing `Corpus valid: <corpus_id> — N documents, digest <digest>` line:
  per document `id: app=N expected=M ok|MISMATCH` and a summary `census K/N
  ok`; schema validation still runs first; exit 0 when all match and 2 (the
  existing corpus-error code) otherwise; the `--synthetic` branch gains the
  same comparison. CUJ 2/3 run `--validate-corpus` **before** the model run;
  expected: the 16-document corpus 16/16 ok (labels unchanged — no digest or
  pinned test changes), the challenge corpus 6/6 ok, a text-less PDF `0/0 ok`
  (`read_document_lines` returns `[]`, no error). A disagreement between the
  app census and `expected_candidates` makes the `model` block `inconclusive`
  (pass `null`), not failed; `CENSUS_MISMATCH` is therefore not in the model
  block's forbidden-code gate.
- **D7 — The fingerprint is unchanged; the app-derived description makes it
  profile-stable.** `attach_statement_ids` and its formula
  (`file_key::date::desc[:40]::amount::occurrence`) are **not edited**. Under
  D2 the app derives date, amount and description from the selected source
  words, so two model profiles that select the same row lines and the same
  `D`/`A` words produce the same description and therefore the same id set
  under the existing formula; a profile that selects different `D`/`A` words
  changes `date_part`/`amount_part` and the id (R4), as does a reader change
  that alters a row line's words. There is no `identity_anchor`, no
  `raw_rows_to_import_lines` key and no fingerprint-module edit. The Slice 0
  `PageText`/`SourceSpan` layer is not consumed by this slice: the line model
  returns plain lines (`page`, `text`, `words`); a follow-up may move span
  resolution into the seam. Test: two scripted profiles that select the same
  row lines with different role letters inside the description span yield the
  same id set under the existing formula; non-model ids are byte-for-byte
  unchanged. The matcher's actual reach (unreconciled non-mobile rows only,
  equal amounts, a date within 14 days, merchant similarity ≥ 0.6) is recorded
  in R4; a reconciled-row duplicate is a residual risk and a follow-up if the
  real corpus shows it.
- **D8 — The runtime is a user-supplied local command speaking OpenAI-compatible
  chat completions over loopback, with no proxy, no redirect and a bind-scope
  probe.** The app allocates a free `127.0.0.1` port, substitutes `{host}`
  (`127.0.0.1`), `{port}` and `{weights}` into the configured argv list (no
  shell; the config must contain `{host}`, `{port}` and `{weights}` — a command
  without them is invalid), spawns the child, polls `GET /v1/models` until
  ready, then sends `POST /v1/chat/completions` with `model` = the manifest id,
  `messages`, `temperature: 0`, `max_tokens` = `max_output_tokens`, `stream:
  false` and, when `runtime.json_mode` is true (default), `response_format:
  {"type": "json_object"}`; a runtime that rejects `response_format` with HTTP
  400 is retried once without it and the fallback is recorded (`constrained:
  false`). The transport is `http.client.HTTPConnection("127.0.0.1", port)` —
  stdlib `http.client` has no proxy lookup and no redirect following; `urllib`
  (whose default opener installs a proxy handler and follows redirects) is not
  used. After readiness the parent runs a **bind-scope probe**: it attempts a
  TCP connection to the machine's non-loopback IPv4 address on the allocated
  port; if the connection is **accepted** the runtime is bound beyond loopback
  and is killed with `MODEL_UNAVAILABLE`; a **refused** probe is the pass case.
  The allocation race (another local process taking the port between allocation
  and bind) is accepted and documented: it is in the same trust domain as the
  user-supplied runtime, and no TCP-table/PID/`/proc` walk is built for an
  experiment. The config holds a command, not an endpoint URL, so the app has
  nothing to point elsewhere; a user-supplied runtime can still reach the
  network itself (R10). Verified recipes (documented, not shipped): llama.cpp
  `llama-server` (recommended recipe passes `--no-mmap` — D9), Basalt `serve`,
  Ollama's OpenAI-compatible endpoint. HTTP 400/413 from the runtime is
  `MODEL_UNRESOLVED` (limit or unusable request, status logged); any other
  non-200 or a connect/transport failure is `MODEL_UNAVAILABLE`.
- **D9 — Child lifecycle, kill switch, hard memory ceiling and orphan guard
  (Windows).** The runtime is a small state machine `stopped → starting → ready
  → failed`. The child is spawned lazily on the first file that reaches the
  model step (never at app startup, never for a clean statement or a scanned
  PDF), reused across the files of one worksheet run, and terminated when the
  run ends (`close()` in the thread's `finally`), on app exit (`atexit`), on
  user cancel, on the single request timeout and on a ceiling breach. Any kill
  or transport failure marks the runtime `failed`; the next file starts a fresh
  child on a fresh port; two consecutive start failures disable the model for
  the remainder of the run (D4: later model-needing files raise
  `MODEL_UNAVAILABLE`, no spawn attempted). The **primary orphan guard** is a
  Windows Job Object with `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`, and the same
  Job Object carries `JOB_OBJECT_LIMIT_JOB_MEMORY` (`ProcessMemoryLimit =
  memory_ceiling_mb`) as the **hard ceiling** — with the recommended
  `--no-mmap` recipe the weights are private commit and the job limit covers
  them. A 0.2 s sampler of the child tree's **private commit plus working set**
  records `peak_total_mb`; it is the reported/checked quantity and also kills
  at `memory_ceiling_mb` when the total exceeds it (a secondary guard for
  file-mapped weights that a job commit limit does not count; `peak_commit_mb`
  and `peak_working_set_mb` are reported as components; GPU/VRAM is out of
  scope and not measured). Cancel is polled every 0.2 s; `request_timeout_s =
  300` is the single request timer (no separate document deadline). This
  experiment targets Windows (the product platform); on non-Windows the Job
  Object and the sampler are not available and only `terminate()`/`atexit`
  apply — recorded as a limitation, not a branch suite. Defaults:
  `max_lines=150`, `max_prompt_chars=60000`, `max_output_tokens=4096`,
  `startup_timeout_s=90`, `request_timeout_s=300`, `memory_ceiling_mb=8192`,
  `json_mode=true`; code constants (not config keys): `temperature=0`,
  `rss_interval_s=0.2`, `cancel_poll_s=0.2`. No child is spawned when the
  config is absent or invalid. `CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW` is
  OR'd from `config._NO_WINDOW`; failure detail strings are statement-free.
- **D10 — Weights are user-supplied, hash-verified and outside the repo;
  manifests gate commercial use.** The manifest (JSON) has `id`, `family`,
  `revision`, `quantisation`, `sha256`, `size_bytes`, `license_spdx`,
  `commercial_ok`, `context_tokens` (no prompt version — `PROMPT_VERSION` is a
  code constant recorded in diagnostics and the `model` block).
  `context_tokens` must be at least `max_output_tokens + ceil(max_prompt_chars /
  3)` (≈ 24,096 with the defaults), so a document that passes the line/char
  caps fits the context. Before the first spawn in a process the app hashes the
  weights file (streamed SHA-256; a one-off multi-second read on a ~4.5 GB
  file, cached by path+size+mtime) and checks `commercial_ok is True`, a valid
  64-hex `sha256` matching the file, a matching `size_bytes` when given, and
  readable manifest/weights paths; any failure → `MODEL_UNAVAILABLE` at the
  first file that reaches the model. The app never downloads weights or a
  runtime and never bundles them. The app/repo root is `config.PROJECT_ROOT`,
  defined as `config.APP_ROOT` (one value — the existing frozen-aware root, no
  second `__file__` root); `config.inside_project(path, root=None)` defaults to
  it. An in-repo **config** path disables the model (`load_local_model_config`
  → `None` + log; harness exit 2); an in-repo **weights or manifest** path is a
  verification failure (`MODEL_UNAVAILABLE` at the first model-reaching file;
  harness exit 2). `commercial_ok: false` models (LFM2 below its US$10M
  annual-revenue threshold, Llama/Gemma pending review) can be run in the
  experiment only if the owner edits the manifest and owns the licence decision
  (R17); the recommended set is Apache-2.0 (Qwen 3–4B and 7–8B, Granite 4.0 and
  Mistral 7B fallbacks).
- **D11 — Enablement is configuration-file only for this slice.** A single
  optional file `config.LOCAL_AI_CONFIG_PATH = config.STATE_DIR / "local_ai.json"`
  (`config.STATE_DIR = BASE_DIR / "SystemState"`; `BASE_DIR` is
  `COGNIFINANCE_BASE_DIR` or `~/CogniSuite` by default — outside the repository).
  Absent, `"enabled": false`, unparseable or malformed config → the model is
  disabled, the reason is logged, and the app behaves as today (no message; the
  file takes the `LAYOUT_UNRESOLVED` path if nothing else reads it). A config
  resolving inside `config.PROJECT_ROOT` is refused (treated as invalid). The
  code reads `config.LOCAL_AI_CONFIG_PATH` through the module attribute at call
  time (so tests and the harness can monkeypatch it). There is no UI toggle and
  no environment override in the app; the harness takes `--local-ai-config
  PATH`, and tests pass explicit paths. A settings UI waits for the kill
  criterion (Future Improvements).
- **D12 — A separate challenge corpus is the model's test set; the 16-document
  corpus and the 2b-2 bar are untouched.** `statement_challenge.py` builds
  `cognifinance_statements_challenge_v1`: six synthetic documents, 26 truth
  rows, one document with `expected_outcome: "abstain"` (so the harness derives
  `expected_abstain_docs == 1`; it is not a manifest field), all layouts the
  pre-model chain abstains on (the harness `auto` producer abstains on all
  six): a headerless bank with a balance chain and a dated opening-balance
  summary line; a headerless credit card with a dated "Payment due … Minimum
  payment …" summary line; a bank with unusual headers `When | Narrative | Ref
  | Money | Running` and a reference column; a headerless credit card with
  wrapped descriptions; a headerless CR/DR bank with no balance; and the
  expected-abstain letter. Specs are built through the existing spec/render
  path: the three headerless documents use `header=()` + `row_texts`;
  `challenge_odd_headers` uses a new `_LAYOUTS` entry `odd_headers` with
  columns `when`, `narrative`, `ref`, `money`, `running` at fixed x positions
  and a `column_order` (`LAYOUT_COLUMNS` is derived from `_LAYOUTS`; only
  `_LAYOUTS` is edited), and its header is drawn through that layout. Each
  document's title/header line counts are pinned in the spec: doc 1 three title
  lines plus the dated opening-balance line (excluded by the `opening balance`
  phrase); doc 2 two title lines plus the dated payment-due line (excluded by
  the phrases); doc 3 two title lines, the header, and an opening balance; doc
  4 two title lines; doc 5 two title lines; doc 6 three title lines plus prose.
  `statement_corpus.py` gains the `make_spec`/`bank_truth`/`credit_truth`/
  `render_document`/`write_json` aliases and a `generate_corpus(root, specs,
  corpus_id)` helper; the 16-document corpus bytes, digest and counts do not
  change. The `model` producer is the automatic chain with the model step
  enabled; the `model_only` producer calls `ModelRowSource` directly on every
  document. The challenge run uses `--producer auto,model,model_only` (so
  `value` and `partial_geometry_docs` have one shape on both corpora). The bar
  keeps `build_bar` and `BAR_APPLIES_TO` unchanged and its four-key output for
  the 16-document corpus and a non-synthetic `--corpus`; on the challenge
  corpus `build_report` overrides it to `{applies_to, thresholds, producers: {},
  pass: null, reason: "the challenge corpus is the model decision set"}` (the
  `reason` key is present only when the bar is not applicable; markdown renders
  it). The real-corpus hand-off composition is extended (item 2/19 and
  `docs/statement_corpus.md`): at least one statement from a bank/layout with
  no shipped template (`expected_outcome: "rows"`) and at least one scanned
  statement. `docs/statement_corpus.md` gains the D6 census formula and
  vocabulary, the D2 description rule, the composition line and the real-run
  decision record. There is no `--write-challenge-fixtures` flag;
  `docs/local_model.md` gives the one-line `generate_challenge_corpus(<dir>)`
  recipe. This supersedes the Slice 2 hand-off note
  (`measurement_and_positional_extraction.md:891`) that the model producer
  would be measured on the 16-document corpus and bar: the model has its own
  corpus and criterion; the 16-document bar is unchanged.
- **D13 — The kill criterion is a table evaluated by the harness; the real
  corpus is decisive.** New report block `model`:
  `{"evaluated": bool, "decisive": bool, "corpus_id": str, "model": {id,
  manifest_sha256, prompt_version}, "census": {checked, ok, mismatched},
  "checks": [{check, value, threshold, pass}], "latency": {median_chat_s,
  max_chat_s, budget_s, cold_start_s}, "memory": {peak_total_mb,
  peak_commit_mb, peak_working_set_mb, ceiling_mb, interval_s, gpu_vram: "not
  measured"}, "value": {expected_rows_docs, expected_rows_docs_resolved,
  auto_abstained_expected_rows_docs, model_resolved_docs,
  partial_geometry_docs}, "reported": {silent_wrong_docs, recall, precision,
  balance_mismatches}, "status": "pass"|"fail"|"inconclusive"|
  "not_evaluated", "reason": str|null, "pass": true|false|null}`.
  `evaluated = ("model" in producers and corpus.id != SYNTHETIC_CORPUS_ID)`
  (`evaluated: false` on the 16-document corpus; the producer table still
  reports the regression); `decisive = (_corpus_kind(corpus.root) ==
  "non_synthetic")`; `corpus_id = corpus.id`; `reason` is set on
  `inconclusive`/`not_evaluated` only. The block's census is computed
  independently of outcome over **every** corpus document
  (`census_candidates(read_document_lines(pdf))` against
  `labels.expected_candidates`; `checked` = number of documents); a mismatch →
  `status: "inconclusive"`, `pass: null`, reason "census disagreement —
  reconcile the label or the predicate before the decisive run". A
  non-synthetic run without `auto` → `inconclusive`, reason "auto producer not
  run". A challenge run without `auto` leaves `auto_abstained_expected_rows_docs`,
  `model_resolved_docs` and `partial_geometry_docs` `null` (the expected-rows
  values are still computed). Checks (slugs in `checks[].check`), all required:
  - `silent_wrong_rows` == 0;
  - `row_accuracy` >= 0.95;
  - `abstention_unexpected` == 0; `abstention_ok` == expected_abstain_docs;
    `failed_expected_abstain` == 0 (expected-abstain documents whose failure
    code is a `MODEL_*` other than `MODEL_UNRESOLVED`; computed in the block
    builder from the per-document outcomes — no `summarize_documents` edit);
  - `shortfall`: total over expected-rows documents `<= floor(0.02 × L)` (L =
    label rows over those documents) **and** 0 on every balance-chain document
    (balance-chain documents are identified by the label `oracle ==
    "balance_chain"`; a missed balance-chain row surfaces as a `Needs a check`
    row and a balance mismatch, not `Cannot post`);
  - `cannot_post` rows == 0;
  - `balance_mismatches`: 0 on every balance-chain document (count only —
    `reported.balance_mismatches` is the count over all documents; the
    per-document result carries the count, not the entries);
  - `forbidden_codes`: none of `ORACLE_MISMATCH`, `CURRENCY_MISMATCH`,
    `PARSE_ERROR` (`CENSUS_MISMATCH` is not in this list — D6);
  - `max_chat_s` <= 120 on the challenge corpus; <= 300 on the real corpus for
    a statement up to 100 rows / 3 pages (the single request timeout is 300 s);
  - `cold_start_s` <= 90 (the first model document's `hash_s + startup_s`);
  - `memory`: no `MODEL_MEMORY` kill and `peak_total_mb <= 8192` (max over the
    producer's lifetime; private commit + working set, sampled every 0.2 s,
    including any breach sample);
  - `value`: on the challenge corpus every expected-rows document is resolved
    (5/5); on the real corpus `auto_abstained_expected_rows_docs >= 1` and
    `model_resolved_docs >= 1`, where `auto_abstained_expected_rows_docs = {d :
    expected_outcome == "rows" and auto outcome == "abstained"}`; a zero set is
    `inconclusive` ("corpus has no geometry-abstained readable document") —
    deferred, not failed.
  Reported metrics, not checks: `silent_wrong_docs`, `recall`, `precision`,
  `median_chat_s`, `partial_geometry_docs` (`auto` produced rows with shortfall
  > 0 or `lines_skipped` > 0), and `balance_mismatches` over all documents.
  `census`, `decisive`, `status`, `reason` are metadata. The challenge state
  counts `Ready 12 / Unverified 14 / Cannot post 0` are a challenge-corpus
  expectation only. `decisive` is report metadata, not a check; `pass =
  all(checks)` when evaluated and not inconclusive; `pass: null` otherwise.
  Documents over the 150-line / 60,000-char cap raise `MODEL_UNRESOLVED` before
  any request; in a corpus where such a document is labelled `expected_outcome:
  "rows"` it counts as an unexpected abstention and fails; cap-exceeding
  documents are excluded from the latency expectation only. `schema_version`
  stays 1 and `evaluator` stays `"statement_eval/1"`. On a non-synthetic corpus
  the `bar` block keeps the unchanged 16-document thresholds and is **reported,
  not gated**, for the model decision (`state_counts` is a synthetic-corpus
  expectation). If the real corpus is not available when the experiment runs,
  the challenge run proves feasibility (`decisive: false`, its own `status`),
  the model stays off, and the decision is recorded as deferred, not passed. If
  the real run fails any check, the model is not enabled: it stays off or is
  removed, and the report records the failing check. A failure is a legitimate
  outcome; the strict bar is not softened after seeing the run.
- **D14 — No worksheet, dialog, ledger, run-log or fingerprint change.** Model
  rows are ordinary raw rows converted through `raw_rows_to_import_lines` and
  staged by the unchanged `prepare_worksheet`; their diagnostics use the
  existing keys (`producer`, `statement_type`, `skipped_lines`,
  `balance_mismatches`, `opening_balance`, `closing_balance`, `declared_total`,
  `rows_on_document`, `oracle`) plus model-only extras (`model_id`,
  `prompt_version`, `model_timing`, `model_memory`). Because
  `prepare_worksheet` does not carry diagnostics, `ModelRowSource` keeps
  `last_diagnostics` (the `(rows, diagnostics)` dict of the last parse) and the
  harness reads it after each document; the harness is the only reader. File
  errors surface through the existing per-file error path (one message, zero
  rows, nothing posted). No new dependency, no packaging change, no UI change,
  no schema change, no OFX/QFX change. The only additive edits to existing
  modules are the model step in `AutoRowSource`, the model wiring/activity/
  close in `PdfWorksheetThread`, `config.LOCAL_AI_CONFIG_PATH` /
  `config.PROJECT_ROOT = config.APP_ROOT` / `config.inside_project(path,
  root=None)`, public wrappers in `positional_extract` (including
  `cr_dr_marker` and the three new wrappers added to `__all__`),
  `generate_corpus` + the `odd_headers` `_LAYOUTS` entry in
  `statement_corpus`, and the harness (`model`/`model_only` producers with the
  `--producer` default kept at the geometry set, factory-cached source and
  `try/finally` `getattr(source, "close", None)`, per-document
  `balance_mismatches` count and `lines_skipped`, the `build_report` bar
  override for the challenge corpus, the census comparison appended to
  `--validate-corpus`, `SYNTHETIC_CORPUS_ID` import, and the `model` block
  including its `reason`). `parser_integration.py`, `import_rules.py` and
  `attach_statement_ids` are not edited.
- **D15 — Privacy and locality, within what the app controls.** Statement text
  is sent only to the loopback child the app spawned; there is no endpoint URL
  in the config, no download, no telemetry, and the app's own code makes no
  other network request (the transport is `http.client` to `127.0.0.1`, with no
  proxy lookup and no redirect; the bind-scope probe confirms the child is not
  listening beyond loopback). What the user-supplied runtime does with the
  prompt — including any log file it writes or any socket it opens itself — is
  the owner's trust decision, as the party who supplies the runtime
  (documented in `docs/local_model.md`, R10). The prompt and reply are not
  logged or persisted; failure detail strings contain ids, codes, counts and
  HTTP statuses only — never prompt text, reply text, statement words or HTTP
  bodies; child stdout/stderr go to `DEVNULL`; the harness privacy rules are
  unchanged (real corpus and its reports outside the repository; a `synthetic:
  false` document inside the repo is refused). The `model` block records the
  model id, manifest SHA-256, prompt version, timings, memory and counts —
  never statement text. The corpus, weights and runtime stay on the machine.
- **D16 — Model-eligible documents: text-layer bank and credit-card statements
  only.** OFX/QFX never enter this path; invoices, receipts and projections are
  out of scope; image-only PDFs stay `NO_TEXT_LAYER`; one model per run from
  the config; no per-file model selection; `ModelRowSource` is the only model
  entry point in the app and the harness uses the same class.
- **D17 — Progress and cancel are the existing surfaces.** When the model step
  is reached the thread emits stage messages on the existing progress signal:
  `Checking local model…` in `ModelRowSource.parse` before the first start,
  `Loading local model…` in `ModelRuntime.start()` (only when a start is
  needed), and `Reading <file> with the local model…` in `extract_with_model`
  for the single request; the percentage is the thread's current per-file
  fraction (frozen during a model read). Cancel (the existing button) is polled
  every 0.2 s, kills the child within ~0.3 s (0.2 s poll plus the kill), and
  raises `MODEL_CANCELLED` for the in-flight file; the worksheet marks the run
  cancelled and stops. Closing the dialog or app after a run kills any
  remaining child via `close()`/`atexit`; a parent crash is covered by the Job
  Object (D9). The dialog stays the existing window-modal one — an accepted
  experiment limitation (R20) capped by the single request timeout (300 s) and
  the kill switch. No new dialog, no new screen.

## Critical User Journeys

- **CUJ 1 — Enable the model (owner, config file).** The owner writes
  `STATE_DIR/local_ai.json` (`~/CogniSuite/SystemState/local_ai.json` by
  default, outside the repo), places the user-supplied runtime, weights and
  manifest outside the repo, and starts the app. Nothing is spawned at startup;
  a clean CIBC/Tangerine import still takes the deterministic path and the model
  child is never started. Success: a headerless statement is read by the model
  and staged.
- **CUJ 2 — Harness on the challenge corpus (fake and real runtime).**
  `python statement_eval.py --synthetic-challenge --validate-corpus` (the
  census comparison is appended to the existing `Corpus valid:` line; expected
  6/6 ok, exit 0), then `python statement_eval.py --synthetic-challenge
  --producer auto,model,model_only --local-ai-config <cfg> --md <tmp>/report.md
  --json <tmp>/report.json`. Fake runtime: `model` block `evaluated: true`,
  `decisive: false`, `status: "pass"`, `pass: true`, `census: {checked: 6,
  ok: 6, mismatched: 0}`, `value: {expected_rows_docs: 5,
  expected_rows_docs_resolved: 5, auto_abstained_expected_rows_docs: 5,
  model_resolved_docs: 5, partial_geometry_docs: 0}`, `bar.pass: null` with
  reason `"the challenge corpus is the model decision set"`; the `model_only`
  row appears beside `model` and `auto`. Real runtime: the same report with the
  real model id, latency, cold start and `peak_total_mb`; `pass` is the
  feasibility result.
- **CUJ 3 — Real corpus (decisive).** Owner labels ≥20 real statements per
  `docs/statement_corpus.md` (outside the repo; at least one statement from a
  bank/layout with no shipped template, `expected_outcome: "rows"`, and at
  least one scanned statement), then runs: `--validate-corpus --corpus <dir>`
  (schema + census pre-screen; exit 2 on a census disagreement); `--corpus
  <dir> --producer auto` (pre-screen: confirms the set of geometry-abstained
  readable documents and records `partial_geometry_docs`); then `--corpus <dir>
  --producer deterministic,template,positional,auto,model,model_only
  --local-ai-config <cfg> --md/--json <outside paths>`. The `bar` block reports
  the geometry producers with the unchanged 16-document thresholds (reported,
  not gated, for the model decision; `state_counts` is a synthetic-corpus
  expectation); the `model` block has `decisive: true` and the kill-criterion
  result; the decision is recorded in `docs/local_model.md` and
  `docs/statement_corpus.md`.
- **CUJ 4 — Import a headerless/odd-layout statement with the model enabled.**
  Auto Detect (or the chosen bank) → deterministic, template and positional
  yield nothing → model step → rows staged with the producer `model`; `Ready`
  only where a balance chain verifies, `Unverified` otherwise; census and
  coverage messages as today; review → post → run log.
- **CUJ 5 — Clean statement with the model enabled.** Clean CIBC / clean
  Tangerine / template-covered generic: the model child is never spawned; rows,
  states, coverage and ids are identical to the `auto` producer without a model.
- **CUJ 6 — Model configured but unavailable.** Runtime command missing, child
  fails to start, weights missing, SHA-256 mismatch, manifest `commercial_ok`
  not true, in-repo weights/manifest, or a runtime bound beyond loopback → at
  the first file that reaches the model: one `MODEL_UNAVAILABLE` file error,
  zero rows, nothing posted; other files in the same run still import through
  their normal producers; a later model-needing file after two start failures
  also gets `MODEL_UNAVAILABLE` (D4).
- **CUJ 7 — Cancel / kill switch.** During `Reading <file> with the local
  model…` the user clicks Cancel: the child process tree is killed within
  ~0.3 s (0.2 s poll plus the kill), the in-flight file gets `MODEL_CANCELLED`,
  the run stops, no rows from that file are staged or posted, and no child
  survives. App close with a live child: killed; app crash: the Job Object
  kills the child.
- **CUJ 8 — Timeout, memory ceiling, and the next file.** A runtime that hangs
  past `request_timeout_s` is killed → `MODEL_TIMEOUT`; a runtime whose tree
  exceeds `memory_ceiling_mb` is stopped by the Job Object limit / the 0.2 s
  sampler → `MODEL_MEMORY`; one message, zero rows; the app stays usable and
  the **next file** starts a fresh child on a fresh port (the runtime state
  machine, D9); two consecutive start failures disable the model for the rest
  of the run, and later model-needing files get `MODEL_UNAVAILABLE`.
- **CUJ 9 — Scanned PDF with the model enabled.** `NO_TEXT_LAYER`; the model is
  never called (no child, no request).
- **CUJ 10 — Mixed run.** Headerless bank (model), clean CIBC (deterministic),
  scanned (NO_TEXT_LAYER), headerless card (model), template generic (template):
  one worksheet, per-file producers, one posting path, per-file states and
  messages.
- **CUJ 11 — Re-import with the model.** The same PDF again: same ids →
  `Already imported`, nothing re-posted. The same file under a different model
  profile that selects the same row lines and the same `D`/`A` words: identical
  id set under the unchanged fingerprint formula (D7); a profile that selects
  different `D`/`A` words can change an id (R4).
- **CUJ 12 — Regression on the 16-document corpus.** `--synthetic --producer
  deterministic,template,positional,auto,model --local-ai-config <cfg>`: every
  document `auto` resolves yields identical rows under `model`; `scanned_empty`
  abstains; `headerless_ambiguous` is reported (abstain or model rows; not
  gated); the `bar` block for template/positional/auto is unchanged and
  `pass: true`; `model` block `evaluated: false`; the deterministic baseline
  unchanged.
