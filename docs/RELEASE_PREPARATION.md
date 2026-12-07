# v1.2.0 release candidate evidence — 2026-12-07

Publication is NOT complete. Maintainer risk acceptance and final validation are required.

## Verified implementation baseline

Main commit `66d919a11107969d105b32744a04573e7f0de100` (merged PR #137).
All 20 applicable main-branch checks passed; publication-only jobs skipped.
[Enterprise CI](https://github.com/CoreyLeath-code/HelixAgent/actions/runs/47882765241) and
[release candidate validation](https://github.com/CoreyLeath-code/HelixAgent/actions/runs/47882765051).

Python 3.11: 105 passed, 4 skipped, 82% rounded line coverage (1426 statements,
261 missed). Separate PR and post-merge jobs completed the HTTP workload
and Kubernetes installation, upgrade and rollback.

### Observed localhost HTTP workload

2 vCPU / 1 GiB container, closed-loop deterministic summarize, 32 measured runs
per stage, polling included. No external tool or model inference. Values below
are observations, not capacity or SLO claims.

| Clients | PR #137 runs/s | Main runs/s | Main p50 ms | Main p95 ms | Main p99 ms |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 15.812 | 30.008 | 32.951 | 35.251 | 40.055 |
| 4 | 30.190 | 56.066 | 42.450 | 158.960 | 237.115 |
| 8 | 54.990 | 120.117 | 50.254 | 201.051 | 207.633 |

Both runs completed 96/96 requests, zero 503 responses, and verified all 96
checkpoints and three sampled idempotent replays after forced container restart.
Shared-runner timing varied substantially. See
[main HTTP evidence](https://github.com/CoreyLeath-code/HelixAgent/actions/runs/47882765241/artifacts/16088152156).

## Residual risk review

[Full main image evidence](https://github.com/CoreyLeath-code/HelixAgent/actions/runs/47882765051/artifacts/16088667292)
was downloaded and inspected. Main image config ID
`sha256:907995a18a876a2b07da2a5890347c8c16a49d6997cd773b59620a9717e9771f`.
Trivy: Debian 13.8 OS package scan, 195 findings: 0 critical, 47 high with
no reported fixed version, 64 medium, 72 low, 12 unknown. Python package
scan reported zero findings. These are scanner observations, not proof of
absence of vulnerability. PR scan had the same high identities.

The 47 high package findings represent 11 distinct CVEs:

| Component | CVEs | Findings | Exposure and boundary |
| --- | --- | ---: | --- |
| util-linux | CVE-2026-76642, CVE-2026-78408, CVE-2026-78409, CVE-2026-78410 | 36 | Privileged mount/namespace paths; do not grant capabilities, privileged mode or host mounts. |
| ACL | CVE-2026-54369 | 1 | Local symlink/privilege risk; trusted storage and no hostile local users. |
| ncurses | CVE-2025-69720 | 4 | Terminal description processing risk; do not accept untrusted terminfo. |
| SQLite | CVE-2026-119373, CVE-2026-119374, CVE-2026-119379 | 3 | FTS5 and session-change processing; no untrusted DB files, changesets or raw SQL; restrict backups and PVC access. |
| systemd | CVE-2026-16742 | 2 | Local home management privilege risk; do not expose host identity services. |
| Perl | CVE-2026-9538 | 1 | Archive parsing resource exhaustion; do not process untrusted archives. |

The image runs non-root; the reference chart drops all capabilities and has
a read-only root filesystem. These controls reduce exposure, not demonstrate
non-exploitability. Scanner fixes may become available later. Medium/low/unknown
findings remain in the full report; no claim of complete remediation.

The candidate-specific JSON baseline records exact OS class/type, CVE, package
and installed version, with counts. A fresh scan must pass the original
critical/fixable-high gate and contain no new/changed unresolved high finding.
A removed finding is allowed. A new version requires its own reviewed baseline.
This is a technical ceiling, not maintainer risk acceptance.

## Release checklist

- [x] Implementation phases 1–7 merged and baseline main validation passed.
- [ ] Merge and validate release-preparation change, inspect fresh scan.
- [ ] Maintainer explicitly accepts the disclosed residual risks for a restricted
  single-host reference release.
- [ ] Create annotated v1.2.0 tag on the exact validated main commit.
- [ ] Verify tag-triggered scan, image promotion, registry digest and GitHub
  Release assets. No overwrite on partial publication.

No public/untrusted deployment, production SLO, distributed lease, HA, provider
inference, TLS or network-policy enforcement claim. Keep the reference deployment
private, use protected/scoped credentials, verify backups and review security
reports. The current baseline does not authorize tag creation.
