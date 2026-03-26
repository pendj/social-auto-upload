# Overseas Platform Phase 1 Design

## Summary

This spec defines the first overseas-platform expansion for the mainline `sau` CLI in `/root/social-auto-upload`.

Phase 1 targets three platforms:

- `tiktok`
- `instagram`
- `facebook`

The product goal is to support brand-publishing workflows for overseas distribution while preserving the current mainline operating model:

- one unified CLI entrypoint: `sau`
- one account file per platform and account name
- one shared metadata contract for video and image posts
- one shared `--schedule` flag with platform-specific execution behind the scenes

The approved direction is:

- `TikTok`: browser automation first
- `Instagram Business/Creator`: API first
- `Facebook Page`: API first

The system should not attempt to make all three platforms internally identical. It should present a stable user-facing CLI while allowing each platform adapter to choose the most reliable implementation strategy.

## Goals

- Add mainline `sau` support for overseas brand-publishing workflows.
- Keep the repository root as the default runtime working directory.
- Preserve the current mainline style: `login`, `check`, upload commands, runtime account files, and a unified metadata model.
- Support the user-selected Phase 1 scope:
  - `TikTok`: login, check, video upload
  - `Instagram`: login, check, video upload, image post upload, scheduled publish
  - `Facebook Page`: login, check, video upload, image post upload, scheduled publish
- Reuse the existing TikTok browser uploader where practical instead of rewriting it from scratch.
- Create a clean boundary for future overseas platforms without forcing an unnecessary repository-wide refactor now.

## Non-Goals

- Supporting personal Facebook or personal Instagram accounts in Phase 1.
- Guaranteeing TikTok image-post support in Phase 1.
- Building a UI-based campaign manager, material center, or approval workflow.
- Building a distributed job system or heavy scheduler infrastructure.
- Adding LinkedIn, X, YouTube, or Threads in this phase.
- Normalizing every platform-specific publishing feature behind a single lowest-common-denominator abstraction.

## Scope

Phase 1 is intentionally narrow enough to produce a single implementation plan.

In scope:

- Extend `sau` with `tiktok`, `instagram`, and `facebook` subcommands.
- Add runtime account handling for the three platforms.
- Add a shared request model for:
  - video publish
  - image post publish
  - scheduled publish
- Add a Meta shared authentication/session layer used by both Instagram and Facebook.
- Add a lightweight managed scheduler for platforms or content types that should not rely on native platform scheduling.
- Add tests for CLI contract, account validation, scheduler behavior, and adapter-level error handling.

Out of scope:

- Bulk multi-account publishing orchestration.
- Cross-platform content transformation.
- Rich media libraries or storage services.
- Advanced analytics, callbacks, or comment-management features.

## User-Facing CLI Contract

The main entrypoint remains `sau`.

Phase 1 commands:

```bash
sau tiktok login --account <account_name>
sau tiktok check --account <account_name>
sau tiktok upload-video --account <account_name> --file <video> --title "<title>" --desc "<desc>" --tags a,b --schedule "2026-03-30 20:00"

sau instagram login --account <account_name>
sau instagram check --account <account_name>
sau instagram upload-video --account <account_name> --file <video> --title "<title>" --desc "<desc>" --tags a,b --schedule "2026-03-30 20:00"
sau instagram upload-note --account <account_name> --images a.jpg b.jpg --title "<title>" --note "<note>" --tags a,b --schedule "2026-03-30 20:00"

sau facebook login --account <account_name>
sau facebook check --account <account_name>
sau facebook upload-video --account <account_name> --file <video> --title "<title>" --desc "<desc>" --tags a,b --schedule "2026-03-30 20:00"
sau facebook upload-note --account <account_name> --images a.jpg b.jpg --title "<title>" --note "<note>" --tags a,b --schedule "2026-03-30 20:00"
```

Parameter conventions remain aligned with the current domestic mainline:

- video uploads use `title + desc + tags`
- image posts use `title + note + tags`
- `--schedule` uses `%Y-%m-%d %H:%M`

Platform-specific mapping is allowed internally:

- `instagram upload-video` maps to the platform's supported video publishing flow
- `instagram upload-note` maps to single-image or multi-image posting
- `facebook upload-video` maps to Page video/Reels behavior selected by the adapter
- `facebook upload-note` maps to image-based Page publishing

TikTok image-post support is not part of the required Phase 1 contract.

## Architecture

The architecture should preserve the existing `sau` top-level entrypoint while introducing a dedicated overseas adapter layer.

The CLI must remain the single user-facing contract in [sau_cli.py](/root/social-auto-upload/sau_cli.py). It should continue to parse arguments, validate user input, and translate commands into typed request objects. It should not accumulate platform-specific authentication flows, HTTP client logic, scheduler logic, or browser-automation branching in-line. That work belongs in dedicated modules.

The system divides into three implementation families:

- TikTok browser adapter
- Meta shared API foundation
- Lightweight scheduling layer

TikTok should reuse the existing browser automation code in [uploader/tk_uploader/main_chrome.py](/root/social-auto-upload/uploader/tk_uploader/main_chrome.py) instead of replacing it with a full API-first rewrite. Instagram and Facebook should share one Meta authentication/session foundation because they depend on the same application model, token lifecycle, and target-resource discovery. The scheduling layer should sit beside adapters, not inside them, so the CLI can preserve a single `--schedule` contract while adapters choose either native scheduling or managed scheduling.

This architecture is intentionally not a full repository-wide plugin system. It only introduces the minimum additional structure needed to keep Phase 1 reliable and plannable.

## Module Boundaries

`sau_cli.py`

- register new `tiktok`, `instagram`, `facebook` subcommands
- build typed request objects
- resolve account names and runtime paths
- select immediate vs scheduled execution flow

`uploader/meta_api/`

- OAuth-related entrypoints and callback helpers
- token persistence and refresh
- target discovery for Facebook Pages and Instagram Business/Creator resources
- shared HTTP client helpers
- Meta API error normalization

`uploader/instagram_uploader/`

- Instagram-specific capability checks
- video publishing adapter
- image-post publishing adapter
- adapter-level mapping from mainline metadata contract to Instagram API payloads

`uploader/facebook_uploader/`

- Facebook Page-specific capability checks
- video publishing adapter
- image-post publishing adapter
- adapter-level mapping from mainline metadata contract to Facebook payloads

`uploader/tk_uploader/`

- existing TikTok browser login and video upload behavior
- a mainline wrapper layer that exposes it through `sau`

`uploader/publish_scheduler/`

- local job persistence
- due-job execution
- retry bookkeeping
- status transitions

The most important boundary is that Meta authentication and token lifecycle logic must not be duplicated across Instagram and Facebook modules.

## Account and Credential Model

The repository should preserve the current mainline idea that one `account_name` maps to one runtime state file per platform.

Expected file patterns:

- `cookies/tiktok_<account_name>.json`
- `cookies/instagram_<account_name>.json`
- `cookies/facebook_<account_name>.json`

TikTok account files continue to store browser session state.

Instagram and Facebook account files should store structured API runtime state, including:

- access token
- expiry information
- granted scopes
- target identifiers
- target display names
- publish mode metadata

Instagram account state should include the resolved publishing target for the approved Business/Creator account.

Facebook account state should include the resolved publishing target for the approved Page.

This account model is deliberately compatible with the current CLI behavior: `login` prepares runtime state, `check` validates runtime state, and publish commands fail early when the runtime state is incomplete or expired.

## Authentication Design

TikTok authentication remains browser-based in Phase 1.

Instagram and Facebook should use a shared Meta login flow. The system should implement one Meta authorization/session layer that can:

- start login
- receive callback data
- exchange or store tokens
- discover managed Pages and associated Instagram Business/Creator resources
- write platform-specific runtime account files

User-visible command semantics remain simple:

- `sau instagram login --account <name>`
- `sau facebook login --account <name>`

Internally, both commands may go through the same Meta app and shared login machinery, then persist different target state depending on which platform command the user invoked.

The `check` command must validate more than token presence. It must verify:

- account file exists
- token is still usable
- required target resource identifiers are present
- platform-specific publish prerequisites are satisfied

## Scheduling Strategy

The CLI keeps one user-facing flag: `--schedule`.

Internally, scheduling is split into two strategies:

- `native`: publish is scheduled using platform-native support
- `managed`: the repository stores a local job and publishes later

Phase 1 design assumption:

- `Instagram`: default to `managed`
- `Facebook`: prefer `native` where the adapter has a clear supported path, otherwise use `managed`
- `TikTok`: use the existing or minimally extended browser flow available through the adapter

This keeps the CLI contract stable without forcing every platform to expose the same scheduling mechanism.

The initial scheduler should be intentionally small:

- local persistence in JSON or SQLite
- statuses: `pending`, `running`, `success`, `failed`
- retry count
- due-job runner

The scheduler is not meant to become a generic distributed background-job system in Phase 1.

## Data Flow

Immediate publish flow:

1. User invokes `sau <platform> upload-...`
2. CLI parses arguments and validates files and schedule format
3. CLI resolves `<platform>_<account_name>` runtime state
4. Adapter performs capability and authentication checks
5. Adapter publishes immediately
6. CLI returns normalized success or failure output

Managed schedule flow:

1. User invokes `sau <platform> upload-... --schedule "..."`
2. CLI parses arguments and chooses scheduling mode
3. If the platform/content type uses `managed`, the system persists a scheduled job containing:
   - platform
   - account name
   - content type
   - input file paths
   - normalized metadata
   - scheduled timestamp
4. A due-job runner loads the job at execution time
5. The runner reloads the account file and input paths
6. The platform adapter performs the real publish call
7. The job status is updated

This flow keeps scheduled publishing recoverable and inspectable without requiring an external service in Phase 1.

## Error Handling

The CLI should normalize platform-specific failures into a small number of actionable categories:

- `auth_error`
- `capability_error`
- `publish_error`
- `schedule_error`

Examples:

- missing or expired token
- missing target Page or Instagram business account identifier
- unsupported content type in current phase
- invalid media path
- API rejection
- browser automation failure
- scheduler persistence failure

User-facing errors must include:

- platform
- action
- account name
- whether retry is reasonable
- the next recommended operator action

Examples:

- `instagram upload-note failed: missing publishing target, rerun sau instagram login`
- `facebook upload-video failed: account token expired, rerun sau facebook login`
- `tiktok upload-note failed: unsupported in phase 1`

Raw transport exceptions should not be surfaced as the primary CLI message.

## Testing Strategy

Phase 1 requires tests at four layers.

CLI contract tests:

- new subcommands exist
- arguments parse correctly
- required/optional flags match the spec
- unsupported combinations fail clearly

Adapter and auth-layer unit tests:

- Meta token and target-state validation
- request normalization
- platform capability checks
- error translation

Scheduler tests:

- scheduled job persistence
- due-job execution
- retry transitions
- missing-file handling

Platform smoke tests:

- minimal manual or opt-in integration checks for TikTok, Instagram, and Facebook

The design does not require full real-platform automation in CI. The implementation plan should treat live-platform checks as targeted verification, not baseline automated test coverage.

## Implementation Decomposition

Implementation should be decomposed into one shared contract task, one shared Meta foundation task, and several parallelizable adapter tasks.

Recommended task groups:

1. shared overseas CLI contract
2. Meta auth/session layer
3. TikTok CLI integration
4. Instagram publisher
5. Facebook publisher
6. managed scheduler

Parallelization boundary:

- `shared overseas CLI contract`, `Meta auth/session layer`, and `TikTok CLI integration` can start independently if file ownership is kept clear
- `Instagram publisher` and `Facebook publisher` should build on the Meta foundation
- `managed scheduler` can proceed once the shared request contract is defined

This decomposition is small enough for one implementation plan but still enables parallel agent work later.

## Acceptance Criteria

Phase 1 is complete when all of the following are true:

- `sau tiktok login`
- `sau tiktok check`
- `sau tiktok upload-video`
- `sau instagram login`
- `sau instagram check`
- `sau instagram upload-video`
- `sau instagram upload-note`
- `sau facebook login`
- `sau facebook check`
- `sau facebook upload-video`
- `sau facebook upload-note`

All required commands must:

- honor the runtime account model
- return normalized success/failure output
- support the agreed `--schedule` contract where applicable
- fail clearly when prerequisites are missing

TikTok image-post support is not required for Phase 1 completion.

## Risks and Open Constraints

Known design constraints:

- TikTok official posting APIs are not the default Phase 1 path because official client-review and media-hosting constraints make them a poor initial fit for brand-publishing rollout.
- Instagram should be designed for Business/Creator publishing only.
- Facebook should be designed for Page publishing only.
- Some Facebook content-type scheduling details may require adapter-level fallback to managed scheduling instead of native scheduling.

These are not unresolved TODOs. They are explicit constraints shaping the implementation plan.

## External References

- TikTok Content Posting API overview: `https://developers.tiktok.com/products/content-posting-api`
- TikTok upload/get-started docs: `https://developers.tiktok.com/doc/content-posting-api-get-started-upload-content`
- TikTok direct post reference: `https://developers.tiktok.com/doc/content-posting-api-reference-direct-post`
- Meta Instagram API with Instagram Login collection: `https://www.postman.com/meta/instagram/folder/cif2p4k/instagram-api-with-instagram-login`
- Meta Instagram publish-content collection: `https://www.postman.com/meta/instagram/folder/wnu175n/publish-content`
- Meta Facebook API collection: `https://www.postman.com/meta/facebook/documentation/r56bjfd/facebook-api`
- Meta Facebook Reels publishing collection: `https://www.postman.com/meta/facebook/folder/simabyk/reels-publishing`
