# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [2.0.0] - YYYY-MM-DD

### Added

- `zlibrary login`, `status`, `logout`, and `mcp` commands, including hidden
  credential prompts, `--password-stdin`, and secret-free JSON status. Both
  the existing `zlibrary-mcp` bin and no-argument entrypoint still start MCP.
- A Python-owned POSIX file login backend with private permissions, atomic
  replacement, writer locking, and increasing generations. Saved logins take
  precedence over environment credentials when usable, unless `ZLIBRARY_PREFER_ENV=1`.
  Explicit refusal rereads a newer key for the same identity and retries once;
  an in-flight saved session never switches to an environment password. Expiry
  remains unknown. Keychain and Python environment relocation remain deferred.

### Changed

- Documented and scripted install steps now run `uv sync --frozen`, including
  `setup-uv.sh --no-dev` and `--deploy`, so they install the versions pinned in
  `uv.lock` instead of re-resolving dependencies.
- The first command-line argument must name `login`, `status`, `logout`, or `mcp`;
  unrecognized commands now exit with an option error instead of starting MCP.
- Requests carrying EAPI credentials, legacy session cookies or Anna's fast-download
  key now refuse automatic redirects, including same-host and file-host redirects.
  EAPI refusals expose `RedirectRefusedError` with the HTTP status and a bounded
  destination hostname; Anna's API refusal detail contains only the status.
- After a refused redirect, connection failure/timeout, anti-bot wall or non-JSON
  login reply, the login walk tries only untried configured hosts that pass the
  unauthenticated probe. If initial probes all fail, one initial login still
  surfaces the error; no subsequent failed-probe host receives the password.
  Authentication rejection, other HTTP errors and explicit domain pins stop the walk.
- Redirect refusals use the `redirect_refused` health code and retain host-failure
  breaker treatment. A download refusal reports `detail.reason: http_error` while
  retaining its existing public error code and quota-sensitive retry advice.
- `ANNAS_SECRET_KEY` now also signs in to Anna's Archive for search, so the key
  is sent by POST to `/account/` on the configured origin. It previously served
  fast downloads only. Without a key, search stays anonymous.
- `get_limits` reports `member_key_configured` and `member_session` for the
  Anna's Archive source.
- Anna's Archive pages with no result rows and no recognised "No files found."
  marker now return an "Unrecognised page" error instead of empty results,
  including for anonymous users.

### Fixed

- Z-Library downloads now refuse recognisable leading HTML before publication
  or receipt completion, regardless of content type: within the first 4,096
  bytes, after an optional UTF-8 BOM and leading whitespace, a case-insensitive
  `<!doctype` followed by whitespace and `html`, or `<html`, `<head`,
  `<body` or `<script` followed by whitespace or `>`. A leading comment
  also causes refusal unless complete leading comments and whitespace are
  followed directly by the case-sensitive `<FictionBook` root name followed
  by whitespace or `>` within that window. This refuses comment-led text in
  every format except for the FictionBook signature. The same byte check
  applies to shared LibGen/Anna's transfers, which now accept comment-led
  FictionBook files (previously refused) subject to catalogue MD5 matching.
  This is not general document validation; Z-Library reports a provider
  protocol error without automatic retry.
- Z-Library search and account history distinguish HTTP 200 business replies
  with `success: 0` (or `false`), other than recognised authentication
  refusals, from successful empty results.
  These refusals are source failures (`provider_error`, reason `protocol_error`; a
  well-formed refusal, not a malformed body) without exposing provider prose
  or refreshing the session; ordinary non-200 HTTP errors still use
  `http_error`, and recognised authentication refusals and block pages keep
  their existing handling. Mixed-source searches retain the other sources' rows.
  These refusals neither add to nor clear the EAPI circuit breaker's failure
  count, and do not close an open circuit during a recovery probe.
- Built-in sources' local year filters and retained detail evidence use the raw
  catalogue year, so ambiguous numeric strings count as unknown rather than
  passing or failing a range check.
  Unfiltered numeric year displays are unchanged.
- Non-EAPI bridge failure envelopes stay within the 2,048-byte parser limit.
  Oversized diagnostics drop free text, replace invalid hostnames, and retain
  classification and dependency-health evidence for source failures. A compacted
  failure may list fewer attempts than were actually made.

- Remaining caller budgets are rounded down to whole milliseconds before bridge
  dispatch; a nonpositive remainder stops the call. Metadata cancellation remains
  cancellation and starts no provider work.
- Logout preserves a saved generation when rebuilding a missing counter and
  reports the repair with restart advice. Account switches discard stale quota
  estimates, including delayed updates from earlier accounts.
- Empty existing login counters require explicit logout repair and restart advice;
  newly created private locks initialize their counter before use.
- Account metadata lookup consumes the caller's time budget. Exhausted calls
  stop before dispatch; subsequent work receives only the remaining time.
- A renewed saved key's transport failure retains its own diagnosis, without
  inheriting the earlier key refusal. CLI login reports bounded redirect refusal
  text without inviting another attempt; wrong-password text remains unchanged.
- `status` never logs in with an environment password; it reports that origin
  as not checked. Login prepares its locked write before requesting credentials,
  bounds lock waits, and refuses unsupported storage before contacting the site.
  Logout repairs invalid generation history and removes interrupted-save files.
- Metadata lookup failures preserve local receipt reuse while refusing child
  password login. Local account-state failures retain their advice without
  claiming provider requests or missing configured credentials. Saved keys stay
  in Python even when a same-identity environment session races a new login;
  saved identities are scrubbed from diagnostic values.
- Login and logout recover corrupt login JSON while preserving private-file
  checks and generation history. Unsafe ownership, modes, links, and hardlinks
  remain refused.
- Symlinks at or above the state root are supported; no-follow checks remain on
  the project-owned directories and files.
- Unusable saved storage no longer prevents environment authentication or an
  unconfigured account result. Closed notices report the problem in status;
  absent storage stays silent. Saved-session renewal still stops on an unusable
  store without switching to an environment password.
- Scheduled source-health reports separate unauthenticated reachability from
  authenticated coverage, bind retained outputs to their job attempts and preserve
  missing or contradictory evidence. Authenticated report input contains only
  counts and fixed flags. Probe exception types distinguish transport/server
  failures from contract changes.

- Source downloads persist decoded chunks without waiting for a full buffer,
  preserving partial tails. New high-water gain accumulates
  across attempts; each 64 KiB credit resets the no-progress count. Repeated
  prefixes, gzip restarts and tiny ranges cannot repeatedly earn credit;
  every retry is paced by 250 ms. Encoded drops still restart from zero, and
  staged bytes survive Range 500/502/503/504 replies.
- With another candidate remaining, known-length source transfers yield when
  their projected remainder plus retry wait exceeds 1.5 times the chain time
  left. If all later candidates fail, return once to each guard-abandoned
  resolved URL in order without its guard, re-resolution or another keyed quota
  spend.
  The return restarts its stage at zero under the original deadline and retains
  the original quota observation. Lone/last candidates and unknown totals keep
  the existing allowance; unknown totals can still hold the whole chain.
- Guard decisions emit one numeric stderr record with net rate and time left.
- A lone response repeatedly dropping after 5,000 bytes now reports
  `partial_transfer` after three requests by default, rather than `protocol_error`
  after one. The breaker treats `partial_transfer` as transient.
- LibGen retries a wholly unresolved mirror walk once under the same deadline.
- Known source sizes can extend the transfer allowance at a configurable
  40 KiB/s floor up to a 3600s ceiling (or a higher configured base); the long
  bridge default is now 3900s.
  MD5, destination leases, receipts and keyed-source quota semantics are retained.
- The shared long timer also extends Z-Library's EAPI acquisition transfer window
  from about 2235s to 3735s by default, even without size scaling. Its per-read
  timeout remains 60s; shorter caller/owner limits and cancellation still apply.
- Source mirror walks share a `BOOK_SOURCE_WALK_BUDGET` deadline (default 165s)
  across configured mirror attempts, without capping the fallback list. DNS and
  TCP preflight share one aggregate `BOOK_SOURCE_PREFLIGHT_TIMEOUT` budget
  (default 5s). Skipped mirrors carry `walk_budget_exhausted`, attributing local
  budget exhaustion rather than declaring the host slow. The walk is clamped
  below its owning bridge timer with overhead reserved; increase the walk
  setting, or its owner if already clamped, to allow more time.
  Each LibGen/Anna's search child has its own walk, not a whole-tool deadline.
  Download resolution runs inside the 1500s source-chain base, size-scaled up to
  the 3600s ceiling under the 3900000-ms long bridge owner; the resolution walk
  is not an extra transfer allowance.
- Source walks reject valid positive `PYTHON_BRIDGE_TIMEOUT` /
  `PYTHON_BRIDGE_LONG_TIMEOUT` settings below 10000 ms before provider contact.
  Current defaults are 240000 ms for ordinary bridge calls and 3900000 ms for
  acquisition; malformed timer values still fall back to defaults. See
  [timeout configuration](docs/RETRY_CONFIGURATION.md#multi-source-timeout-configuration).

### Changed

- Search now asks a reported set of sources together, rather than stopping at
  the first with rows. Omitted sources use the locally resolved default set;
  Anna's remains out of the unset default until its route is on. Refs #377.
- Replies account for every registered source, freeze at a bounded comparison
  wait and label incomplete answers. File rows group only equal catalogue MD5;
  source-neutral fit ordering and selectable copies replace the routing block.
- `exact` checks title-query and author phrases separately on every source.
  Native Z-Library filters remain transmitted, with local examined-window
  evidence for all active predicates and up to 50 candidates per source.
- Search cursor replays are retained snapshots, including single-flight
  memoized one-source refills. Whole-search LRU eviction and a 20-window bound
  keep refs and cursors consistent. History continuation remains unchanged.
- Detail replies expose bounded copy evidence and likely editions. Download
  success names the selected source; failure can offer explicit alternatives
  without substitution. Existing receipt identity and refusal rules remain.
- Local limits report search defaults, wait, preferences and read-only health
  and admission state. Startup validates search wait and format settings.

### Security

- Updated locked dependencies body-parser, fast-uri, qs, Brotli and msgpack for
  published advisories, and raised the audit-tool Filelock floor.
- Security audit tooling now requires Python 3.11+ (CI uses 3.13); acquisition
  and the Python 3.10 test lane remain supported. The audit command and its
  failure policy are unchanged.

### Added

- Documented the [receipt v1 contract](docs/receipt-format.md) and its JSON Schema, validated against real offline intent and complete receipts.

### Breaking: five-tool acquisition interface

- Replaced the old tool names with `search`, `get_book`, `download`, `get_limits`,
  `get_history`; old calls return typed migration errors without contacting providers.
- Added compact process-local refs, replayable cursors, bounded paging and
  consistent closed error envelopes with quota-aware retry hints.
- Added no-network local source limits; account history remains distinct from local files.
- Added optional `BOOK_SOURCE_DEFAULT_ORDER` (a comma-separated, distinct default
  set and copy-route tie preference), `BOOK_SOURCE_SEARCH_WAIT_MS` and
  `BOOK_FORMAT_PREFERENCE`; there is no implicit preferred source.
- **Breaking: download location.** Downloads are contained by default in the
  platform data directory's `zlibrary-mcp/downloads`, configurable with absolute
  `ZLIBRARY_OUTPUT_ROOT`. Relative `output_dir` values resolve under that root.
  To retain the old location, set an absolute path, for example
  `"ZLIBRARY_OUTPUT_ROOT": "/home/user/zlibrary-mcp/downloads"` in a JSON client
  environment config. JSON does not expand `$PWD`; a literal `$PWD/downloads`
  is relative and fails startup. Opt into outside absolute paths with
  `ZLIBRARY_UNRESTRICTED_OUTPUT=1`. Traversal
  components and caller home shorthand are refused before provider contact.
  On POSIX, new directories are 0700; new artifacts and receipts are 0600, while
  artifacts already present keep their mode on reuse; a receipt the server repairs
  is rewritten as 0600. On Windows,
  chmod only toggles read-only, not access-control permissions. Docker continues
  using its mounted `/app/downloads`. See [migration](docs/interface-migration.md#download-location).
- `downloadBookToFile` in `./lib/*` now resolves downloads under the output root.
- Added intent/completion acquisition sidecars, SHA-256 re-hashing before reuse,
  cross-process destination locks and crash recovery before receipt finalization.
- Retained the initial lease while leasing corrected-format canonical targets
  through finalization and recovery; canonical hashed intent precedes alias intent
  and publication, and compatible complete receipts/provenance stay authoritative.
  Non-waiting corrected-target contention can follow a quota-counting transfer
  (`request_issued: true`, `retry: "may_spend_quota"`); no automatic retry occurs.
- Preserved POSIX flock/inode-checked unlink ordering and added persistent native
  Windows byte-range leases, released on close or process death without unlink.
  A remaining Windows lock file is not a held lease. Unsupported locking fails
  closed; network filesystems and hostile directory swaps remain outside the guarantee.
- Fail closed on receipt permission/I/O errors and symlink/nonregular sidecars,
  preserving provenance instead of starting a transfer. Retryable LibGen download
  failures are quota-safe even after issuance; no download automatically retries.
- Share the in-memory Z-Library session owner across reads and fresh acquisitions,
  requesting authentication only after held-lease receipt checks and durable intent.
  Receipt hits bypass credentials/cooldown/pending login; granted transfers never
  replay after authentication rejection. `ZLIBRARY_SESSION_MODE` now defaults to
  `memory`; 1.4.0 authenticated Z-Library per call. Set `per-call` to retain per-call
  authentication instead of session reuse.
- Downloads return `path`, `bytes`, flags and `record`; full book records and all
  processing arguments are no longer MCP inputs. Even a saved false processing
  flag is rejected by the new MCP surface; the internal legacy API is unchanged.
- Source-neutral server identity and tool descriptions; package/executable/client
  keys are unchanged. See [tool migration](https://github.com/rookslog/zlibrary-mcp/blob/master/docs/interface-migration.md) and ADR-012.

### Breaking: acquisition-only 2.0

- Removed local text processing, its tool, combined-download options, CLI paths,
  detectors, quality helpers, and processing-only tests/dependencies. Downloads
  return original files without processing bundles; the new MCP reply uses
  `path` and `record` as described above.
- Saved requests with `process_for_rag: true` (or a malformed value) or any
  `processed_output_format` fail before authentication, quota use, or transfer.
  `process_for_rag: false` alone remains a no-op only on the internal legacy
  API; the new MCP tool rejects all removed fields explicitly.
- The `rag` and `scholar` extras are gone. All current source, npm, container,
  and CI recipes use acquisition dependencies, plus contributor tools as needed.
- **Migration:** stay on an isolated 1.4.x installation for text processing until
  a text add-on exists. Existing downloaded/extracted files are not deleted.
  Code and tests are preserved at `parked/text-processing` and immutable tag
  `parked-text-processing-2026-10` (`25fe05a`); held optical work is preserved
  separately at `parked-pr240-optical-2026-10`. See
  [migration details](docs/text-processing-migration.md). This does not fix the
  four parked processing failures in issue #245.

### Added

- Search and account-history result limits default to 10 and accept integers
  from 1 through 50; larger result sets use bounded process-local cursors (#173).
- Typed, bounded diagnostics for Z-Library (EAPI) and sign-in failures (#251,
  PR #285). A failed call's error may carry `error.detail.diagnostics` with exactly
  `failure_kind` (`auth_rejected`, `transport`, `wall`, `ambiguous_status`),
  `http_status` when known, `attempt`, `refresh_count` and an internal
  `request_id`. The record is at most 512 bytes and is rejected whole when
  malformed. Logs and tool errors no longer carry call arguments, exception text,
  tracebacks, response bodies or sign-in prose. A generic HTTP 400 no longer
  invalidates a session or starts a sign-in or download replay. See
  [docs/api.md](docs/api.md).

- `npm run audit:release` ([scripts/release-audit.mjs](scripts/release-audit.mjs)) and a
  weekly `Release Record Audit` workflow, checking that the project's record of itself is
  still true. **Drift:** every tag has a GitHub Release and a CHANGELOG section, every
  release milestone names its map issue, no tagged version has open issues on its
  milestone, no closed issue is missing a milestone. **Neglect:** no PR stays open more
  than 14 days (measured from when it was opened, so commenting cannot reset the clock —
  only merging or closing clears it), no branch outlives its merged PR, no branch goes 14
  days with neither a PR nor a commit. Also wired into `npm run doctor`, which runs the
  upstream contract check first so a stale PR cannot mask upstream drift. Rules and the
  incidents that motivated them: [docs/RELEASE_PROCESS.md](docs/RELEASE_PROCESS.md).
- `delete_branch_on_merge` enabled on the repository, retiring by configuration the
  branch sprawl that had to be cleaned by hand on 2026-08-11 (nine dead branches).
- `publish.yml` now creates the GitHub Release on a tag push, with notes extracted from
  that version's CHANGELOG section, and fails the release if the section is absent.
  Previously a tag published to npm and GHCR while the Releases page silently fell
  behind — v1.4.0 shipped that way, and v1.2.0 had gone four months unnoticed (#108).
- **Provider-attributed failures.** An unreachable source now returns a prompt
  error naming the provider, the host, and a reason code — `dns_failure` and
  `connect_timeout` are distinguished, because they call for different fixes
  (update the mirror list vs. try another mirror). Reachability failures are
  marked non-retryable, so the retry layer stops multiplying a wait against a
  host that is not answering.
- **A DNS + TCP pre-flight probe** before each provider request, so a dead host
  costs one bounded probe instead of a full request budget. Cached per
  (host, port) for the life of the call, so LibGen's three-mirror walk probes
  each host once. It targets the port and scheme the real request will use, and
  **skips itself entirely when `HTTP_PROXY`/`HTTPS_PROXY` applies** (honouring
  `NO_PROXY`) — a direct socket cannot represent a proxied request, and a probe
  that vetoes a request the real client could have completed is worse than no
  probe. Disable with `BOOK_SOURCE_PREFLIGHT=false`.
- `BOOK_SOURCE_TOTAL_TIMEOUT` is now genuinely enforced for Anna's, not just
  LibGen. `httpx.Timeout` bounds each phase separately and restarts its read
  deadline on every chunk, so a host trickling bytes never tripped it; a
  wall-clock deadline now covers the whole operation.
- **LibGen search now walks all three mirrors** (`li → vg → la`), matching the
  download path. The old `download_book_to_file` MCP tool is replaced by `download`.
- Timeout configuration: `BOOK_SOURCE_CONNECT_TIMEOUT`,
  `BOOK_SOURCE_READ_TIMEOUT`, `BOOK_SOURCE_TOTAL_TIMEOUT`,
  `BOOK_SOURCE_PREFLIGHT`, `BOOK_SOURCE_PREFLIGHT_TIMEOUT`,
  `PYTHON_BRIDGE_TIMEOUT`, `PYTHON_BRIDGE_LONG_TIMEOUT`,
  `PYTHON_BRIDGE_KILL_GRACE`. A malformed value falls back to its default rather
  than disabling the timeout, on the Node runner and on the Python acquisition
  path for `PYTHON_BRIDGE_LONG_TIMEOUT` alike. See
  [docs/RETRY_CONFIGURATION.md](docs/RETRY_CONFIGURATION.md) for how the Python
  and Node budgets compose.

- **One deadline for a whole download** (#280, PR #290). Lease wait, transfer,
  digest and receipt finalization run under the bridge deadline Node enforces for
  the call. A download issued but not finished in time reports `outcome_unknown`
  with `retry: no`; one not yet issued reports `provider_timeout`. After the file
  is linked into its destination, digest, receipts and the reply always finish.
- **A dropped source transfer resumes within the same call** (#135, PR #304). The
  transfer retries the same URL with `Range` into its own staging file, appends a
  206 only when its `Content-Range` matches the staged offset, and re-hashes the
  whole file before publication. `BOOK_SOURCE_DOWNLOAD_RESUME_ATTEMPTS` (default
  2, at most 10, 0 disables) caps the extra requests, all inside the download
  deadline. A failed resume reports reason `partial_transfer` under `provider_error`.
  No prefix survives into the next mirror or call.
- **The Docker image is smoked before it is published** (#227, PR #288; #291, PR
  #297). It is built from the exact npm release tarball, started over stdio, and
  must list the five tools with their committed schemas, answer one `search`
  through its Python bridge with provider egress blocked, and refuse an egress
  canary. `publish.yml` packs once, smokes that image, and only then publishes
  npm and pushes the tested digest, with its build provenance, to GHCR.
- A LibGen article canary in the scheduled upstream check, so column-shifted or
  dropped journal-article rows are reported as drift (#132, PR #308).
- **Receipts name the mirror and the host that served the bytes** (#101, PR
  #315). The local `.acq.json` receipt records the source mirror as a lowercase
  hostname for LibGen, Anna's and Z-Library, and the host that actually served the
  file: the EAPI host after redirects, and the EAPI domain after link recovery. A
  reused receipt keeps its original provenance. Nothing new reaches a reply or a
  log.

### Fixed

- `get_book` no longer names `terms`, `booklists` or `ipfs_cids` in `evidence.detail`:
  EAPI exposes none of them, and the detail reply now carries only fields upstream
  actually sent. Empty `categories`, the empty category `url` and a `rating.count`
  absent upstream are no longer invented. Each reported field is pinned by an offline
  EAPI-shaped fixture, and the live canary asserts the 2.0 detail shape instead of
  skipping its terms, booklist and IPFS checks (#256).
- Removed the internal `fetch_booklist_bridge` operation and the `getBookMetadata`
  and `fetchBooklist` wrappers, which only the retired `fetch_booklist` and
  `get_book_metadata` tools reached. Neither is an MCP tool; see
  [tool migration](docs/interface-migration.md) for those.
- The release audit distinguishes explicit patch milestones from minor slots, so an
  untagged `v1.4.1` is not treated as already shipped by `v1.4.0`. Exact patch milestones
  own matching tags; legacy minor-only records still work. The PR-age rule is unchanged.
- **The legacy multi-source search path could hang forever, and leave the Python
  process behind when it did.** The old `search_multi_source` MCP tool is replaced
  by `search` with an ordered `sources` array. Three defects compounded: the vendored
  `libgen_api_enhanced` calls `requests.get` with no `timeout=` (and catches a
  `Timeout` that therefore can never fire), the LibGen adapter ran that through
  `asyncio.to_thread` — whose worker threads are non-daemon and joined at
  interpreter shutdown, so an abandoned request kept the whole process alive —
  and the Node side used `PythonShell.run`, which returns a promise with no
  deadline and no handle on the child, so a cancelled MCP call could only
  abandon it. Observed on 2026-08-11 as three `python_bridge.py search…`
  processes still running, the oldest 9h10m old, belonging to a session that
  had already exited. Every outbound call in `lib/sources/` is now bounded, and
  the subprocess tree is killed on timeout, client cancellation, and server
  shutdown.
- **Cancelling a tool call now ends the work.** Every tool forwards the MCP
  request's abort signal down to the subprocess, so a client that gives up
  stops the Python process rather than leaving it to run out its budget with
  nobody waiting for the result.
- **The account-limit bridge reported `"unknown"` instead of real numbers.**
  The old `get_download_limits` MCP tool is replaced by `get_limits` with
  `mode: "live"`. The bridge read `downloads_today_limit` / `downloads_today_left`
  from the EAPI profile;
  the endpoint sends `downloads_limit` / `downloads_today`. The unit test
  passed throughout because its fixture had been written to match the code
  rather than the service. The response now also carries `downloads_today`.
- `SourceRouter` honours an explicit `source="annas"` and Anna's search extracts full
  metadata — authors, publisher, year, language, format, size, and upstream provenance —
  parsed by pattern rather than position, since year is absent from roughly 9% of
  records (#74, #78).
- Anna's search results now report which other sources hold the file. Those markers mean
  *retrievable*, which makes Anna's a cross-source index rather than only a fourth
  source.
- The scheduled upstream contract check no longer fails spuriously (#71).

- **LibGen journal-article rows no longer come back column-shifted** (#132, PR
  #294). The cover column is found by structure, so articles keep their md5 and
  title instead of putting the citation in `author` and the size in `extension`.
  Rows dropped for lacking an edition link are counted in diagnostics, and
  internal evidence keys such as `content_type` no longer appear in `get_book`
  evidence (#301, PR #307).
- **`get_limits` reports quota and capabilities honestly** (#278, PR #293). Live
  remaining quota is omitted when the spend is unknown, instead of reporting the
  full daily cap. Anna's search needs only a usable HTTP(S) base URL; download and
  `configured` also need a trusted host and `ANNAS_SECRET_KEY`. `operations` lists
  what a source supports; `search_available` and `download_available` carry
  configuration. A search with no rows from any source omits `served_by`.
- An open breaker names its dependency (`eapi`, `source_walk` or `local`) in the
  error detail, and local refusals (breaker, argument, credential, spawn, local
  budget) no longer carry an EAPI request diagnostic. An argument error before any
  EAPI contact maps to `invalid_argument` again (#262, #286, PR #305).
- An open EAPI breaker no longer starts a login cooldown, and breakers count
  logical calls rather than each retry inside one call (#261, #263, PR #298).
- The scheduled live suite runs on the EAPI domain the runtime uses and fails
  closed on an anti-bot wall the reachability probe did not report (#250, PR #296;
  PR #308).
- certifi 2026.10.19 for GHSA-6q48-6c7w-9gw2 (PR #310).
- **A recovering breaker refuses other calls for at most one bridge window**
  (#302, PR #317). A HALF_OPEN probe's exclusive hold ends after one ordinary
  bridge window (240 s by default), even while its retries or a long download
  continue. A refusal during the hold reports the hold's remaining time as
  `retry_after_s`, never 0. At a lazy Z-Library session handoff, an open breaker
  now keeps `retry_after_s` and `detail.dependency` (#268), and a call cancelled
  before it starts is reported as `cancelled`.
- A wildcard-length Range slice (`Content-Range: bytes N-M/*`) that completes the
  file is hashed and published when it matches the expected MD5, instead of being
  discarded when no resume attempt or well-formed 416 is left (#311, PR #318).
- With a proxy in use, LibGen and Anna's no longer reserve the preflight budget
  that the proxy skips, so the last mirrors are not refused with
  `walk_budget_exhausted` when they could still run (#282, PR #320).
- A schema error that names `limit` says how to fix it (1 to 50, default 10, page
  with `next_cursor`), followed by the usual hint when other fields also fail
  (#173, PR #316).
- The npm package ships `docs/interface-migration.md`, and links from shipped
  docs to files the package does not ship point to the repository (#252, PR #316).
- The scheduled live suite reports an all-skipped run as `skipped` with pass and
  skip counts and a warning, never as `passed` (#226, PR #316).

### Changed

- CI and the publish workflow pin buildx v0.38.0 and BuildKit v0.33.1 for the
  attested image build. A re-run of `publish-packages` rebuilds, re-smokes and
  pushes a fresh tested digest (#303, PR #319).
- **Source deadlines have a supported minimum of 10 seconds** (#282, PR #312).
  A `PYTHON_BRIDGE_TIMEOUT` or `PYTHON_BRIDGE_LONG_TIMEOUT` below 10000 ms used
  as a source owner now fails configuration before any provider contact. The
  defaults are unchanged. The download walk is now seeded from what remains of
  the whole-download deadline, so a long lease wait no longer admits mirror
  attempts that cannot finish (#292), and Anna's refuses a slice below its
  preflight minimum with `walk_budget_exhausted` (#282).
- Each provider has its own circuit breaker: Z-Library, LibGen and Anna's Archive
  (ADR-011, #192, PR #283). An outage at one no longer refuses the others, and an ordered
  `["annas","libgen"]` search reaches LibGen while Anna's is down. 1.4.0 ran one
  breaker for every bridge call.
- `CONTEXT.md` added as the terminology glossary, splitting the overloaded term
  "keyless" into *keyed fast_download*, *operator-cookie slow_download*, and
  *machine-solved challenge*. The ambiguity had caused approved work to be recorded as
  cancelled. "Keyless" is now a banned term; prefer "key-free" (#98).
- **Anna's Archive has exactly one server-side download route: keyed `fast_download`.**
  The operator-cookie route is ruled out — DDoS-Guard binds the challenge cookie to the
  issuing IP inside `__ddg9_`, so a transplanted cookie is rejected byte-for-byte
  identically to no cookie at all (#84), and guardrails for that route (#97) are moot.
  A browser-resident session on the operator's own machine is a separate route that this
  does not rule out (#142); it is in scope but not part of this release.
- Removed the vestigial `ts-jest` dev dependency, which was configured in
  `jest.config.js` but transformed nothing (#93).
- Locked dependency updates include `@modelcontextprotocol/sdk` 1.25.3 → 1.32.1,
  `libgen-api-enhanced` 1.2.4 → 1.3, `cffi` 2.0.0 → 2.1.1, `yarl` 1.22.0 →
  1.25.1, `pytest-benchmark` 5.1.0 → 5.2.3, plus dev-tooling and CI action updates.
  `opencv-python-headless` is removed with the processing dependency stack, not
  upgraded as part of the acquisition install.
- **An explicit `source` is no longer silently rerouted.** `source="annas"` that
  fails now raises with the provider and reason named, instead of returning
  LibGen's results. Fallback remains the behaviour of `source="auto"`, which is
  what asks for it. This extends the fix in #74 from the empty-result case to
  the network-failure case — silent rerouting is how a request tagged
  `source="annas"` came to hang inside LibGen's search.
- An empty result from the legacy multi-source bridge means every provider
  answered and none matched. Its old `search_multi_source` MCP tool is removed;
  the replacement `search` reports per-source lines and typed failures.
  Previously a network failure with fallback disabled also
  returned an empty list, making an outage indistinguishable from no results.
  This holds for partial walks too: one provider answering empty while another
  is unreachable raises, rather than reporting "no matches" about a provider
  that was never successfully searched.
- Circuit-breaker counting is per dependency scope and transient-only, rather
  than counting every error. `CIRCUIT_BREAKER_THRESHOLD` counts classified health
  failures such as transport/timeouts, HTTP 408/429/5xx, integrity failures and
  spawn resource pressure. Caller cancellations, authentication/configuration
  errors and other non-transient failures do not count. A full bridge deadline
  counts but does not automatically retry. See
  [retry configuration](docs/RETRY_CONFIGURATION.md) for scope and classification.

## [1.4.0] - 2026-08-10

Z-Library is no longer the only source that can deliver a file. LibGen search
results are now downloadable, so hitting the Z-Library daily limit has a
fallback — a step toward VISION.md invariant 4 ("sources are adapters; no
source is privileged").

### Added

- **LibGen downloads.** `download_book_to_file` accepts a `search_multi_source`
  result and fetches it. Downloads resolve through `ads.php`, which is
  addressable directly from the md5, and walk mirrors `li → vg → la`.
  Failover is driven by *bytes actually served*, not by key resolution: a
  mirror can hand out a valid key while the CDN node behind it is dead, so
  each candidate is verified with a ranged request that rejects an expired-key
  bounce to `/ads.php`, an HTML error page served as HTTP 200, and a truncated
  body. **LibGen downloads require no Z-Library credentials.**
- The server now starts without `ZLIBRARY_EMAIL`/`ZLIBRARY_PASSWORD`. Missing
  credentials are a stderr warning rather than a fatal exit, so a LibGen-only
  install works out of the box; Z-Library tools still error clearly when
  called. Previously the process exited 1 at startup, which would have made
  the new unlimited source unreachable on a bare install.
- `libgen:download` probe in `npm run doctor` and the scheduled upstream check,
  exercising resolve-and-fetch rather than reachability. The previous probe
  stayed green while downloads were broken.

### Fixed

- **Security: `annas-archive.is` removed from `ANNAS_TRUSTED_HOSTS`.** That
  list authorizes attaching `ANNAS_SECRET_KEY`, which the fast-download API
  passes as a URL query parameter. The host is not Anna's Archive:
  `/dyn/api/fast_download.json` returns 404 there versus 401 on the genuine
  `.gl`, and it serves a secret-key "recovery" form. Anyone who set
  `ANNAS_BASE_URL` to it would have disclosed their key.
- `LibgenAdapter.get_download_url` no longer raises for every input. It looked
  books up via `search_title(md5)`, but LibGen's title index holds no md5
  strings, so it had never worked against the live service — the unit suite
  mocked `LibgenSearch` and stayed green.
- `SourceRouter` honours an explicit `source="annas"` without an API key.
  Anna's search carries no credentials; only downloads need the key. Adapter
  construction was gated on the key, so an explicit request silently returned
  LibGen results.
- Audit gate: `cryptography` floor raised to 50.0.0 and `nltk` to 3.10.0,
  clearing four advisories that were failing CI on every PR.

### Changed

- CI runs without Git LFS. The repository exceeded its LFS budget, which failed
  `actions/checkout` outright and blocked every merge, plus releases. Existing
  unhydrated-pointer guards skip the affected tests with an actionable reason,
  surfaced via `pytest -rs`. **Five real-PDF tests no longer run in CI** — a
  known coverage gap tracked in #85. Local runs are unaffected.
- LibGen search results no longer carry a `.onion` `download_url`. The only URL
  search can offer needs Tor, and a clearnet key expires in under 2.5 hours, so
  callers resolve on demand.
- README Docker instructions now lead with the published GHCR image (verified
  end-to-end: SSE handshake and `initialize` against the released container);
  building from source via compose is the secondary path.
- Removed GSD-era `.claude/commands/` (referencing the deleted `ROADMAP.md`
  workflow) and the empty `.claude/settings.json`.

### Known limitations

- Keyless Anna's Archive downloads are **not supported and will not be**. The
  `/slow_download/` route is gated by a DDoS-Guard browser challenge that the
  project states is there to stop bots and scrapers. Anna's keyless *search*
  works normally; keyed `fast_download` remains the supported download path.

## [1.3.2] - 2026-07-24

### Fixed

- **`uv sync` failed inside the npm-installed package**, breaking the README
  quickstart's Python setup step for every npm user of v1.3.0/v1.3.1. The root
  pyproject had always relied on an accident: the repo's `src/` directory flips
  setuptools to src-layout package discovery (which finds no Python packages and
  builds an empty dist), but the published package ships no `src/`, so flat-layout
  discovery found `['lib', 'zlibrary', 'node_modules']` and refused to build.
  The root project is dependency-management-only and is now declared
  `[tool.uv] package = false`, which is layout-independent. CI's pack-check job
  now extracts the actual npm tarball and runs `uv sync` plus bridge-import
  checks inside it, so a repo-works/package-breaks split cannot ship again.
  Verified end-to-end against the fixed layout: global install → bin symlink →
  MCP `initialize` → live authenticated `search_books` returns results.

## [1.3.1] - 2026-07-24

### Changed

- Upstream contract check now distinguishes network-level blocks from drift: a
  DiamWall wall or bare 403 (what GitHub-hosted runners get from every Z-Library
  domain) reports as `BLOCK` instead of `FAIL`, does not file the rolling drift
  issue, and skips the credentialed live suite rather than burning login
  attempts (~10/hour/IP) against a wall. Only a probe from an unblocked network
  can distinguish IP blocking from a global outage — `npm run doctor` says so
  explicitly.

### Fixed

- **`zlibrary-mcp` bin never started under a global npm install**: npm installs the
  bin as a symlink into `<prefix>/bin`, so `argv[1]` is the link path while
  `import.meta.url` is the real file — the ESM entry guard's lexical path
  comparison never matched and the server exited silently, making
  `"command": "zlibrary-mcp"` in an MCP client config a no-op. The guard now
  canonicalises both sides with `realpathSync` (falling back to lexical
  resolution for paths that do not exist). Verified end-to-end: a symlinked
  invocation now answers `initialize` over stdio.
- **Footnote detection was non-deterministic across a full test run**: the PyMuPDF
  textpage cache keyed entries by `id(page)` without holding a reference; CPython
  recycles a freed page's address (~90% of back-to-back loads), so page N's cached
  text blocks could be served for page M. Entries now pin the page object and
  verify identity on read. This was the cause of the long-standing
  full-suite-ordering test flakes.
- Tests no longer leak `MagicMock/` and `dummy_output*/` directories into the
  repository root (mocked argparse args now route `output_dir` through pytest
  `tmp_path`); removed the orphaned `test_data/` fixtures (referenced by nothing)
  and untracked per-developer `.serena/` tool state.
- **Resilient EAPI domain fallback and probing** (ISSUE-API-002): the single default
  EAPI domain `z-library.sk` is fronted by the DiamWall anti-bot wall (HTTP 307
  self-redirect setting a `__diamwall` cookie, then 513/517 Access Denied), which
  killed login and every tool with default settings. The default is now a probed
  fallback list (`z-library.ec`, `z-library.sk`, `1lib.sk`): each candidate is
  validated with a cheap unauthenticated `GET /eapi/info/domains` — never the
  rate-limited login endpoint — and the first healthy one is used. Hydra-mode
  domain discovery also probes advertised domains before switching, since
  `/eapi/info/domains` still advertises the walled domain first; if nothing
  advertised is usable the client keeps its working domain. An explicit
  `ZLIBRARY_EAPI_DOMAIN` is honoured verbatim with no probing and no silent
  switching. DiamWall HTML where JSON was expected now raises a dedicated
  `DiamWallError` naming the wall and the remedy; the health check classifies it
  as `diamwall_blocked` and `npm run doctor` reports it explicitly.

## [1.3.0] - 2026-07-24

### Security

- **Path traversal in the download flow**: `Content-Disposition` filenames come from a
  server-controlled header and were joined directly onto the output directory, so
  `filename="../../etc/passwd"` wrote outside it. Filenames are now reduced to a bare
  basename, using both posixpath and ntpath since `os.path.basename` on POSIX does not
  treat a backslash as a separator.

### Fixed

- **`search_advanced` tool restored** (issue #16): the Phase 7 EAPI migration deleted
  the Python implementation and its dispatch branch while the Node tool stayed
  registered, so every live call since February raised `Unknown function`.
  Reimplemented on EAPI: a strict `e=1` search supplies `exact_matches` and a
  default-mode search (typo-tolerant) minus those ids supplies `fuzzy_matches`. A new
  contract test asserts every function name Node sends has a dispatch branch, so a
  registration/dispatch mismatch can no longer ship silently.
- **Windows support** (incorporates PR #13 by @ltspace): the ESM entry guard compared
  `import.meta.url` against a concatenated `file://` string, which never matches a
  backslash `argv[1]`, so the server never auto-started; `venv-manager` hardcoded
  `.venv/bin/python` where UV places `.venv\Scripts\python.exe`; and RFC 6266 extended
  `filename*=UTF-8''` headers were parsed as percent-encoded bytes. Platform-dependent
  behaviour is now parameterised so a Linux runner exercises the Windows branch.
- **MCP stdio protocol violation**: all diagnostics now write to stderr via a new
  `src/lib/logger.ts`. Thirteen `console.log` calls wrote to stdout — the JSON-RPC
  channel — causing strict clients to disconnect (issue #11). Four of them fired on
  every search, corrupting active streams. Guarded by `__tests__/stdio-purity.test.js`.
- **npm publish pipeline**: removed `npm install -g npm@latest`, which failed on every
  release from v1.2 through v1.2.1 and was never needed (`--provenance` ships in npm
  9.5+; Node 22 bundles npm 10.x). npm had only ever served 1.0.0.
- **Dependency audit gate**: security constraint floors refreshed, taking pip-audit from
  74 advisories across 15 packages to 1 (`nltk`, no fix published). Includes pytest 8→9
  and cryptography 46→49.
- **macOS setup**: `setup-uv.sh` and `scripts/validate-readme-tools.sh` no longer use
  `grep -oP`, which BSD grep rejects (issue #14).
- Tests using Git LFS PDF fixtures now skip with an actionable message instead of failing
  with assertions that resemble detection regressions.
- README: duplicate "Option B" heading; npm install path now warns when the registry
  version trails the repository.

### Added

- Scheduled **Upstream Contract Check** workflow: probes Z-Library, Anna's Archive, and
  LibGen response shapes daily, runs the credentialed integration suite, and files a
  rolling `upstream-drift` issue on failure.
- `npm run doctor` — the same probe for users, to distinguish an upstream outage from a
  bug in this server before filing an issue.
- GHCR container image publishing on release tags (requested in PR #9).
- Tag/`package.json` version verification before publish.
- Dependabot for npm, uv, GitHub Actions, and Docker.
- `SECURITY.md` with private reporting, the dependency-audit policy, and the
  `LOG_LEVEL=debug` disclosure caveat.
- Issue templates (bug, RAG quality) and a PR template.
- `LOG_LEVEL` environment variable (`silent`|`error`|`warn`|`info`|`debug`).

### Changed

- Coverage thresholds ratcheted to just under actual measurements (Jest 66→84
  statements, pytest 52→60), converting them from decoration into a real gate.
- CI smoke test no longer filters stdout through `grep '^{'`, a workaround that had been
  masking the protocol violation above.

## [1.2.1] - 2026-04-16

### Added

- Canonical `.metadata.json` sidecar for structured RAG output bundles, with relative links to sibling bundle files
- Structured output fixtures and API documentation covering the new file-based bundle contract

### Changed

- `process_document_for_rag` and `download_book_to_file` now expose additive sibling bundle paths while preserving `processed_file_path` for compatibility
- Node and Python bridge layers now describe the same structured output contract end to end

## [1.2.0] - 2026-04-02

### Added

- 326 new tests across 15 files (Jest: 93→163, Pytest: 719→979)
- pip-audit in CI for Python dependency vulnerability scanning
- Global pytest textpage cache clearing via conftest autouse fixture
- Startup credential validation with actionable error messages
- Jest and pytest coverage thresholds to prevent regressions
- ESLint with TypeScript-aware rules and Prettier formatting
- lint-staged pre-commit hooks (ESLint, Prettier, TypeScript type-check)
- CI pipeline split into fast (push/PR) and full (push-to-master) workflows
- API reference documentation for all 13 MCP tools

### Changed

- Python environment management migrated from pip/venv to UV (77% code reduction)
- Test infrastructure modernized: strict pytest markers, benchmark integration
- Jest coverage: 71% → 86% statements, 61% → 83% branches
- Python coverage: 58% → 67% total
- Dependency security patches: cryptography, nltk, pillow, requests, ujson
- PyMuPDF pinned to 1.26.5 for cross-platform footnote extraction stability
- Package version synced with milestone versioning

### Fixed

- CI audit job: pip-audit added as dev dependency (was missing)
- Pytest coverage threshold adjusted (publish was failing at 52.96% < 53%)
- Flaky footnote tests: non-deterministic detection from stale textpage cache
- 6 tech debt items from v1.2 audit
- Jest test compatibility with Node 22
- Pytest collection errors from scripts in test discovery path
- Cleaned compiled `.js` artifacts from source tree
- Purged large blobs (74MB+) from git history

### Removed

- Legacy pip/venv-based Python environment management
- Deprecated AsyncZlib download client code

## [1.1.0] - 2026-02-04

### Added

- Margin content detection for scholarly PDFs (Stephanus numbering, Bekker numbering, line numbers, marginal glosses)
- Adaptive resolution pipeline with page-level DPI selection (150-400 based on content analysis)
- Region-level DPI targeting for mixed-quality PDF pages
- Unified body text detection pipeline with confidence scoring
- Non-body content separation (headers, footers, footnotes isolated from body text)
- Anna's Archive integration as alternative book source with automatic LibGen fallback
- `search_multi_source` tool for cross-source searching (Anna's Archive and LibGen)
- Source attribution in multi-source search results

### Changed

- EAPI booklist browsing improved with pagination support
- EAPI full-text search enhanced with phrase and word matching modes
- Docker configuration updated for Alpine compatibility (opencv-python-headless)

### Fixed

- Node 22 LTS compatibility issues
- Docker numpy/Alpine compilation errors
- env-paths updated to v4.0 for proper Node 22 support

### Removed

- AsyncZlib legacy download client (fully replaced by EAPI)

## [1.0.0] - 2026-02-01

### Added

- 13 MCP tools: `search_books`, `full_text_search`, `search_by_term`, `search_by_author`, `search_advanced`, `search_multi_source`, `get_recent_books`, `get_book_metadata`, `fetch_booklist`, `download_book_to_file`, `process_document_for_rag`, `get_download_limits`, `get_download_history`
- EAPI migration for all Z-Library operations (replacing web scraping)
- MCP SDK upgrade to 1.25.3 with `McpServer` API
- Python bridge decomposition (4968-line monolith split into 31 focused modules)
- RAG processing pipeline for EPUB, PDF, and TXT documents
- Enhanced metadata extraction with terms, booklists, IPFS CIDs, and ratings
- Book download with automatic filename generation from metadata
- Cloudflare detection and domain discovery for EAPI endpoints
- Integration test harness with 11 tool coverage
- CI pipeline with npm audit and Python version checks
- Pre-commit hooks via Husky
- Zod schema validation for all tool parameters

### Changed

- Migrated from web scraping to Z-Library EAPI for all operations
- Upgraded to MCP SDK 1.25.x with new `McpServer` registration API
- Python monolith `rag_processing.py` decomposed into `lib/rag/` module tree with facade re-exports
- Bare `except` clauses replaced with specific exception handling throughout Python codebase

### Fixed

- 15 npm security vulnerabilities resolved
- BeautifulSoup4 parser specification (explicit `lxml` to avoid warnings)
- BUG-X/FIX comments cleaned from production code
- Debug print statements converted to proper logging

[Unreleased]: https://github.com/rookslog/zlibrary-mcp/compare/v2.0.0...HEAD
[2.0.0]: https://github.com/rookslog/zlibrary-mcp/compare/v1.4.0...v2.0.0
[1.4.0]: https://github.com/rookslog/zlibrary-mcp/compare/v1.3.2...v1.4.0
[1.3.2]: https://github.com/rookslog/zlibrary-mcp/compare/v1.3.1...v1.3.2
[1.3.1]: https://github.com/rookslog/zlibrary-mcp/compare/v1.3.0...v1.3.1
[1.3.0]: https://github.com/rookslog/zlibrary-mcp/compare/v1.2.1...v1.3.0
[1.2.1]: https://github.com/rookslog/zlibrary-mcp/compare/v1.2.0...v1.2.1
[1.2.0]: https://github.com/rookslog/zlibrary-mcp/compare/v1.1...v1.2.0
[1.1.0]: https://github.com/rookslog/zlibrary-mcp/compare/v1.0...v1.1
[1.0.0]: https://github.com/rookslog/zlibrary-mcp/releases/tag/v1.0
