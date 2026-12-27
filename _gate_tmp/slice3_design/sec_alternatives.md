## Alternatives Considered

| Alternative | Verdict |
|---|---|
| **A. Model fills a closed schema with values** (dates, amounts, descriptions as text) | Rejected. Model-emitted `"1,234.56"` is model-produced money; every later check verifies a number the model typed; descriptions would enter identity (brief lens 3). Selection of source words is the safe shape. |
| **B. Numeric row ids or character offsets in the reply** | Rejected. A digit anywhere in the reply contradicts the testable "no digit" invariant; character offsets are also brittle to whitespace/jitter. Base-26 letter line ids plus a per-word role string avoid both, and keep the id space small (150 lines cap). |
| **C. Model writes or cleans the description, or chooses its extent** | Rejected. Identity, merchant identity and the 40-character fingerprint would depend on model text or on the model's per-word boundary convention; the description is app-derived from the selected date/amount words (D2), and continuation lines are the only description choice the model makes. |
| **D. Model as the first producer, ahead of the deterministic parsers/templates** | Rejected for this slice. Clean layouts stay deterministic and fast (seconds, no child); the model is the fallback for layouts the pre-model chain cannot resolve (D4). The `model_only` producer measures the head-to-head question — is the model a workable general path? — without changing the app chain. |
| **E. Harness-only model, no app wiring** | Rejected. The experiment must measure the path that would ship: the same `ModelRowSource`, `AutoRowSource` step, `PdfWorksheetThread`, `prepare_worksheet` and posting path. The fake runtime makes that testable without weights. |
| **F. Endpoint URL to a user-started daemon (Ollama service, LM Studio, a hand-started server)** | Rejected. The app would not own the process, so it could not enforce the kill switch, memory ceiling, lazy start or no-startup cost (brief lines 88–89, 274). The config holds a command, not a URL, so the app cannot be pointed off the machine. |
| **G. Bundle an inference runtime in the app** (`llama-cpp-python` wheel, sidecar exe in the installer) | Rejected for this slice. No cp314 wheel is verified; packaging and licences are unproven; the base install must stay model-free. The runtime is user-supplied; a sidecar/optional requirements file is Future Improvements after the kill criterion. |
| **H. In-app weight download** (pinned URL + SHA, the CogniCapture pattern) | Rejected for this slice. The app downloads nothing and originates no request except to the loopback child it spawned (G7); user-supplied weights and a manifest; the app verifies the hash and `commercial_ok`. A downloader is a later, separate change. |
| **I. Model chooses account type, currency, sign or category** | Rejected. Account type, sign rule and currency are inferred by the app's deterministic rules from roles and title text; categories stay with the ledger rules (which only see source description text). The model selects; it does not classify money. |
| **J. Two-amount-column layouts (debit / credit columns)** | Out of scope for the experiment. The role string cannot distinguish a debit column from a credit column without extra roles the app would have to trust for sign; the brief's three sign rules stay. Future Improvement. |
| **K. OCR for scanned statements in the same slice** | Rejected. OCR is another runtime/dependency and a different failure mode; `NO_TEXT_LAYER` stays the answer for image-only PDFs. |
| **L. Phone extraction, desktop validation** (CogniCapture pattern) | Deferred, not rejected. The brief calls it the likely smart path; it avoids the desktop runtime, installer growth and hardware support contract. The desktop experiment comes first so the two can be compared with the same corpus and bar. Future Improvements. |
| **M. Benchmark the model on the 16-document corpus only** | Rejected. The pre-model chain already resolves that corpus (397/397); the model has almost nothing to add and the 2b-2 bar would be re-litigated. The challenge corpus is the model's set; the real corpus decides; `model_only` reports the common-layout comparison. |
| **N. Real corpus only, no synthetic challenge corpus** | Rejected for the plumbing stage. The real corpus is pending (the Slice 2 hand-off); the challenge corpus gives deterministic regression, the fake-runtime pass and the criterion arithmetic while real statements are unavailable. It never decides the kill criterion. |
| **O. Put the model in the 2b-2 bar's `applies_to`** | Rejected. The bar is the geometry corpus' contract; the model has its own criterion and corpus. Keeping `BAR_APPLIES_TO` unchanged protects the 2b-2 evidence; the bar is evaluated only on the 16-document corpus and a non-synthetic `--corpus`, so on the challenge corpus it reports `pass: null` with a reason. |
| **P. Model reports row counts / a census of its own** | Rejected. A model-reported census would verify the model against itself. The census is app-derived from the document and model-independent (D6), pre-registered in the label guide and checked by `--validate-corpus`; the model's misses show as shortfall and the model cannot shrink its own denominator. |
| **Q. New anchor-based fingerprint for model rows** (content hash `p{page}h{hash12}`) | Rejected as YAGNI once the description is app-derived (D2). The app derives date, amount and description from selected source words, so the existing formula already yields the same id set for two profiles that select the same row lines; the anchor added a second identity form, a branch in the pinned `attach_statement_ids` path and four tests for no extra stability. The existing formula is kept unchanged (D7); a profile that selects different `D`/`A` words changes the id under either scheme (R4). |
| **R. Default date order DMY without an inference or hint** | Rejected. `05/11/2025` would silently misparse; the app infers order from unambiguous dates, uses the hint only when the document is ambiguous, ignores a contradicted hint, and pins the per-order format tuples (D3). |
| **S. One prompt that asks the model for values, then validates** | Rejected — same as A; validation cannot make model-authored digits safe for identity or for "the app parses every digit". |
| **T. Monitor only the direct child's RSS** | Rejected. A runtime that spawns workers (or a wrapper that re-execs) would hide memory; the Windows Job Object memory limit is the hard primary ceiling, the 0.2 s sampler of the tree's private commit plus working set reports `peak_total_mb` and is the secondary guard for file-mapped weights, and an unmeasurable tree makes the model unavailable. VRAM is out of scope and recorded as such. |
| **U. Extend the 16-document `--synthetic` corpus with challenge docs** | Rejected. It would change the 16-document counts, digest and bar evidence; a separate corpus id (`--synthetic-challenge`) keeps both stable. |
| **V. Let the model choose the `total`/opening/closing amounts as digits** | Rejected — same digit invariant; those lines are selected with `A` roles on source words and parsed by the app. |
| **W. A block protocol** (chunked requests, block-local letters, offset merge) | Rejected for this experiment. Blocks existed only for the 500-row / 15-page stress document, which is outside the experiment (the criterion decides on statements up to 100 rows / 3 pages; the challenge documents are ≤ 10 lines). One request per document under hard caps (150 lines / 60,000 chars; over-cap abstains `MODEL_UNRESOLVED`) removes block lettering, offset merge, cross-block continuation state, per-block retries and the per-block-vs-document deadline question. Chunking large statements is a Future Improvement. |
| **X. `urllib.request` to the loopback endpoint** | Rejected. `urlopen` installs a proxy handler (WinINET/registry proxies on Windows) and follows redirects, so the prompt could reach a proxy or a redirect target. `http.client` to `127.0.0.1` has neither, and the bind-scope probe confirms the child is not listening beyond loopback (D8). |
| **Y. All-or-nothing reply validation for the whole reply** | Rejected. The digit invariant and unparseable JSON stay whole-file (after one retry), but a single bad role string or id must cost that entry, not the file; entries are dropped as `MODEL_ROW_INVALID` and the shortfall/census makes the loss visible. |
| **Z. Trust the runtime's own `--host`/port** | Rejected. The child is user-supplied and may default to `0.0.0.0` or a wrapper may drop the flag; after readiness a stdlib bind-scope probe connects to the machine's non-loopback IPv4 address on the allocated port and expects refusal, else kills with `MODEL_UNAVAILABLE` (D8). A Win32 TCP-table / `/proc` owning-PID walk was rejected as disproportionate: the residual port-allocation race is in the same trust domain as the user-supplied runtime and is documented (R10). |

## Non-Functional Requirements

- **Startup and idle cost.** No child process, no weights read and no model
  call at app startup or while idle; with no model config the only extra cost
  is one small config-file read when the worksheet thread is constructed.
- **Latency.** The model step runs only for files the pre-model chain cannot
  resolve; it runs in the existing background thread with the existing Cancel
  and stage messages; the single request timeout is 300 s; budgets per D13
  (chat time: ≤ 120 s challenge, ≤ 300 s real for a statement up to 100 rows /
  3 pages; cold start ≤ 90 s separately; measured on the dev machine; the
  16 GB iGPU floor is recorded as a support limit, not tested; statements over
  the 150-line / 60,000-char cap abstain `MODEL_UNRESOLVED`).
- **Memory.** A hard memory ceiling of 8192 MB enforced through the Windows Job
  Object's job-memory limit (recommended `--no-mmap` recipe puts the weights in
  private commit so the limit covers them), with a 0.2 s sampler of the child
  tree's private commit plus working set reporting the single checked quantity
  `peak_total_mb` and killing at the ceiling as a secondary guard for
  file-mapped weights; a breach yields `MODEL_MEMORY`, zero rows, nothing
  posted; GPU/VRAM is out of scope and recorded as not measured.
- **Reliability.** No partial row set is ever treated as a clean read (zero
  rows from a failed file; a dropped entry shows as shortfall/census shortfall);
  one message per `MODEL_*` code; failures are per-file (other files continue);
  a dead runtime is restarted for the next file and disabled after two
  consecutive start failures (later model-needing files get
  `MODEL_UNAVAILABLE`); no orphan child (Windows Job Object kill-on-close;
  `finally`, `atexit` and tree kill as secondary guards); the app is fully
  functional with the model absent, disabled, broken or killed.
- **Security and privacy.** The app sends the prompt only to the loopback child
  it spawned: `http.client` to `127.0.0.1`, no proxy lookup, no redirect, no
  endpoint URL in the config, no download or telemetry, and the bind-scope
  probe confirms the child is not listening beyond loopback; weights
  hash-verified; manifest `commercial_ok` required; config/weights/manifest
  outside the repo; prompt and reply not logged or persisted; failure details
  statement-free; child output discarded; reports/corpus privacy rules
  unchanged; the runtime binary's own logging/network behaviour is the owner's
  trust decision, as the party who supplies the runtime (R10); statement text
  is untrusted input — the reply is validated to letters/ids/roles only and the
  app never interprets model text as a value, instruction or command.
- **Dependencies and packaging.** No new Python dependency; no weights or
  runtime in the repo or the bundle; stdlib only in the model modules
  (`subprocess`, `http.client`, `socket`, `threading`, `hashlib`, `json`,
  `ctypes`, `atexit`); Qt-free; no packaging/spec change; `verify_dist` not
  affected.
- **Compatibility.** Windows (the product platform) is the supported
  experiment platform: Job Object, bind-scope probe and sampler are Windows
  APIs. On non-Windows only `terminate()`/`atexit` apply; recorded as a
  limitation, not a branch suite. Python 3.14 production venv; the runtime
  binary is the user's, not the app's.
- **Determinism.** Fake-runtime tests are deterministic; `temperature: 0` and
  `stream: false`, but a real runtime can still be non-deterministic across
  threads/offload; the existing fingerprint formula over app-derived values is
  stable for the same row lines; the experiment records one real run per model
  and notes repeatability.
- **Observability.** `producer: "model"`, `model_id`, `prompt_version` in
  diagnostics; `model_timing` and `model_memory`; debug logs without statement
  text; `model` block in report JSON/MD.
- **Maintainability.** One contract module (`model_extract.py`), one runtime
  module (`model_runtime.py`), a versioned prompt (`PROMPT_VERSION`), a
  deterministic challenge corpus, a scripted fake runtime, and additive edits
  to existing modules only (no positional-engine refactor, no fingerprint
  edit).
- **No UI regression.** No new screen; existing messages, states, coverage
  strings and the single posting path are unchanged; the only new visible
  strings are the stage messages and the six `MODEL_*` messages.

## Risks and Limits

- **R1 — Real model accuracy is unknown until measured.** A 3–8B model may
  mis-select words, dates or signs on real statements. Mitigation: selection
  only; app parses; balance/total oracle flags mismatches; `silent_wrong_rows
  == 0` is part of the kill criterion; the model is kept off if it fails.
- **R2 — The real corpus is not available yet (the Slice 2 hand-off).** Without
  it the decisive run cannot happen. Mitigation: the challenge run is
  feasibility only (`decisive: false`); the model stays off; the decision is
  recorded as deferred; the harness and criterion are ready for the real run.
- **R3 — Latency on the 16 GB iGPU floor.** A 3–8B model on an iGPU can exceed
  the budget; the dev machine (RTX 5060 4 GB + 31 GB RAM) is not the floor; the
  experiment's decisive documents are up to 100 rows / 3 pages (over the
  150-line cap abstains). Mitigation: background thread + Cancel; budgets per
  D13; the 3–4B speed floor measured first; the floor is recorded as a support
  limit; a failed latency budget is a legitimate kill result.
- **R4 — Cross-producer, across-profile and reader-change id differences.** A
  file previously imported under a non-model producer and later under the
  model has different ids; a profile that selects different `D`/`A` words, or a
  reader change that alters a row line's words, changes the id; a reconciled
  row has no duplicate protection (the matcher only sees unreconciled
  non-mobile rows, equal amounts, a date within 14 days and merchant similarity
  ≥ 0.6). Mitigation: the unchanged formula over app-derived values is stable
  for the same row lines across profiles; re-import through the same producer
  is caught by `_imported_id_exists`; `Possible match` is the safety net for
  unreconciled rows; a reconciled-row duplicate is a residual risk with a
  follow-up card if the real corpus shows it.
- **R5 — Model mis-signs a row** (credit-card charges vs payments, CR/DR,
  balance chain). Mitigation: app-side sign rules only; a CR/DR-shaped word
  adjacent to the amount token is part of the amount text regardless of the
  model's role letter; credit/payment rows on cards are never posted
  (`UNSUPPORTED_CREDIT_ROW`); balance-chain mismatch flags; `silent_wrong_rows
  == 0`; `Cannot post == 0`; `balance_mismatches == 0`.
- **R6 — Ambiguous numeric dates** (`05/11/2025`). Mitigation: order inferred
  from unambiguous dates; per-order format tuples with the slashed defaults
  removed from the fallback; hint used only when the document is ambiguous and
  ignored when contradicted; dotted dates count as dmy evidence; wrong dates
  are silent-wrong and fail the criterion.
- **R7 — Currency inference from title text** (a USD statement with only `$`
  infers CAD, same as positional). Mitigation: explicit markers in the
  challenge docs; the real corpus must carry markers or a template; a mismatch
  is flagged (`CURRENCY_MISMATCH`) and fails the criterion; documented
  limitation.
- **R8 — Multi-line rows where the amount is on a separate line.** The contract
  lets continuation lines carry description words only. Mitigation: scope
  stated; such rows surface as shortfall/skipped rows (recall drop), not as
  silent-wrong; Future Improvement.
- **R9 — Two-amount-column (debit/credit) layouts.** Not supported (Alternative
  J). Mitigation: excluded from the challenge corpus; real-corpus misses are
  safe (shortfall/skip); Future Improvement.
- **R10 — Supply chain and trust for the runtime and weights.** Both are
  user-supplied and outside the package audit; the manifest hash covers the
  weights, not the runtime binary; the runtime can log the prompt or open its
  own sockets. Mitigation: no download, no bundling; `http.client` to
  `127.0.0.1` with no proxy/redirect and a bind-scope probe so the app's own
  request cannot leave the machine and the child is not listening beyond
  loopback; the port-allocation race (another local process taking the port
  between allocation and bind) is accepted and documented as in the same trust
  domain as the runtime; user trust documented in `docs/local_model.md` and
  here; `commercial_ok` gate; the kill switch, Job Object memory limit and
  kill-on-close limit the runtime's footprint; the app makes no other network
  request.
- **R11 — Memory under-measurement.** A Job Object commit limit does not count
  file-mapped weights, so the recommended recipe passes `--no-mmap`; the 0.2 s
  sampler reports `peak_total_mb` (commit + working set) and kills at the
  ceiling as the secondary guard for mapped weights; a spike between samples
  can be missed by the sampler (the Job Object limit is the hard guard); GPU
  VRAM is out of scope and recorded as not measured; a runtime that detaches
  from its tree can hide memory (residual). Mitigation: the enforced Job Object
  limit, the tree-sum sampler from spawn to close, an unmeasurable tree →
  unavailable, the peak includes any breach sample, the peak is reported.
- **R12 — Orphan child after a crash.** `finally`/`atexit` do not run on a
  crash or Task Manager kill. Mitigation: Windows Job Object with
  `KILL_ON_JOB_CLOSE` (the child tree is assigned at spawn) is the primary
  guard; `finally`/`atexit`/tree kill remain secondary; a parent-kill test
  asserts the child dies; non-Windows has no such guard (limitation).
- **R13 — Prompt injection from statement text.** A malicious PDF could try to
  instruct the model. Mitigation: the reply is validated to letters/ids/roles
  only (any digit or unknown structure rejected); the app never interprets
  model text as a value or command; the structural guarantee is only that
  digits are source characters — a wrong but parseable word selection on a
  no-oracle document is a silently wrong `Unverified` row, which
  `silent_wrong_rows == 0` measures and `Unverified` + review mitigate; no tool
  channel exists.
- **R14 — Context and output limits.** `context_tokens` is validated at
  manifest load to be at least `max_output_tokens + ceil(max_prompt_chars / 3)`
  (≈ 24,096 with defaults); a document over `max_lines` (150) or
  `max_prompt_chars` (60,000) abstains `MODEL_UNRESOLVED` before sending; HTTP
  400/413 from the runtime is `MODEL_UNRESOLVED` (limit), not
  `MODEL_UNAVAILABLE`; `max_output_tokens` 4096 covers the capped document.
  Statements over the cap are outside the experiment (Future Improvements:
  chunking).
- **R15 — Fake-runtime confidence.** Passing fake tests proves plumbing, not
  accuracy. Mitigation: three separate evidence lines on the card (fake-runtime
  tests; challenge run; real-corpus run); no enablement claim without the real
  run; `decisive` flag; `pass: null` when not evaluated.
- **R16 — Challenge corpus overfits to the prompt/layouts we designed; census
  and description rules are pre-registered.** Mitigation: the real corpus is
  decisive; the challenge run is feasibility only; `--validate-corpus`
  reconciles the app census with the labels before the decisive run (a
  disagreement is `inconclusive`); the description rule is the same in the app
  and the label guide.
- **R17 — `commercial_ok` is self-asserted.** The owner edits the manifest and
  owns the licence decision; the app cannot verify licences. Mitigation: the
  recommended set is Apache-2.0; the field is required and checked; documented
  in `docs/local_model.md`; LFM2/Llama/Gemma require the owner's explicit
  manifest override and licence decision.
- **R18 — Real-model non-determinism.** Even at temperature 0, output can vary
  across runs; a second run may pick different rows. Mitigation: ids derive
  from app-parsed values; the experiment records one run per model and notes
  the variability; repeat-runs are a Future Improvement; the criterion is
  applied to the recorded run.
- **R19 — Config drift on a developer machine.** A forgotten `local_ai.json` in
  `STATE_DIR` would enable the model for every import. Mitigation: config-only
  enablement is explicit and outside the repo; the stage messages and
  `producer: "model"` make it visible; tests isolate config paths; the model
  stays the last step, so clean statements never reach it.
- **R20 — The window-modal dialog is blocked for a model read.** The existing
  `QProgressDialog` is window-modal; a read can take up to the 300 s request
  timeout. Mitigation: stage messages and a frozen percentage, Cancel kills the
  child within ~0.3 s, the timeout caps the wait, the wall clock is recorded; a
  modeless dialog or elapsed-time display is a Future Improvement.
- **R21 — Partial geometry reads are outside the experiment.** A layout the
  pre-model chain reads only partially never reaches the model in the app.
  Mitigation: stated in D4/Non-Goals; reported as `partial_geometry_docs`; the
  `model_only` producer shows what the model would do on those documents, so a
  follow-up can decide whether to admit the model on incomplete reads.

## Additional Resources

- **Brief:** `concepts_brief_local_ai.md` — Slice 3 at lines 260–261;
  non-negotiables at 264–274; identity at 36–42; model-produced money at 44–49;
  lens 5 at 60–66; lens 8 at 83–89; lens 9 at 91–99; lens 10 at 101–107; the
  product correction at 121–138; hardware and candidates at 201–217; latency
  open question at 247; staging at 252–275; open questions at 276–285.
- **Prior slices:** Slice 0 seam (`row_source.py`: `RowSource`, `PageText`,
  `SourceSpan`, `DeterministicRowSource`, `ModelRowSource`,
  `build_row_source`); Slice 1 worksheet
  (`docs/designs/prewrite_import_worksheet.md`); Slice 2 design
  (`docs/designs/measurement_and_positional_extraction.md`) and corpus guide
  (`docs/statement_corpus.md`).
- **Existing code the plan reuses:** `positional_extract.py` (`read_text_sample`,
  `cluster_lines`, `parse_date`, `parse_amount`, `_parse_amount_with_marker`,
  `infer_account_type`, `infer_sign_rule`, `infer_currency`, `_MONEY_TOKEN_RE`,
  `AutoRowSource`, `LAYOUT_UNRESOLVED_MESSAGE`, `NO_TEXT_LAYER_MESSAGE`);
  `find_date_shapes` from `statement_templates`; `parser_integration.
  raw_rows_to_import_lines`, `UnsupportedStatementError`; `worksheet.
  prepare_worksheet`, `_coverage_state`, `post_worksheet_rows`; `import_rules.
  attach_statement_ids` (unchanged); `pdf_import` threads; `statement_corpus`
  schema/generator; `statement_eval` metrics, bar, `_corpus_kind`, `--validate-
  corpus` and report; `config.STATE_DIR`, `APP_ROOT` and `_NO_WINDOW`.
- **Reference (architectural lessons only, not reuse):**
  `C:\Users\Jeremy\Project\CogniCapture` — `eval_receipts.py` (row-selection
  benchmark, roles, ranked candidates), `ModelManifest.kt` (id, revision,
  quantisation, SHA-256, licence, `commercial_ok`), `LlmRuntime.kt` (tiny
  runtime seam), `ModelManager.kt` (pinned downloads — not adopted here).
- **Runtimes available on the dev machine (for the experiment):**
  `llama.cpp` `llama-server` (recommended; OpenAI-compatible `/v1/models`,
  `/v1/chat/completions`, `--host`, `--port`, `-m`, `-c`, `--no-mmap`);
  Basalt `serve` (`C:\Users\Jeremy\AI\Basalt\bin\basalt.exe`, OpenAI/Anthropic
  HTTP, `--host`, `--port`); Ollama 0.40 (OpenAI-compatible endpoint; not
  app-spawned here).
- **Weights for the real run (owner decision, 2026-12-26):** both Qwen sizes,
  Apache-2.0 — Qwen3.5-4B Q4_K_M first (speed floor; fits the 4 GB GPU), then
  Qwen2.5-7B-Instruct Q4_K_M (7–8B target); same prompt and criterion; manifest
  per artifact; weights and runtime supplied by the owner, outside the repo.
- **Hardware:** dev machine — RTX 5060 Laptop GPU 4 GB VRAM, Intel iGPU, 31.4 GB
  RAM; supported floor per brief — 16 GB RAM with integrated graphics (recorded
  as a limit, not tested here).

## Future Improvements

- Settings UI for the local model (enable toggle, weights/runtime picker,
  memory/timeout fields, status) after the real-corpus pass.
- In-app weight download with pinned URL + SHA-256 and progress, like
  CogniCapture; a model manager.
- Packaging: optional sidecar / separate requirements file, installer
  integration, supply-chain audit coverage for runtime and weights.
- Phone extraction path: measure the same corpus with the shipped mobile model
  and compare with the desktop experiment before committing to either.
- Chunking large statements (beyond the 150-line cap) — the block protocol
  considered and deferred for this experiment; a content anchor or span-based
  identity if the existing formula proves unstable on real documents; the
  Slice 0 `PageText`/`SourceSpan` layer moved into the seam.
- Admit the model on partial geometry reads (rows > 0 with shortfall) once
  `model_only` shows it is strictly better there; two-amount-column layouts
  (debit/credit roles or header verification); multi-line rows with the amount
  on a separate line; headerless statements with no title; OCR for scanned
  documents.
- Unify the sign/balance loop between `model_extract` and `positional_extract`
  once the model ships; a GBNF grammar / constrained-decoding schema where the
  runtime supports it; a VRAM-aware memory budget; POSIX process guards if the
  experiment ever runs there.
- Tune prompts / try Granite-4.0-H-Tiny and Mistral 7B once the Qwen run gives
  a baseline; a 7–8B target vs 3–4B floor comparison on real documents.
- Repeat-run stability measurement (N runs per model) and per-model latency
  distribution.
- Model-assisted account-type or currency classification, verified by
  deterministic evidence; model-assisted description cleanup only if identity
  stays anchored and tested.
- More challenge documents and adversarial PDFs (prompt-injection fixtures,
  very wide/narrow columns, rotated text, two-column pages).
- Re-evaluate the chain order if the model turns out stronger than the
  pre-model chain on some layouts — evidence first.
- Modeless import progress or an elapsed-time indicator for long model reads
  (R20).
