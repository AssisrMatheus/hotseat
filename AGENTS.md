# Hotseat — agent guide

Hotseat is a [Decky Loader](https://github.com/SteamDeckHomebrew/decky-loader) plugin that gives the
people sharing one Steam account on one machine their own save files. It swaps each managed game's
save folders between profiles and keeps every session in a local git history, so any save can be
rolled back.

This file loads on every task. It holds the short form of how we work and routes to `docs/` for
the rest. The conventions are adapted from Périmètre's
[`ai-toolkit`](https://github.com/perimetre/ai-toolkit) (`PRINCIPLES.md` and the `app-best-practices`
skill). That toolkit targets Next.js apps; this file keeps the parts that carry over and says where
we depart.

## Read first

1. **[`docs/invariants/index.md`](docs/invariants/index.md) before planning any change.** These are
   the save-safety promises the owner decided. **Rule:** an agent never edits, reinterprets or
   removes an invariant, and never writes code that breaks one. When a task conflicts with one, or
   is ambiguous against one, stop and tell the user which invariant and why, before writing code.
2. [`docs/architecture.md`](docs/architecture.md) for how the pieces fit: frontend, backend, core,
   the launch wrapper, where state lives.
3. Upstream before memory. Decky's API moves; read the installed types instead of recalling them:
   `node_modules/@decky/ui/dist/` (Steam client globals, components), `node_modules/@decky/api/`
   (`callable`, `toaster`, events), and `decky.pyi` (backend module). Template and docs:
   <https://github.com/SteamDeckHomebrew/decky-plugin-template>, <https://wiki.deckbrew.xyz/plugin-dev/getting-started>.
   Ludusavi's CLI and JSON schema: <https://github.com/mtkennerly/ludusavi/tree/master/docs>.

## The repo

| Path | Owns |
| --- | --- |
| `src/` | Frontend (TypeScript/React, runs inside Steam's UI). Panel, game lifecycle hooks, RPC client. |
| `main.py` | Decky backend entry. A thin transport adapter: parses arguments, calls `hotseat.*`, maps results. |
| `py_modules/hotseat/` | The core, plain Python stdlib. Steam paths, state, vault, swap engine, discovery. No `decky` import, so it runs in tests and in the CLI. |
| `bin/hotseat` | CLI and Steam launch wrapper (`hotseat run -- %command%`). Uses the same core. |
| `tests/` | Python unit tests for the core (`unittest`, stdlib only). |
| `docs/` | Invariants, architecture, decisions. |

Dependency direction: `src/` → (RPC) → `main.py` → `hotseat`; `bin/hotseat` → `hotseat`. The core
never imports `decky` or anything from `src/`.

## Commands

```bash
pnpm install          # pnpm only (Rule)
pnpm build            # rollup → dist/index.js
pnpm lint             # eslint (typescript-eslint strictTypeChecked)
pnpm format           # prettier
pnpm typecheck        # tsc --noEmit
pnpm test             # node --test on src/**/*.test.ts, then python unittest on tests/
pnpm i18n             # compile messages/*.json into src/paraglide/ (build, lint, typecheck run it)
```

Task-completion line, run before you call anything done: `pnpm check` (lint, format check,
typecheck, both test suites) and `pnpm build`.

Deploy to a local Decky install for a manual test: see [`docs/development.md`](docs/development.md).

## Conventions

Markers follow the toolkit: **Rule** is non-negotiable, **Default** is how we do it unless there is
a stated reason not to, **Consider** is a judgment call.

### Everywhere

- **Rule: no save byte is lost.** Anything that deletes, moves or overwrites a file under a live
  save root goes through the swap engine, which commits first and verifies. Never write a shortcut
  around it, in any layer. → `docs/invariants/save-safety.md`
- **Rule: never weaken, skip or delete a test, or bypass a hook (`--no-verify`), to get green.** A
  test the code can't pass is a finding: report it.
- **Rule: never disable or ignore a lint or type rule to get green.** Fix the code. A genuinely
  right suppression is next-line, names the rule, and gives a `--` reason.
- **Default: comments say why, not what.** A surprising line without a reason is a finding.
- **Default: every TODO names an owner or a condition**: `# TODO[owner]: drop when Decky exposes X`.
- **Default: named constants for thresholds** (timeouts, retention counts, size limits) in a
  module's constants block, never a bare number in a conditional.
- **Default: a fixed bug lands with the test that would have caught it.**
- **Default: upstream first.** Don't restate Decky or Ludusavi docs in code comments or `docs/`;
  link them and record only our delta and its reason.

### Errors are values (both languages)

The toolkit's errors-as-values convention, applied across the Decky RPC boundary.

- **Default:** success is `{ "ok": True, ...data }`; failure is an error **without** an `ok` key.
  Narrow by the presence of `ok` (`'ok' in result`), never by its value. Never return
  `{ ok: false }`: an object that has the key reads as success under the one-line check.
- **Python core:** functions return a result dict or raise a domain error (subclass of
  `HotseatError` in `hotseat/errors.py`, each with a stable `name`). Pass the underlying failure as
  `raise X(...) from e`; don't flatten it into the message.
- **`main.py` is the transport adapter** and the only layer that turns a raised `HotseatError` into
  a plain value `{ "error": name, "message": ... }` for the frontend. Unexpected exceptions are
  logged with a traceback and returned as `{ "error": "UnexpectedError", ... }`; the frontend never
  sees a Python stack.
- **Rule: never `instanceof` a value that crossed the RPC boundary.** Branch on `error` (the name).
- A `try/except` that returns `None` and swallows the error is a finding.

### TypeScript (frontend)

- **Rule: validate everything that comes back from the backend with Zod** (`src/api.ts`) before the
  UI uses it. No `as` on RPC results, no `any`. Variadic loggers take `unknown[]`.
- **Default:** `type`, not `interface` (lint-enforced); no `enum` (use `as const` objects or literal
  unions); `satisfies` for lookup tables so a missing key fails the build.
- **Default:** branch on an external value with three or more cases through a
  `satisfies Record<Union, …>` map, narrowed with a Zod schema first, with an explicit fallback.
- **Default:** functions over classes. Components stay small; Decky's `@decky/ui` components are the
  UI kit (the toolkit's UI SDK rules don't apply inside Steam's client).
- **Rule: every user-visible string is a message**, alt text, `aria-label` and placeholders
  included: `m.key({ params })` from Paraglide JS (<https://paraglidejs.com>). Messages live in
  `messages/en.json` and `messages/pt-BR.json`; `src/paraglide/` is generated by `pnpm i18n` and
  never edited. A new message lands in every locale in the same change (`src/i18n.test.ts` checks).
- **Default:** counts use plural variants (`local countPlural = count: plural`), never "folder(s)";
  no sentence is built by concatenating messages.
- **Default:** the locale follows Steam's client language (`src/i18n.ts`). The base locale shows
  the backend's own error message; other locales show a translated summary with it as details.

### Python (backend and core)

The toolkit has no Python delta, so: follow PEP 8 and these.

- **Rule: the core is stdlib only.** Decky ships its own Python; a third-party import breaks the
  plugin on a real Deck. Anything outside stdlib needs an entry in `docs/decisions.md` first.
- **Default:** target Python 3.11 syntax (Decky's bundled interpreter). No `type X = ...`
  statements, no PEP 695 generics.
- **Default:** type hints on every public function; `TypedDict` / `dataclass(frozen=True)` for
  shapes; `pathlib.Path` for paths.
- **Default:** subprocesses use an argument list, never `shell=True`, and always a timeout from a
  named constant.
- **Default:** logging through the module logger (`logging.getLogger("hotseat")`), never `print`
  outside `bin/hotseat`'s user-facing output. `main.py` wires it to `decky.logger`.

### Tests

- **Default:** pin the promise, not the implementation. The test name states the guarantee, so a
  failure reads as a broken one: `test_swap_never_deletes_live_files_before_commit`.
- **Default:** fakes over mocks. Core tests run against a temporary fake Steam root built by
  `tests/fixtures.py`, a real git binary and real files; nothing on the host machine is read.
- **Rule:** every invariant in `docs/invariants/` has at least one test, named in the invariant file.

## Where this project departs from the toolkit

Each line names the reason. An unjustified divergence is a finding.

- **Shared lint configs:** `@perimetre/eslint-config-*` and `@perimetre/prettier-config` live on
  GitHub Packages and need an org token. `eslint.config.mjs` and `.prettierrc.json` mirror their
  key settings (typescript-eslint `strictTypeChecked` + `stylisticTypeChecked`, `type` over
  `interface`, inline type imports, single quotes, no trailing commas, organize-imports) so the repo
  builds anywhere.
- **Test runner:** Node's built-in runner with type stripping, not Bun. pnpm 12 records `bun` as the
  project's package manager when it is added as a devDependency, which breaks the pnpm-only rule,
  and Node is already required to build. The TS tests are pure logic, so no DOM runner is needed.
  **Consider** Bun again if component tests are added.
- **No husky/lint-staged/commitlint yet.** Single-developer repo with no remote. Commits still follow
  Conventional Commits.
- **No Sentry, no Next.js-specific topics** (RSC, caching, SEO, images): not applicable to a plugin
  running inside Steam's client.
- **Paraglide JS, not next-intl**, for translations: next-intl needs Next.js. The toolkit's i18n
  rules (every string translated, typed messages, ICU-style plurals, `messages/<locale>.json`)
  still apply.

## Documentation

| You are changing… | Read first |
| --- | --- |
| Anything that copies, moves or deletes save files | `docs/invariants/save-safety.md`, `py_modules/hotseat/swap.py` |
| Where saves are found (Ludusavi, session diff, agent) | `docs/architecture.md` → Discovery |
| The RPC surface between `src/` and `main.py` | `docs/architecture.md` → RPC, `src/api.ts` |
| The launch wrapper | `docs/architecture.md` → Launch wrapper |
| A dependency, a new tool, a design decision | `docs/decisions.md` |
| Any user-visible text | `messages/*.json`, `src/i18n.ts` |
| A generated file | `docs/architecture.md` → Generated files |

## Commits

- Conventional Commits (`feat(core): …`, `fix(ui): …`, `docs: …`). Scope is the area: `core`,
  `backend`, `ui`, `cli`, `docs`, `build`.
- Commit often, in small steps that each pass `pnpm check`. No remote is configured; never add one
  or push unless the owner asks.
- Never commit secrets, a real save file, or anything under a real Steam directory. Test fixtures
  are synthetic.
