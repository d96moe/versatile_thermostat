# CI for the native-preset-mode fork

Fork-only folder (not in upstream jmcollin78/versatile_thermostat), so nothing here
ever conflicts with an upstream merge. The project's top-level `README.md` is
upstream's and is deliberately left untouched for the same reason.

## Jobs (Jenkins on LXC 200)

| Job | File | What it does |
|---|---|---|
| `versatile-thermostat-sync` | `ci/Jenkinsfile.sync` | Weekly (Monday 03:00): merges upstream's latest **stable** release tag into `native-preset-mode`, pushes, and if the branch has moved past the latest `v*` tag cuts a fork release for HACS. |
| `versatile-thermostat` | `ci/Jenkinsfile` | Full pytest suite against the latest stable Home Assistant, in a `python:3.14-slim` container (`BRANCH` parameter). |

## Sync job: merge and versioning

- **Stable releases only (since 2026-12-21).** The job merges upstream's newest `X.Y.Z`
  tag (upstream tags have no `v`), never `upstream/main` and never alpha/beta tags: in 2026-12 upstream main carried
  13.0.0-alpha/beta (core auto-start/stop, heating failure detection and auto-fan moved to
  plugins) and the fork must not release pre-release code. Upstream tags are read with
  `git ls-remote` because the fork's own release tags use the same `v*` namespace.
- **Real merge, not fast-forward** — `native-preset-mode` always carries the
  native_preset_mode patch commits on top of upstream.
- **Version-line conflicts are resolved automatically.** The fork bumps its own
  patch version in `manifest.json` on every release, so every new upstream
  release conflicts on that one line (first hit 2026-10-12: fork 10.5.2 vs
  upstream 10.5.1). If `manifest.json` is the *only* conflicted file and the
  fork's side differs from the merge base in nothing but the `"version"` line
  (i.e. the fork carries no manifest changes of its own), the job takes
  upstream's manifest — including upstream edits next to the version, such as
  the 2026-11-16 `vtherm_api>=0.7.0` → `>=0.9.0` requirements bump that the older
  ours-vs-theirs rule refused — and continues. Any other conflict aborts the merge and fails the job —
  resolve it by hand (first real one: 2026-11-02, `thermostat_climate.py`
  `underlying_changed()` vs upstream's debounced underlying-temperature tracking):
  merge the upstream stable tag locally, run the `versatile-thermostat` job on a temporary
  branch, push `native-preset-mode`, then re-run this job — it releases because
  the branch is past the latest tag.
- **When to release** is decided against the latest `v*` tag, not "did this run
  merge anything", so a by-hand conflict resolution still gets released.
- **13.x (merged by hand 2027-01-01):** upstream 13.0.0 moved auto-start/stop, heating failure
  detection and auto-fan out of the core into plugins. The fork's auto-start/stop fixes were
  dropped together with the removed code; the fork now only carries native_preset_mode and `ci/`.
- Conflict scratch files go to a per-build `mktemp -d` dir (fixed `/tmp` names
  broke with "Permission denied" on 2026-11-02).
- **Release version** = patch + 1 on the *higher* of the fork's pre-merge version
  and the merged manifest version, skipping any `vX.Y.Z` tag that already exists.
  So the fork version never goes backwards and never reuses a tag (10.5.2 fork +
  10.5.1 upstream → 10.5.3).
- The release is a GitHub release with `versatile_thermostat.zip` attached. HACS
  shows it as an update on its next refresh; installing it in HA is a manual step.

## Test dependencies: always the latest stable Home Assistant

Both jobs install the test environment with `ci/install_ha_test_deps.py` instead of a
plain `pip install -r requirements_test.txt`. On every run it:

1. picks the newest stable Home Assistant that has a matching `pytest-homeassistant`
   release on PyPI (`HA_VERSION=<v>` forces one);
2. drops upstream's `homeassistant==` pin from the flattened requirements (upstream's
   files are left untouched, so syncs never conflict on it), and reduces any other upstream
   `==` pin to the bare package name when HA's constraints (step 3) pin that package too, so
   HA's version wins. Upstream 13.x pins `habluetooth==9.0.0`, which pip could not combine
   with the 7.2.1 of HA 2026.12.4 (2027-01-01);
3. installs with core's `package_constraints.txt` for that version, so dependencies such as
   `habluetooth` stay at what that HA release ships with. Unconstrained, habluetooth 10.0.0
   (2026-12-20) broke every bluetooth test fixture.

The chosen version is printed as `=== testing against Home Assistant <v> ===`.

## Dry-running the sync logic

Extract the `sh '''…'''` block, replace `git push …` with an echo and run it with
`sh -e` in an empty directory (e.g. on the Jenkins container). Run it on Linux:
upstream has branch names long enough to break a Windows checkout.
