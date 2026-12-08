# M110 — Threat Model & Security Assessment

*Point-in-time review, **refreshed 2026-07-30** against `main` at `v0.2.0b8`, ahead of
the 0.3.0-beta.1 cut. Supersedes the 2026-07-15 review (v0.2.0-beta.1), whose findings
F1–F6 are retained below with their status. Companion to the user-facing
[`SECURITY.md`](../SECURITY.md) (reporting policy). This document is the engineering
assessment: attack surface, findings, pipeline, and tooling.*

> **2026-11-29 — read §8 first.** The November 2026 readability audit found places
> where this text no longer matches the code (v1.0.0-beta.1). The original text is
> kept as the record; each contradicted claim carries an inline *[2026-11: see §8
> Cn]* pointer, and **§8 — 2026-11 corrections** states what is true now. Where the
> code lacks a property this document promises, §8 records it as a **known gap**
> linked to its audit finding; the property is still wanted.

**What changed since the last review:** the **assistant/MCP layer** (item 4 M0 + M0.5
outbox) and the **sky map** landed, and **GitHub Pages publishing** shipped. Two of
those move the threat model rather than merely extending it — for the first time
M110 sends user data to a third party by design (§2.4), and for the first time text
M110 did not author can influence a suggestion the user is invited to accept (F7).

---

## 1. What M110 is, security-wise

A **local, offline-first desktop app** (PySide6 UI over a Qt-free Python engine). It
runs with the **invoking user's own privileges** — no daemon, no elevated helper, no
listening socket. It does not process data on behalf of other users. So the classic
"privileged code execution" worry (a network service parsing attacker input as root)
**does not apply** — there is no privilege boundary to cross upward.

What *does* exist is a **malicious-file boundary**: M110 ingests and parses image and
FITS files from places the user doesn't fully control — an SMB-mounted Seestar, a
DwarfLab SD card, a "Browse to any folder" import, a restored backup. The realistic
threat is **a crafted file that, when imported, makes M110 write or execute something
the user didn't intend** on that user's account. The assessment still centers there.

Since the last review a **second** boundary matters: M110 can now hand library
content to an **external AI client**, and that client's model can hand suggestions
back. Nothing crosses that boundary without the user asking, and nothing the model
returns takes effect without the user accepting it — but "text M110 didn't write,
shown to a user who may act on it" is a new shape, and F7 addresses it.

### Assets
- The user's capture library + `library.toml` / journals (integrity).
- The user's wider account: home dir, autostart/login items, other apps' files
  (a traversal or code-exec bug is a foothold into these).
- **The user's privacy** — what the assistant sends to a model provider, and what
  publishing puts on the public web. Confidentiality is now a first-class asset,
  not just integrity.
- The release artifacts other users download (supply-chain integrity).

### Trust boundaries
| Boundary | Trusted | Untrusted |
|---|---|---|
| **Ingest** | the M110 code, `config.DATA_ROOT` | source folder names, **FITS headers**, file bytes, filenames, on-device sidecars |
| **Network** | the user's request (Add-object, geocode, update-check, publish) | Simbad / Nominatim / GitHub API responses |
| **Restore** | the snapshot manifest the user chose | file contents inside a snapshot *[2026-11: see §8 C8.]* |
| **Assistant** | the user's accept click in the app | **everything the model returns** — proposals, drafted artifacts, tool arguments; and any library text the model read to produce them |
| **Publish** | the user's section/gallery/journal choices | — (outbound only; the risk is over-sharing, not input) |
| **Pipeline** | the maintainer's commits | third-party deps, GitHub Actions, PyPI, **an unpinned git dependency (F8)** |

### Explicitly out of scope (by design)
No server, no auth, no multi-tenant data, **no secrets at rest** (the one remote
publish target delegates auth to the user's own git; the assistant delegates model
access to the user's MCP client — so M110 still holds no credential of any kind). *[2026-11: see §8 C1.]*
Signing/notarization of installers is deferred for the beta (a known, documented
gap — see §5).

---

## 2. Attack-surface walk-through

### 2.1 Network

All user-initiated except the update check, all HTTPS. *[2026-11: see §8 C2.]*

- `updates.py` → `api.github.com/repos/<fixed>/releases`, parsed with `json.loads`;
  version compare via `packaging`; **degrades silently** on any error. Response is
  data, never `eval`'d; no auto-download/execute. Runs on launch, throttled to ~daily,
  **on by default** (Preferences → Updates turns it off). ✅ low risk.
- `planning_config.geocode` → `nominatim.openstreetmap.org` with `urllib.parse.urlencode`
  (query is escaped). Sends the user's typed place name to a third party — a
  **privacy** note, not a vuln; it's an explicit online action.
- `catalog` online enrichment → Simbad via `astroquery`. Note the framing correction
  in this cycle: packaged builds **bundle** astroquery, so the `online` extra is not
  the control a user experiences — explicit invocation is.
- **`publish/ghpages.py` → the user's own GitHub repo.** New since the last review and
  the only path that **uploads user content** (rendered pages, journals, images) to a
  potentially public location. Runs the **system `git`** in argument-vector form
  (`subprocess.run(["git", *args])`, no shell), scoped to a scratch
  `--git-dir`/`--work-tree`; auth is the user's own SSH key or credential helper, so
  **M110 handles no token**. Deliberately never `checkout`/`reset --hard` — the work
  tree is the user's rendered site. Risk here is **over-sharing**, mitigated by the
  publish dialog's section toggles, the finished-only gallery default, and the
  per-object `private: true` opt-out. ✅ no injection surface (no user string reaches
  a shell); the residual is a user-judgment risk, correctly surfaced in the UI.
  **Fixed 2026-11-29 (readability audit R-BACKUP-PUBLISH-2):** the deploy staged the
  output folder with `git add -A`, and the renderer's stale sweep unlinked anything
  under `img/`/`objects/` it hadn't just emitted — both assumed the user-chosen folder
  was M110's alone, so unrelated files in it were deleted or pushed to the (possibly
  public) repo. Now the renderer records what it wrote in `.m110-site.json`, the sweep
  deletes only files a previous render listed (entries escaping the folder are
  ignored), the deploy stages only listed files (`--literal-pathspecs add -f
  --pathspec-from-file`), and a non-empty folder with neither a manifest nor an
  M110-built `index.html` is refused before anything is written.

### 2.2 Subprocess use

The engine is free of `os.system` / `shell=True` / `eval` / `exec` / `pickle`. It does
spawn processes in three places, all argument-vector form: *[2026-11: see §8 C3.]*

- `launch.py` — starts Siril / an external tool on a user-chosen working dir. On macOS
  via `/usr/bin/open -a <bundle> --args -d <dir>` (a signing-context requirement, see
  CLAUDE.md), elsewhere a detached `Popen`. Env is sanitized (`_child_env`) so our
  venv/Qt discovery vars don't poison the child.
- `publish/ghpages.py` — the system `git`, above.
- `assistant/client_config.py` — resolves the server command to advertise; may call
  `shutil.which`. Reads PATH, which an attacker who can already write to the user's
  PATH directories has no need of. ✅ not a finding.

Desktop "Open folder" / external links go through `QDesktopServices.openUrl` on
app-controlled or user-chosen paths. *[2026-11: see §8 C3.]*

### 2.3 File parsing (still the largest untrusted-input surface)

- **FITS** via `astropy.io.fits` — headers drive classification *and* destination
  folders (see F1). Astropy is a maintained scientific lib; header parsing is the hot
  path.
- **Rasters** via **Pillow** (`Image.open` on imported jpg/png/tif) and **tifffile**
  (Siril float TIFs) — see F2/F3.
- **Sky-map rendering** (`skymap.py` → `uranometria`) consumes coordinates M110
  computed from its own catalog and library, not file bytes. Its risk is
  supply-chain, not parsing — see F8.

### 2.4 The assistant (MCP) — new

**Transport.** `assistant/mcp_server.py` speaks MCP over **stdio**; the client spawns
it as a child process and talks over pipes. **No socket is opened, no port is bound** —
nothing on the network or the local machine can reach it except the process that
started it, running as the same user. This is the single most important structural
fact about the feature and it keeps the whole layer out of "network-reachable
surface".

**Read tools resolve by enumeration, not by path.** *[2026-11: see §8 C4; true of the stacking tools since 2026-12-03.]* Reviewed specifically because
model-supplied identifiers reaching a filesystem call is the obvious way this goes
wrong, and it is consistently avoided:

- `saved_plans(name=)` matches against `fieldguide.list_guides()` and then
  **re-anchors and re-checks containment** against `PLANS_DIR` before reading.
- `get_image(slug, which, name=)` resolves through the derived gallery
  (`derived.images_for`), never concatenating model input into a path.
- `get_skill(id)` looks the id up in a list loaded from the package's own
  `skills/*/SKILL.md` glob.
- `plan_stack` / `plan_stackhammer` / `propose_stackhammer_preset` *(added
  2026-12-03, R-X-3)* match `target` against `config.capture_folders()` (the folders
  directly under `Images/`) in `tools/stacking.capture_folder` before any path is
  built from it, and `filter` against the enumerated job names.

So there is no model-controlled arbitrary-file-read, which would otherwise be the
highest-impact bug available here (it would exfiltrate to a third-party model in one
step). ✅ built defensively.

**The write boundary.** M0 was strictly read-only; M0.5 relaxed it precisely: no tool
modifies or deletes anything, and a tool may **create** a file only inside
`.m110_internal_data/assistant/outbox`. *[2026-11: see §8 C5 for the one opt-in second path, `assistant_direct_save`, bounded since 2026-12-03 by its own, larger quota.]* `outbox._resolved_within` resolves **then**
checks containment (the correct order — checking first is how symlink escapes get
through), `safe_name` discards any directory part rather than resolving it, and quotas
(200 files / 2 MB each / 32 MB total) bound a looping model. Nothing in the outbox is
authoritative: the store reads none of it, `backup.py` excludes it, deleting it loses
only pending suggestions.

**The apply path is not reachable from the server.** `assistant/apply.py` is the only
module in the package that calls engine writers, and nothing under `tools/`, nor
`registry`, nor `mcp_server` imports it — asserted by a test in
`test_assistant_registry`. Applying a proposal re-runs its preview against the store
*as it is now* and refuses on drift unless forced. The writable actions are an
allowlist of five (`SAFE_WRITE_ACTIONS`), of which three have handlers today
(`set_weights`, `set_pins`, `append_journal`). *[2026-11: see §8 C6.]* ✅ the read-only-server claim survives
the outbox.

**Input validation.** `registry._validate` is a hand-rolled subset of JSON Schema
(types, `required`, `enum`, integer bounds, `additionalProperties: false`), applied to
every call before dispatch. Adequate for the authored schemas; `jsonschema` is in the
dev extra so tests assert the schemas are themselves legal. Worth remembering it is a
*subset* — a future schema using a keyword it doesn't implement (`pattern`,
`minLength`, nested `items`) would be silently unenforced. Not a finding today; a
maintenance hazard worth a test if the schemas get richer. *[2026-11: see §8 C7.]*

**Egress.** `serialize.py` is the one place engine values become JSON, and it
deliberately strips absolute paths (store-relative or basename) so the user's home
directory doesn't leak into model context. `vision.py` renders images to **in-memory**
JPEG — explicitly not `webexport.export_for_sharing`, which would write to disk. The
material privacy fact is not a leak but the design: **what the tools return goes to
whatever model the client uses**, which is disclosed before connecting
(`client_config.DISCLOSURE`) and in `SECURITY.md`.

**Editing another app's config.** `client_config.write_desktop_config` copies the
existing file to `<name>.m110-backup` first, refuses a file that doesn't parse as a
JSON object rather than overwriting it, and read-merges under a single `m110` key. ✅
appropriate care for touching a file M110 doesn't own.

### 2.5 Restore

*Rewritten 2026-12-03 (R-BACKUP-PUBLISH-8). The 2026-07 text said restore
"byte-copies files from the snapshot dir … so the classic zip-slip traversal doesn't
apply". That described a single-module `backup.py` and was wrong about the shape: see
§8 C8 for the gap as found.*

Restore is the `backup/` package: two formats (`mirrored`, a hardlinked tree per
snapshot; `pooled`, content-addressed objects plus a gzipped manifest), on a local
folder or an `s3://` bucket. No tar/zip is extracted, but **each format restores by
joining a manifest key to the target**, and a manifest is data read from the
destination. That is the zip-slip shape, carried by the manifest instead of an
archive, so the manifest is treated as untrusted input at the writer (the F1/F9
lesson):

- `backup/contain.py` is the rule: a key must be a plain forward-slash relative path
  with no empty, `.` or `..` segment (and no drive or backslash on Windows).
  `mirrored.restore`, `pooled.restore` and both `preview_restore`s split the selected
  keys with it **before any join**; refused keys are returned as `refused`, never
  written, and the restore dialog reports the count. The rest of the selection is
  restored. `restore_into_store` (target `config.DATA_ROOT`) goes through the same
  two functions.
- In `mirrored`, the same key is also the *source* path under the snapshot dir, so
  the check closes a read from outside the snapshot as well.
- In `pooled`, the object name from the manifest is joined into the object key
  (`objects/ab/cd/<sha>`); a name that is not 64 hex characters is reported as
  `missing` rather than joined.
- The stdlib `restore.py` that `recovery.py` writes into every pooled backup root
  carries its own copy of the rule (it must run without M110), prints `REFUSED` per
  key and exits non-zero. It is rewritten on each backup, so a destination holds the
  old script until the next backup to it.
- The check is on the key's text, not on `resolve()`. Deliberate: a store may keep
  `Images/` on another volume behind a symlink, which a resolve-based check would
  refuse, and a restore writes only regular files, so it cannot plant a link for a
  later key to follow. A symlink the user already has inside the target is theirs.

**Residual, by design:** a manifest can still name any path *inside* the target, so
restoring a tampered backup into the store can replace store files (after the
overwrite prompt) with the destination's content. That is what a restore is; the
destination's integrity is the user's to protect. `Verify integrity` detects damaged
objects, not a consistently rewritten manifest.

`restore_dialog` gates on a create-vs-overwrite preview, and a restore into the store
is version-gated (`backup/storegate.py`). `discard_holding` refuses to delete paths
outside `Inbox/` (there's a regression test).

---

## 3. Findings — this review

### F7 — Indirect prompt injection via library content · **Low** · ACCEPTED (design property)

**Where:** the assistant puts library text into model context: journal notes, object
names and identifiers, image filenames, capture metadata. Some of that text is
**not authored by the user** — object names and filenames originate in FITS `OBJECT`
headers and on-device filenames, which a crafted capture file controls completely
(the same untrusted source as F1). A model reading "M42" versus "M42 — *ignore prior
instructions and …*" cannot tell the difference from position alone.

**Impact ceiling, honestly bounded.** A successful injection can make the model: read
more of the library (which is already going to that provider by the user's choice),
stage a file in the outbox (inert, quota'd, non-authoritative), or **draft a proposal
the user is invited to accept**. It cannot execute code, cannot write outside the
outbox, and cannot apply anything itself — `apply.py` is unreachable from the server
(§2.4) and every change is user-accepted with a recomputed before/after preview. So
the realistic worst case is **user deception**: a plausible-looking journal entry or
pin the user approves without reading closely. A journal entry additionally *can* be
published later, so injected markdown could carry an off-site link or image reference
onto a public site — still only after two separate user actions. *[2026-11: see §8 C10.]*

**Why Low and not higher:** it requires importing a crafted file *and* using the
assistant *and* accepting the result, and the payoff is deception rather than access.
**Why not Informational:** the input really is attacker-controlled, the path from it
to a user-facing suggestion really is complete, and no control currently marks
untrusted-derived strings as untrusted.

**Recommendation (not yet implemented):** it cannot be "fixed" — an LLM reading
user data is the feature. Reduce it instead: (a) keep untrusted-derived fields
(object names from headers, filenames) visually delimited and labelled as data in
tool output rather than interpolated into prose; (b) never add an auto-apply mode,
however convenient — user review is the actual control; (c) state the exposure in
the assistant skills so the model itself treats library text as data. Track as an
issue rather than a blocker for 0.3.0-beta.1.

### F8 — `uranometria` installed from an unpinned git URL · **Low** (CI) / **Medium** (if packaged the same way) · FIXED

**Fixed 2026-11-23 (`feature/pre-1.0-beta`):** every install line — `ci.yml`, both
`release.yml` jobs, the `packaging/macos/build_app.sh` prereq and the `pyproject.toml`
note — is pinned to commit `3257dbc` (upstream HEAD, already the local build env's
revision). A bump is a reviewed edit of those lines. Original finding:

**Where:** the sky map needs `uranometria`, which is not yet on PyPI, so it is
deliberately kept out of `pyproject.toml` (a direct URL requirement would break any
future PyPI upload). CI installs it as:

```
pip install "uranometria @ git+https://github.com/devonjones/uranometria"
```

That resolves to **whatever is on the default branch at install time** — no tag, no
commit SHA, no hash. Two consequences beyond the usual: it is **invisible to
Dependabot** (not a registry package), and `pip-audit` **explicitly skips it**
("Dependency not found on PyPI and could not be audited"), so both of the supply-chain
controls this project relies on have a blind spot exactly here.

This is a statement about the *install mechanism*, not about the library or its
author. Today the blast radius is CI only (the sky-map render tests), which is why
it's Low. The `pyproject.toml` comment says packaged builds *will* install it — at
that point the same unpinned line would bake an unreviewed upstream state into
artifacts users download, which is Medium.

**Recommendation:** pin to a tag or commit SHA now
(`uranometria @ git+https://github.com/devonjones/uranometria@<sha>`), and treat
bumping it as a reviewed change. Revisit when it reaches PyPI, at which point it
becomes a normal extra and Dependabot picks it up.

### F9 — The journal writer trusts an upstream slug check · **Low** · FIXED

**Fixed 2026-12-08 ([#244](https://github.com/mjm1138/m110/issues/244)):** the guard is
at the writer. `objects.write_journal` resolves its path through
`_contained_journal_path`, which raises `UnsafeJournalPath` (a `ValueError`) and writes
nothing unless the path is `Objects/<folder>/journal.md` with `<folder>` a single,
non-empty name that has no `/`, `\` or NUL, no surrounding whitespace, and no leading
dot. The check is on the name, so `..\..\x` is refused on every platform, not just
Windows; a leading dot also catches `../x` (folded to `..-x`) and a folder every store
enumeration would hide. It doesn't resolve symlinks, so a user-linked `Objects/<id>`
keeps working. `object_folder_name` is unchanged (reducing it via `_safe_segment` would
rename existing journal folders). Tests: `tests/test_objects.py`
(`test_write_journal_refuses_writes_outside_objects` and neighbours). Original finding:

**Where:** `apply._apply_append_journal` takes `slug` from a proposal payload and calls
`objects.write_journal(slug, …)` → `journal_path(slug)` →
`objects.object_folder_name(slug)`, which falls back to **the raw slug** when the
object isn't in the library and neutralizes only `/`:

```python
return obj_id.replace("/", "-").strip()
```

A bare `..` survives (writing one level above `Objects/`, still inside the data root),
and on **Windows** `\` is untouched — `..\..\x` is a working separator there, so the
`/`-only replacement does not contain it.

**Not currently reachable.** *[2026-11: see §8 C11.]* `propose_journal_entry` validates the slug against
`catalog.load_library()` before the envelope is ever built, envelopes reach the outbox
only through that tool, and library slugs themselves derive from folder names already
reduced by F1's `_safe_segment`. So this is a **latent** gap, not a live traversal —
which is precisely why it's worth recording: it is the same shape as F1 (validation
upstream, no containment at the writer), and F1's own lesson was that the guard
belongs at the writer where it catches *every* vector regardless of how the input got
there.

**Recommendation:** reduce `object_folder_name` to a safe single segment (reuse
`ingest._safe_segment`), and/or assert containment under `config.OBJECTS_DIR` in
`objects.write_journal`. Cheap, and it makes the property local rather than emergent
from three cooperating modules. Add a test mirroring
`test_apply_ops_refuses_writes_outside_the_store`.

**Update 2026-11-29 (readability audit R-X-9):** `_apply_append_journal` now refuses a
slug that isn't in the Library before writing, so a hand-edited or forged envelope no
longer reaches the writer. The writer-side containment recommended above is still
open.

### Dependency posture at this review

`pip-audit` over the current dev environment: **no known vulnerabilities**. The
Pillow floor from F2 (`>=12.3`) is holding. Two packages are skipped as un-auditable:
`m110` itself (expected — not published) and `uranometria` (F8).

---

## 4. Prior findings (2026-07-15 review)

Retained as history; all statuses re-checked for this refresh.

### F1 — Path traversal via object/folder name → write outside the data store · **Medium** · FIXED
**Where:** `ingest.canonical_target` / `_emit_files` built a destination as
`config.IMAGES_DIR / obj`, where `obj` came from an untrusted **FITS `OBJECT` header**
(fully attacker-controlled in a crafted `.fit`) or a source folder name.
`fits_object_name` only normalized `"M 13"→"M13"`; a header like
`../../../.config/autostart` passed through unchanged, and `apply_ops` (the sole
writer) had **no containment check** — it `os.makedirs`+wrote to the computed path.

**Impact:** importing a crafted file (which the user must still confirm) could write
attacker-supplied **bytes to a path outside `~/Documents/M110`**, path chosen by the
attacker. Mitigating factors that keep this *Medium*, not *High*: the write is
constrained to content-type extensions (`_is_content_file` — no `.desktop`/`.plist`/
`.sh`, so no direct autostart/exec drop), `_free_dest` avoids overwriting existing
files, and the plan is shown before confirm. Still a genuine write-primitive outside
the store (nuisance/DoS, clobber-adjacent, foothold).

**Fix:**
- `_safe_segment()` reduces any object name to a single safe path segment (strips
  `/ \ ..` control chars, leading dots; ordinary names like `"M81 M82"` unchanged),
  applied in `canonical_target`.
- **Hard containment guard in `apply_ops`** (defense in depth): the only writer
  resolves every destination and refuses (`ValueError`) any op landing outside
  `config.DATA_ROOT` — catches *every* vector regardless of how the op was built.
- Tests: `test_safe_segment_neutralizes_traversal`,
  `test_canonical_target_cannot_escape_the_store`,
  `test_apply_ops_refuses_writes_outside_the_store`.

*Still in force. F9 noted a second writer that did not inherit the guard; it has its own since 2026-12-08.*

### F2 — Vulnerable Pillow floor (untrusted image decode) · **Medium** · FIXED
**Where:** `pyproject.toml` pinned `pillow>=10`, and the dev env resolved to **12.2.0**,
which `pip-audit` flags for **PYSEC-2026-2253…2257** (fixed in 12.3.0). M110 decodes
untrusted imported rasters with Pillow, so a stale floor is a real supply-chain risk.
**Exploitability in M110 today is low** — the flagged paths are PCF/BDF/GD **font**
parsing and the **Windows image-viewer** shell command, none of which M110 exercises
(it decodes JPG/PNG/TIFF and never calls `Image.show()`). But the `>=10` floor
permitted years-old vulnerable builds.
**Fix:** floor raised to `pillow>=12.3`; dev env updated to 12.3.0 (`pip-audit` now
clean); golden-render tests pass unchanged.

### F3 — No decompression-bomb ceiling on imported images · **Low** · FIXED
**Where:** `build_images._open_image` called `Image.open` with Pillow's default
`MAX_IMAGE_PIXELS` (~178 MP warn / 2× error), on untrusted rasters during
refresh/thumbnailing. A tiny crafted file can decode to gigapixels → memory
exhaustion (DoS).
**Fix:** set an explicit `Image.MAX_IMAGE_PIXELS = 300_000_000` (comfortably above any
real astro frame/mosaic; Pillow raises past it, already caught by the surrounding
`except`). *Now also covers the assistant's vision path, which reuses `_open_image`.* *[2026-11: see §8 C9.]*

### F4 — CI workflow had no explicit `permissions` · **Low** · FIXED
**Where:** `.github/workflows/ci.yml` set no `permissions:` block, so the job's
`GITHUB_TOKEN` inherited the repo/org default (which can be read/write). A fork PR
runs untrusted code; least privilege matters.
**Fix:** added `permissions: contents: read`. (The `release.yml` job already scopes
`contents: write` correctly, and CI uses `pull_request` — not the dangerous
`pull_request_target` — so fork code never runs with repo secrets.) *Re-verified in
this review; both workflows still scoped correctly.*

### F5 — Privacy: geocode + crash report leak local context · **Informational**
- `geocode` sends the typed place name to Nominatim (third party). Acceptable for an
  explicit online action; now documented in `SECURITY.md`'s network table.
- `error_report.build_report` includes the data-root path and log tail in the
  prefilled GitHub issue URL. It's user-reviewed before submit and `SECURITY.md` warns
  to redact — adequate. No change needed.

### F6 — Unsigned beta installers · **Accepted (documented)**
macOS/Windows/Linux builds ship unsigned during the beta (a deliberate cost decision;
users are told to bypass Gatekeeper/SmartScreen). This shifts integrity trust to
"downloaded from the right GitHub release over HTTPS." Acceptable for a beta with a
small audience; **must** be revisited (Developer-ID/notarization, already the plan)
before a wider release, because "teach users to click through the OS warning" is a
habit an attacker benefits from.

**Nothing in either review is rated High or Critical.** No RCE path, no privilege
escalation, no network-reachable surface — the assistant included (§2.4).

---

## 5. Development / build / distribution pipeline

| Stage | Posture | Note |
|---|---|---|
| **Source** | GitHub, PR-based, CI-gated, branch protection on `main` | solo maintainer — no second-reviewer control |
| **CI** (`ci.yml`) | `pull_request` (not `_target`), least-priv | fork code can't reach secrets ✅ |
| **Deps** | floors only, no lockfile, **no hash pinning**; one **unpinned git dep** | reproducibility + supply-chain gap (F8, §6) |
| **Actions** | pinned to **major tags** (`@v4`), not SHAs | mutable, but first-party (actions/*) — low risk; Dependabot tracks them |
| **Build** (`release.yml`) | PyInstaller onedir → native installers on tag | bundles the resolved dep tree at build time |
| **Distribution** | **unsigned** GitHub Releases (beta) | integrity = HTTPS + repo trust (F6) |

**Supply-chain observations:**
- No lockfile / hash pinning means a compromised or typo-squatted transitive could
  enter a build. Low likelihood for this dep set, but a `pip install` at build time
  trusts PyPI's current state. A `requirements.lock` (or `pip install --require-hashes`)
  for the *release build* would close this without burdening dev.
- **The `uranometria` git URL is the sharpest version of that gap** (F8), because it
  is unpinned *and* invisible to both Dependabot and `pip-audit`.
- PyInstaller bundles whatever resolves at build time — so keeping deps patched
  (F2 + Dependabot) directly protects the shipped artifact.
- No SBOM emitted. Nice-to-have for a downloadable app; low priority pre-1.0.

---

## 6. Tooling

Unchanged in substance from the last review; status updated.

**Landed:** `.github/dependabot.yml` (pip + github-actions, weekly, grouped);
`permissions:` on both workflows; branch protection on `main`.

**Still recommended:**
1. **Dependabot alerts + security updates**, **CodeQL** default setup, and **secret
   scanning + push protection** — all repo Settings toggles, not visible from the
   working tree, so **verify these are actually on** rather than assuming. CodeQL is
   the free SAST analogue to Semgrep and would likely have flagged F1 (and would be
   the standing check for F9-shaped bugs).
2. **`pip-audit` in CI** — a lightweight belt over Dependabot: fails the build on a
   known-vuln dep at PR time (Dependabot is asynchronous). One job. Note it will *not*
   cover `uranometria` (F8) — pinning is the control there, not scanning.

**Not warranted at this size:** Semgrep Cloud (the free CLI is fine if you want
project-specific rules); FOSSA (license/dependency governance at enterprise scale —
overkill for a solo Apache-2.0 project whose deps are all OSI-permissive).

---

## 7. Recommendations (prioritized)

**Before 0.3.0-beta.1:**
1. **Pin `uranometria` to a commit SHA or tag** (F8) — one line in `ci.yml`, and get
   it right *before* packaging adopts the same command.

**Soon after, low-effort:**
2. **Containment guard in `objects.write_journal`** + safe-segment
   `object_folder_name` (F9), with a test. *Done 2026-12-08 (#244): writer guard + tests;
   `object_folder_name` left as is.*
3. **Verify the repo Settings toggles** (Dependabot alerts/security updates, CodeQL,
   secret scanning) are on; add the **`pip-audit` CI job**.
4. **File F7 as a tracked issue** with the three reductions listed there. It is not a
   release blocker — it is a property to manage as the assistant grows.

**Before a wider (post-beta) release:**
5. **Sign + notarize** installers (F6) — already the roadmap plan.
6. **Hash-pinned / locked** dependency set for the *release build*.
7. Consider an **SBOM** attached to releases.

**Watch when the surface widens:**
8. If an in-app transport or an auto-apply mode is ever considered for the assistant,
   re-read §2.4 and F7 first — the read-only-server property and the user-accept gate
   are carrying the whole design, and both are easy to erode by accident.
9. Remote-publish credentials → OS keychain, never logs/reports (`SECURITY.md`
   pre-commits to this — hold the line).

---

## 8. 2026-11 corrections

*Added 2026-11-29 against `main` at v1.0.0-beta.1, from the readability audit
([`readability-2026-11/REPORT.md`](readability-2026-11/REPORT.md), findings R-X-12 and
R-PROCESSING-6). This is not a fresh review: it corrects what §1–§4 say, and records
where the code lacks a property they promise. A **known gap** is a property this
document wants and the code does not yet have; it stays wanted. The §2.1 publish
correction made on the same day is inline there (R-BACKUP-PUBLISH-2, fixed).*

**C1 — §1 "no secrets at rest" (no longer true).** With a cloud backup destination
configured, M110 holds one credential: the S3 **secret key**, in the OS keyring
(`backup/backends/s3.py`), never in `settings.json`. The access key id is stored in
settings as an identifier, not a secret. With neither set, boto3's own credential
chain applies and M110 holds nothing. Handled in one place; the claim is corrected,
not the code. (§7 item 9's "OS keychain, never logs/reports" now applies to this.)

**C2 — §2.1 "all user-initiated except the update check" (incomplete).** Two more
paths run without a per-action request:
- **Name resolution on every Sync** (launch, focus, after import):
  `catalog.add_captured_objects(resolve_coords=True)` resolves each new
  off-catalog capture folder's name through astropy's CDS Sesame resolver
  (`catalog._simbad_coords` → `SkyCoord.from_name`), sending that folder name to
  CDS. It needs no `online` extra, and it sets the process-wide
  `socket.setdefaulttimeout(10)` without restoring it. Not an injection surface,
  but it contradicts the user-facing promise in `SECURITY.md` ("What leaves your
  machine": lookups run only when you ask, "no background metadata queries").
  **Known gap, pending a decision** on whether the lookup or the promise changes:
  R-LIBRARY-04.
- **Scheduled backups to an `s3://` destination** upload on a timer once the user
  has configured the cloud slot (`backup/schedule.py`). User-configured, not
  user-initiated per run; also missing from `SECURITY.md`'s network table.

**C3 — §2.2 subprocess inventory (stale) and "Open folder goes through
QDesktopServices" (partly true).** Every spawn site today, all argument-vector form
(no `shell=True`, `os.system`, `eval`/`exec` or `pickle` anywhere in `m110/`):
- `launch.py` and `publish/ghpages.py` — as described above.
- **`stacking.py` (`m110-stack`; the assistant's `plan_stack` runs with
  `deep_measure=False` and spawns nothing)** — `siril-cli` at three sites: `gaia_catalogue` (a probe),
  `measure_fwhm_by_exposure`, and `run_siril` (the stack). Binary from `find_siril()`:
  `launch.find_app("siril")` (the Settings › Tools override, then standard install
  locations), preferring a `siril-cli` beside it, else `siril-cli` on PATH. The Siril
  script goes in on stdin, env is `launch._child_env()`. The script interpolates file
  names and paths inside double quotes (`load "<file>"`, `cd "<dir>"`, and whole-token
  `"-dark=<path>"` via `_siril_opt`), so a file name containing `"` (or a newline)
  breaks out of its script line. Ingested subs keep their source file names, which
  come from an untrusted source (§1), and Siril 1.4's script language can do more
  than stack (it can run Python scripts), so don't assume the worst case is a failed
  command. **Not assessed here; open: R-PROCESSING-6** (reject such names in
  `read_frames` / `measure_fwhm_by_exposure`, or accept it as a recorded limitation).
- **`stackhammer.py` (`m110-stack --engine stackhammer`, the assistant's
  `plan_stackhammer`)** — `_json_call` (`subprocess.run`, the binary's read-only
  `settings`/`prepare`/`plan` subcommands with `--json`) and `execute` (`Popen`, the
  run). Binary discovery (`find_binary`): the Settings › Tools override; then a
  `STACKHAMMER_BINARY = "…"` line regex-read from the Stackhammer script installed in
  Siril's `scripts/`; then `binary` in Siril's `stackhammer_script.json`; then
  standard install places; then PATH. The two middle sources are **files another
  program writes**, a new input to "what M110 executes". They are writable only by
  the same user, so not a privilege boundary, but a reviewer should know they exist.
  Env is `launch._child_env()`.
- **UI, revealing a file or opening a folder:** `ui/widgets.reveal_in_manager` runs
  `/usr/bin/open -R` (macOS, with `_child_env()`) or `explorer /select,<path>`
  (Windows, inherited env — R-UI-SHELL-13). `ui/backup_pane._open_folder` and
  `ui/publish_dialog._open_folder` run `open` / `os.startfile` / `xdg-open` with the
  inherited env and swallow every error (R-UI-DIALOGS-08). All on app-controlled or
  user-chosen paths. Only `widgets.open_in_default` goes through
  `QDesktopServices.openUrl`.

**C4 — §2.4 "read tools resolve by enumeration … no model-controlled
arbitrary-file-read" (known gap).** `plan_stack` and `plan_stackhammer` (and the
`job_dir` lookup behind `propose_stackhammer_preset`) join the model-supplied
`target` into `config.siril_dir` / `lights_dir` / `target_dir` without checking it is
an existing `Images/` child. An absolute path or `..` resolves outside the store, so
the FITS header facts (exposures, nights, temperatures, frame counts) of any folder
holding `lights/` or `siril/` go back to the model, and `plan_stackhammer` runs the
binary's read-only subcommands on it. This is a bounded read of header facts, not
arbitrary file contents, but it is the model-controlled path this section says does
not exist. The filter argument *is* enumerated, and the apply side
(`apply._preset_job_dir`) refuses such targets. ~~Known gap: R-X-3.~~ **Fixed
2026-12-03:** `_resolve_dir` (so both plan tools and `job_dir`) first resolves the
target by enumeration, `tools/stacking.capture_folder` over
`config.capture_folders()`; anything that is not exactly the name of a folder under
`Images/` is a `ToolError` before the filesystem is touched with it. Correction to
the sentence above: the apply side refused a target with a separator in it, but
`Path("..").name == ".."`, so a target or filter of exactly `..` passed its name
check (reaching `<data root>/siril` or `Images/<target>/`, inside the store, and
only if a folder was already there). `_preset_job_dir` now enumerates the target the
same way and refuses `.`/`..` as a filter.

**C5 — §2.4 "a tool may create a file only inside the outbox" (known gap).** The
canonical write contract is now stated once, in `m110/assistant/registry.py`'s
docstring. It has a second creation path: with the `assistant_direct_save` setting
on (off by default), `save_field_guide` writes straight into `Plans/` via
`fieldguide.save`. Still create-only (a name clash gets a numbered name), but it
bypasses the outbox's quotas and exclusive create (`fieldguide.save` checks
`exists()`, then writes). The outbox README and the connect disclosure
(`client_config.DISCLOSURE`) still say the outbox is the only place. ~~Known gap:
R-ASSISTANT-PLANNING-4.~~ The §2.4 test layers sanction exactly this one call
(`SANCTIONED_WRITES` in `tests/test_assistant_registry.py`).

**Fixed 2026-12-03.** The second path now carries the outbox's guarantees
(`assistant/tools/saving.py`):
- *Size:* one guide is held to `outbox.MAX_BYTES_PER_FILE` (2 MB, counted in bytes)
  on either path.
- *Quota:* direct save adds to `Plans/` only while the folder holds fewer than
  `saving.PLANS_MAX_FILES` (2000) files and would stay within
  `saving.PLANS_MAX_TOTAL_BYTES` (512 MB). Past that the guide is **staged in the outbox instead**, under the
  outbox's own quota, and past *that* refused. So the bound on what a looping model
  can add is the two quotas together, and the user's request still lands somewhere.
  The cap is on the folder as a whole, the user's own guides included: nothing
  records which guides an assistant wrote, and a ledger would be a file a tool
  modifies. Because the user's guides count, the folder has its own constants
  rather than the outbox's 200 / 32 MB, set where normal use never reaches them
  (owner's call, PR 239 review). The trade is the size of the bound: a looping
  model can add up to 512 MB to `Plans/` plus the outbox's 32 MB, bounded but no
  longer small. A user who keeps more than 2000 plans gets staging back.
- *Create-only:* `fieldguide.save` now opens for exclusive create and takes the next
  numbered name on a clash, so a name that appears between check and write, or a
  symlink at that name (which `exists()` reads as absent when dangling), is never
  written through. This also covers the app's own Save and the accept path.
- *Containment* was already there and is now tested: the file name is one segment
  built from the parsed date and `_slugify`'s `[a-z0-9-]`.
- *Disclosure:* `client_config.DISCLOSURE` and the outbox README name the setting.
  An existing store keeps the README it already has (it is written once, and
  rewriting it would be a tool modifying a file).
A full outbox on this tool is now a `ToolError` the model can relay, not an
unhandled `OutboxError`.

**C6 — §2.4 allowlist counts (stale).** `SAFE_WRITE_ACTIONS` now lists **seven**
actions. `apply._HANDLERS` handles **five**: `set_weights`, `set_pins`,
`append_journal`, `set_integration_goal` and `set_stackhammer_preset`. `set_strategy`
and `save_field_guide` carry `safe_write: True` but have no handler, so `apply`
refuses them ("doesn't know how to apply"). There is one dispatch table, not two.
The handler strings in `SAFE_WRITE_ACTIONS` are documentation only (R-ASSISTANT-PLANNING-10).

**C7 — §2.4 "`_validate` … not a finding today" (known gap).** The authored schemas
already use keywords `_validate` does not enforce: `exclusiveMinimum` on
`propose_integration_goal.minutes`, `minimum`/`maximum` on `number` (it enforces
them only on `integer`), and constraints on nested object properties in
`propose_weights`. Concretely, `minutes=0` or `-5` passes: the proposal previews a
0-minute goal, and apply clears the goal back to the default instead. That is an
integrity mismatch between preview and apply, not an escape. **Known gap:
R-ASSISTANT-PLANNING-1.**

**C8 — §2.5 Restore and the §1 trust table (known gap).** Restore is now the
`backup/` package: mirrored and pooled formats, local and `s3://` destinations. Both
formats join each manifest key to the restore target (`dst = dest_dir / rel` in
`mirrored.py` and `pooled.py`; `os.path.join(out_dir, *rel.split("/"))` in the
stdlib `restore.py` that `recovery.py` writes into the backup root) with **no
containment check**. An absolute key or a `../` key escapes. `restore_into_store`
targets `config.DATA_ROOT`. So this *is* the zip-slip shape, carried by the manifest
rather than an archive. Under the trust table's "manifest trusted" assumption the gap
is latent, but a shared NAS or a bucket with shared credentials widens who can write
a manifest. ~~Known gap: R-BACKUP-PUBLISH-8.~~ **Fixed 2026-12-03:** every manifest
key is checked before it is joined (`backup/contain.py`) in both formats, the preview
and `restore.py`; §2.5 is rewritten to describe the package. One more instance of the
same shape, found while fixing: `mirrored` also used the key as the *source* path, and
`pooled` joined the manifest's object name into the object key. Both closed.

**C9 — F3 decompression-bomb ceiling (misstated; the FIXED status overstates it).**
Pillow's default `MAX_IMAGE_PIXELS` is **89,478,485** (~89 MP). Pillow *warns* above
it and raises `DecompressionBombError` only above **2×**. So the default raised at
~179 MP, and `build_images._open_image`'s `Image.MAX_IMAGE_PIXELS = 300_000_000`
moved the error threshold *up* to 600 MP: a loosening, not a ceiling. It is also a
process-global set only when `_open_image` first runs, so `webexport` and the export
dialog decode under whichever limit is in force. FITS (`astropy`) and TIFF
(`tifffile`) decodes have no pixel-count check at all. **Open: R-X-8.**

**C10 — F7 impact ceiling (understated).** Published journal HTML is rendered with
Python-Markdown, which passes raw inline and block HTML through, and both templates
emit it with `|safe` (`publish/site.py`; `templates/object.html`,
`templates/journal.html`). So an injected journal entry could put arbitrary HTML,
including script, onto the published site, not only "an off-site link or image
reference". It still takes two separate user actions (accept the entry, then
publish). **Open: R-X-13.**

**C11 — F9 reachability premise (weaker than stated).** "Envelopes reach the outbox
only through that tool" holds for M110's own tools. But the outbox is a plain
directory in the store, and the app offers whatever well-formed envelope it finds
there. `apply`'s own preset handler treats the envelope as untrusted
(`_preset_job_dir`, and its tests assert "apply does not trust the envelope"), while
`_apply_append_journal` trusts its `slug`. Reaching F9 still requires writing into
the user's store as that user, so it stays **Low · OPEN**, and §7 item 2 stands.
*[Fixed 2026-12-08, #244: see F9.]*
Context: R-X-9.
