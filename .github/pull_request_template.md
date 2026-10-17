## What and why
<!-- One or two lines. Link the brief / card. -->

**PR:** 1 / 2 / 3 · **Target branch:** `test` (only Mike merges `main`)

## Build report (AC evidence)
Fill every row this PR touches; write `n/a (PR N)` for rows a later PR covers.
Evidence = CI run link, test name, command output or screenshot. Not "works on my machine".

| AC | Criterion | Evidence | Result |
|---|---|---|---|
| AC-1 | `gvs-box-base` + `hello-in-a-box` build and run on both arches; `/health` = 200 in ≤ 60 s | CI `docker (linux/amd64)` + `docker (linux/arm64)` links | ⬜ |
| AC-2 | Fresh volume redirects to `/setup`; defaults end green in ≤ 2 min | `test_setup.py`, `test_wizard_defaults_green`; screenshot | ⬜ |
| AC-3 | Only `tools_allowed` tools run; others refused + logged `blocked` | `test_lane_blocks_unlisted_tool` | ⬜ |
| AC-4 | Memory persists across a container restart | CI job log | ⬜ |
| AC-5 | Role, skill, theme edits apply without rebuild | `test_role_edit_changes_reply`, `test_theme_edit_changes_css` | ⬜ |
| AC-6 | Box admin: LLM key + tool creds; 403 on root routes | `test_box_admin_scope`; screenshot | ⬜ |
| AC-7 | Root sees everything incl. activity log | `test_root_full_access`; screenshot | ⬜ |
| AC-8 | `box.yaml` validated; bad manifest fails clearly | `make lint-box BOX=hello` output; `test_bad_manifest_message` | ⬜ |
| AC-9 | Stub default; Anthropic mocked; spend cap trips | `test_providers.py`, `test_spend_cap` | ⬜ |
| AC-10 | Release on `main`: `X.Y.Z`, `X.Y`, `latest` + GitHub release (gated by `PUBLISH_ENABLED`) | `release.yml`; dry-run log | ⬜ |
| AC-11 | README quick start ≤ 5 min | README diff; timed fresh run | ⬜ |
| AC-12 | gitleaks clean, audits 0, ruff clean, core ≤ ~2,500 lines | CI log; `cloc core/` | ⬜ |
| AC-13 | Mike's 6-step Hello in a Box test on arm64 | Screenshots per step (PR 3) | ⬜ |
| AC-14 | Strict core/role separation via `core/sdk` | `test_extension_points.py`; `git diff --stat core/` = 0 in role PRs | ⬜ |
| AC-15 | Core version pin enforced | `test_core_pin_mismatch_refuses`, `test_health_503_when_core_pin_not_satisfied` | ⬜ |
| AC-16 | Apache-2.0 LICENSE + NOTICE; no ATeam dependency | `test_license_is_apache_2`; `rg -n -i ateam core/ requirements*.txt` | ⬜ |

## Checks
- [ ] `make lint` clean
- [ ] `make test` passes
- [ ] `make audit` = 0 findings
- [ ] gitleaks clean (CI)
- [ ] `make lint-box BOX=hello` OK
- [ ] No secrets, provider keys or `.env` files added (CI stays stub-only)
- [ ] New/changed core modules have tests; no box code in `core/`
- [ ] Copied code (ATeam, RFD, ...) keeps its license header and is listed in `NOTICE`; no new repo dependencies

## Notes for the reviewer / Mike
<!-- Deviations from the brief, open questions, follow-ups. -->
