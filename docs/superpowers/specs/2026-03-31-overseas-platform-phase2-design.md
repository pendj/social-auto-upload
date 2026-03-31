# Overseas Platform Phase 2 Design

## Summary

This spec defines the second overseas-platform expansion for the mainline `sau` CLI in `/root/social-auto-upload`.

Phase 2 extends the Phase 1 foundation in three directions:

- make `instagram` actually publish posts instead of stopping at login/check and command contract
- make `facebook` Page posting actually publish posts instead of stopping at login/check and command contract
- add a new browser-automation-first `x` platform for posting to X/Twitter

The approved product direction is:

- `Instagram`: keep the existing CLI contract, continue API-first, add real immediate + scheduled publishing
- `Facebook Page`: keep the existing CLI contract, continue API-first, add real immediate + scheduled publishing
- `X/Twitter`: add a new browser-automation-first platform with login, check, text post, image post, and video post; scheduled posting is explicitly deferred

This is one coordinated initiative, but not one monolithic implementation unit. The design intentionally decomposes the work into three sub-projects that share a small amount of common contract and scheduler infrastructure:

1. `Facebook Page Publisher`
2. `Instagram Publisher`
3. `X Publisher`

The system should preserve the current mainline operating model:

- one unified CLI entrypoint: `sau`
- one runtime state file per platform and account
- explicit, typed request objects at the CLI/adapter boundary
- one shared scheduler model where scheduled publish is supported
- structured error reporting using the current `CliOperationError` categories

## Goals

- Upgrade `instagram upload-video` and `instagram upload-note` from contract-only commands to real publish flows.
- Upgrade `facebook upload-video` and `facebook upload-note` from contract-only commands to real publish flows for Facebook Pages.
- Preserve the user-facing CLI contract that already shipped for Instagram and Facebook.
- Add a new `x` CLI namespace for browser-automation-driven posting to X/Twitter.
- Support the approved platform matrix:
  - `Instagram`: immediate publish + scheduled publish
  - `Facebook Page`: immediate publish + scheduled publish
  - `X/Twitter`: immediate publish only in Phase 1 of the X track
- Reuse the existing lightweight local scheduler for managed scheduling instead of introducing a new queueing system.
- Keep platform-specific implementation choices honest instead of hiding capability gaps behind misleading abstractions.

## Non-Goals

- Supporting personal Facebook or personal Instagram accounts outside the current approved Page / Business / Creator scope.
- Adding X API-based publishing in this phase.
- Supporting X scheduled posting in this phase.
- Adding comments, analytics, drafts UI, campaign management, approval workflows, or inbox/messaging capabilities.
- Building a distributed job runner, worker service, or remote queue.
- Rewriting the whole CLI into a plugin architecture.
- Making every platform share a single lowest-common-denominator post model internally.

## Scope

In scope:

- Real media publishing for Instagram using the current `sau instagram ...` commands.
- Real media publishing for Facebook Pages using the current `sau facebook ...` commands.
- Managed-scheduler-backed scheduling for Instagram and Facebook, with the CLI preserving a single `--schedule` contract.
- New `sau x ...` commands for login, check, text posting, image posting, and video posting.
- Browser session persistence for X in the same style as the other browser-driven platforms.
- Adapter-level tests, CLI contract tests, scheduler tests, and documentation updates.

Out of scope:

- Any inbox / direct-message support.
- Cross-post orchestration to multiple platforms in one command.
- Media transformation pipelines such as auto-transcoding, cover generation, or OCR.
- Browser automation for Facebook or Instagram as the default path. Those remain API-first in this phase.
- X thread composition, polls, Spaces, community posts, or account management features beyond login/check.

## Sub-Project Decomposition

### 1. Facebook Page Publisher

This sub-project completes the existing `facebook` CLI branch. It keeps:

- `sau facebook login`
- `sau facebook check`
- `sau facebook upload-video`
- `sau facebook upload-note`

The implementation changes from “validate state then raise capability error” to “validate state, upload media, publish, and report a real result”.

Required content support:

- single-image Page photo post
- multi-image Page photo post
- Page video publish

Required scheduling support:

- immediate publish
- scheduled publish

Phase 2 standardizes Facebook scheduling on the local managed scheduler for every supported Facebook content type. Native Facebook scheduling is explicitly out of scope for this phase, even if some downstream endpoints expose a scheduling field.

### 2. Instagram Publisher

This sub-project completes the existing `instagram` CLI branch. It keeps:

- `sau instagram login`
- `sau instagram check`
- `sau instagram upload-video`
- `sau instagram upload-note`

Required content support:

- single-image post
- carousel post
- video publish

Required scheduling support:

- immediate publish
- scheduled publish

Phase 2 standardizes Instagram scheduling on the local managed scheduler for every supported Instagram content type. Native Instagram scheduling is explicitly out of scope for this phase.

### 3. X Publisher

This sub-project adds a new browser-automation-first CLI branch:

- `sau x login`
- `sau x check`
- `sau x post-text`
- `sau x post-images`
- `sau x post-video`

Required content support:

- pure text post
- text + one or more images
- text + one video

Required scheduling support:

- not supported in this phase

The Phase 1 X objective is parity with the repository’s browser-driven mainline style: one account file, one login command, one check command, and direct posting commands that operate on local files.

## User-Facing CLI Contract

### Instagram and Facebook

The existing Instagram and Facebook contracts remain stable:

```bash
sau instagram login --account <account_name>
sau instagram check --account <account_name>
sau instagram upload-video --account <account_name> --file <video> --title "<title>" --desc "<desc>" --tags a,b --schedule "2026-04-01 20:00"
sau instagram upload-note --account <account_name> --images a.jpg b.jpg --title "<title>" --note "<note>" --tags a,b --schedule "2026-04-01 20:00"

sau facebook login --account <account_name> [--page-id <page_id>]
sau facebook check --account <account_name>
sau facebook upload-video --account <account_name> --file <video> --title "<title>" --desc "<desc>" --tags a,b --schedule "2026-04-01 20:00"
sau facebook upload-note --account <account_name> --images a.jpg b.jpg --title "<title>" --note "<note>" --tags a,b --schedule "2026-04-01 20:00"
```

The behavioral change is in execution, not syntax:

- immediate publish should actually publish
- scheduled publish should enqueue to the managed scheduler and later publish successfully

### X

New CLI contract:

```bash
sau x login --account <account_name>
sau x check --account <account_name>
sau x post-text --account <account_name> --text "hello world"
sau x post-images --account <account_name> --images a.jpg b.jpg --text "launch post"
sau x post-video --account <account_name> --file clip.mp4 --text "launch clip"
```

X intentionally does not reuse `upload-note`:

- X is post/tweet-centric, not note-centric
- a dedicated `post-*` vocabulary is clearer and avoids forcing X into an Instagram/Facebook naming model

X content limits in this phase:

- `post-text`: non-empty `--text` is required
- `post-images`: 1 to 4 images, `--text` is optional and may be empty
- `post-video`: exactly 1 video file, `--text` is optional and may be empty

### Parameter Conventions

Instagram / Facebook preserve the current conventions:

- video posts use `title + desc + tags`
- image posts use `title + note + tags`
- `--schedule` uses `%Y-%m-%d %H:%M`

X uses a tighter text-first contract:

- `post-text` uses `--text`
- `post-images` uses `--images ... --text`
- `post-video` uses `--file ... --text`

No X command supports `--schedule` in this phase.

## Architecture

The architecture extends, rather than replaces, the current Phase 1 structure.

The main boundaries remain:

- `sau_cli.py`: user-facing command parsing and request construction
- `uploader/meta_api/`: shared Meta auth and API helpers
- `uploader/instagram_uploader/`: Instagram-specific publish behavior
- `uploader/facebook_uploader/`: Facebook Page-specific publish behavior
- `uploader/publish_scheduler/`: local scheduler and due-job dispatch

Phase 2 adds one new browser platform boundary:

- `uploader/x_uploader/`: X login, check, and posting implementation

The design deliberately avoids creating a large “universal post publisher” abstraction. The platforms have different publish mechanics:

- Meta APIs are resource- and token-driven
- X is browser-session- and DOM-driven

What should be shared is small and explicit:

- common request/result dataclasses where that genuinely reduces duplication
- common runtime-path helpers
- common error normalization categories
- scheduler payload conventions

## Module Boundaries

### `sau_cli.py`

Responsibilities:

- register new `x` subcommands
- keep the existing `instagram` / `facebook` CLI contracts stable
- translate CLI args into typed request objects
- own schedule policy selection for supported platforms
- route immediate publish directly into adapters
- route scheduled Instagram/Facebook requests into the managed scheduler
- print stable human-readable success/failure messages

`sau_cli.py` should not absorb more platform-specific publish logic than it already holds. The Phase 2 work should continue pushing platform behavior into adapter modules, not inlining new API/browser branches into the CLI dispatcher.

### `uploader/meta_api/`

Responsibilities:

- preserve and extend Meta auth helpers
- add the Graph API helpers needed for real Instagram/Facebook media publishing
- normalize Graph API response-shape and HTTP failures into adapter-friendly exceptions

This module should remain shared infrastructure. It should not learn CLI semantics or scheduler semantics.

### `uploader/instagram_uploader/`

Responsibilities:

- validate account state for publish eligibility
- map `InstagramVideoUploadRequest` and `InstagramNoteUploadRequest` into Graph API flows
- emit real publish results instead of capability placeholders

Scheduling rule:

- the adapter only owns immediate publish
- if it receives a future `publish_date`, that is an invalid call path and should surface as `schedule_error`, because scheduling is handled above the adapter

### `uploader/facebook_uploader/`

Responsibilities:

- validate Facebook Page account state
- map note and video requests into Page photo/video publish flows
- emit real publish results instead of capability placeholders

Scheduling rule:

- the adapter only owns immediate publish
- if it receives a future `publish_date`, that is an invalid call path and should surface as `schedule_error`, because scheduling is handled above the adapter

### `uploader/publish_scheduler/`

Responsibilities:

- persist scheduled jobs
- dispatch due jobs back into the platform adapters
- track status transitions and last error

The scheduler should remain “small local runner + SQLite store”. It should not grow worker-leasing, cron management, or remote queue features.

### `uploader/x_uploader/`

Responsibilities:

- own X login and account validation
- own browser session persistence for X
- own text/image/video posting automation
- normalize browser/runtime failures into `CliOperationError`

This should be independent from the Meta publishing path.

## Account and Credential Model

Phase 2 keeps the one-account-file-per-platform rule.

Expected runtime files:

- `cookies/instagram_<account_name>.json`
- `cookies/facebook_<account_name>.json`
- `cookies/x_<account_name>.json`

Instagram and Facebook keep structured JSON account state with tokens and target metadata.

X uses a browser session storage-state file in the same spirit as the existing TikTok and domestic browser-driven platforms.

### Instagram Account State

Must continue to include:

- access token
- expiry information
- granted scopes
- resolved Instagram user id
- username
- account type

May be extended with:

- publish capability metadata
- last validated target metadata

### Facebook Account State

Must continue to include:

- user access token
- page access token
- page id
- page name
- granted scopes
- expiry information

May be extended with:

- page publish capability metadata

### X Account State

Should follow the browser-platform pattern:

- stored at `cookies/x_<account_name>.json`
- created by `sau x login`
- validated by `sau x check`
- refreshed on successful posting where session state changed

The design does not require a structured JSON schema for X beyond what browser session persistence needs.

`sau x check` must verify all of the following:

- the storage-state file exists
- the session can load X without hitting a login wall
- the account can reach a compose surface suitable for posting

## Publish Data Model

Phase 2 should extend `uploader/overseas_common.py` instead of scattering more request models inside `sau_cli.py`.

Required request models after this phase:

- existing Instagram request types
- existing Facebook request types, moved fully into a shared/common module if not already there
- new X request types:
  - `XTextPostRequest`
  - `XImagePostRequest`
  - `XVideoPostRequest`

Common principles:

- keep paths as `Path`
- keep schedule as `datetime | int` for the existing scheduler contract where relevant
- keep explicit `account_name`
- represent tags as already-parsed `list[str]`

The request models do not need to be unified into a single cross-platform `PostRequest`. That abstraction would be broader than the actual stable shared semantics.

## Scheduling Design

### Instagram and Facebook

`--schedule` remains supported for both platforms.

The execution model is:

1. CLI parses local schedule time.
2. Existing timezone normalization and DST validation remain in force.
3. CLI treats every scheduled Instagram/Facebook request as a managed scheduler job.
4. The scheduler later dispatches back into the same adapter with `publish_date=0`.

Phase 2 scheduling matrix:

- `instagram upload-video` -> managed scheduler
- `instagram upload-note` -> managed scheduler
- `facebook upload-video` -> managed scheduler
- `facebook upload-note` -> managed scheduler

The managed scheduler is the only scheduling path for Meta platforms in this phase.

### X

No `--schedule` support in this phase.

CLI behavior for X should make this explicit by not exposing the flag on X post commands.

## Error Handling

Phase 2 should preserve the current `CliOperationError` categories:

- `auth_error`
- `capability_error`
- `publish_error`
- `schedule_error`

Required interpretation:

- `auth_error`: invalid or expired session/token, login required, callback/token exchange failures
- `capability_error`: account type or target cannot perform the requested operation
- `publish_error`: media upload, platform submit, browser interaction, or final post-creation failure
- `schedule_error`: invalid schedule request or scheduler-path failure that should be surfaced as scheduling-specific

Important rule:

- once Instagram/Facebook real publish is implemented, “local file publish not implemented” must stop being the steady-state adapter answer
- capability errors should represent actual capability problems, not placeholders for unfinished code

## Platform-Specific Behavior

### Instagram

Phase 2 Instagram behavior should support:

- one image -> single-image publish
- two to ten images -> carousel publish
- one video -> video publish

Caption construction keeps the current Phase 1 mapping:

- `title`
- blank line
- `note` or `desc`
- blank line
- `#tag1 #tag2`

### Facebook Page

Phase 2 Facebook behavior should support:

- one image -> single-photo Page post
- multiple images -> multi-photo Page post
- one video -> Page video post

Caption construction keeps the current Phase 1 mapping.

### X

Phase 1 X behavior should support:

- plain text post
- text with image attachments
- text with one video attachment

X content rules in this phase:

- image posts allow 1 to 4 images
- media posts may omit text
- text-only posts require non-empty text

The design does not require hashtags, mentions, threads, quoting, or polls as separate first-class CLI concepts. They can be embedded in `--text`.

## Testing Strategy

The implementation plan should produce tests in three layers:

### 1. CLI Contract Tests

- parser coverage for all new X commands
- no regression to Instagram/Facebook CLI contracts
- explicit checks that X does not accept `--schedule`

### 2. Adapter Tests

- Instagram publish-path tests for media mapping, publish success, and failure normalization
- Facebook publish-path tests for media mapping, publish success, and failure normalization
- X uploader tests for login/check path, text posting path, image posting path, and video posting path using mocked browser interactions where appropriate

### 3. Scheduler Tests

- scheduled Instagram/Facebook jobs dispatch correctly into the completed adapters
- managed scheduling remains deterministic and preserves existing status bookkeeping
- no regression to DST ambiguity/nonexistent local time rejection

## Documentation Impact

Phase 2 requires updates to:

- `README.md`
- `docs/CLI.md`
- `docs/install.md`
- `docs/update.md`

Required documentation changes:

- stop describing Instagram/Facebook publish as only a contract/scheduler placeholder once real publish is implemented
- add `sau x ...` commands
- describe X runtime prerequisites and account/login flow
- describe the exact Phase 2 capability matrix and remaining non-goals

## Constraints and Guardrails

- Keep `conf.py` runtime-only and ignored; do not plan around committing local runtime config.
- Do not regress already completed domestic CLI paths.
- Do not rewrite already-stable TikTok or domestic browser flows unless tests prove a shared-path regression.
- Do not over-abstract Meta and X into a fake common publisher layer.
- Prefer small, focused helpers and adapter boundaries over more logic inside `sau_cli.py`.

## Implementation Planning Guidance

The follow-up implementation planning should keep this spec decomposed into platform-specific task groups, even if the final plan is stored as one document.

The task order should be:

1. shared request/runtime/client scaffolding needed by real Meta publish
2. Facebook real publish
3. Instagram real publish
4. X browser uploader and CLI
5. scheduler and docs alignment
6. final regression verification

This order keeps existing Instagram/Facebook CLI contracts honest first, then adds the brand-new X platform on top of the stabilized foundation.
