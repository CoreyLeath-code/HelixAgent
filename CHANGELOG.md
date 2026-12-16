# Changelog

All notable changes to HelixAgent are documented here.

The project follows Semantic Versioning and the Keep a Changelog format.

## [Unreleased]

### Added

- Opt-in agentic RAG with validated run-local documents, bounded adaptive lexical retrieval, cited extracts, abstention and an optional trusted generation adapter.
- RAG API/Python usage examples, architecture and provenance, isolation and resource-bound tests.

### Changed

- Require image-specific component-absence evidence for two reviewed Debian source-package findings; preserve the full vulnerability scan and critical/fixable-high release gates.

## [1.2.0] - 2026-12-07

### Added

- Opt-in protected API mode with separate client and operator bearer credential digests.
- Checkpoint readability endpoint and operator reconciliation endpoint for pending or interrupted runs.
- Regression tests for durable dispatch intent, interrupted execution, approval boundaries and readiness failures.
- Bounded API admission, tool executor capacity, request-body and JSON output limits with overload regression tests.
- Transactional SQLite dispatch and idempotent API submissions; versioned database migration and restart recovery tests.
- Local OS-backed execution ownership, bounded durable dispatch backlog, validated backup/restore and external-marker crash regression.
- Named-principal authentication, isolated run access and idempotency, persisted approval attribution, and retryable synchronous prediction contention.
- Offline terminal-run retention, allowlisted approval audit export and hashed idempotency tombstones with schema v2 migration.
- Single-replica Kubernetes reference chart, restricted pod security, persistent PVC, and disposable-cluster upgrade/rollback CI.
- Require POSIX parent-directory fsync before retention deletion commits.
- Minimal API image, enforced critical/fixable-high image vulnerability policy, source and image SBOMs, and digest-verified promotion of the scanned image.
- Concurrent HTTP workload, forced container restart verification and operational runbook.
- Refuse existing release/image versions before promotion; derive image smoke-test version from package metadata.
- Version-specific residual high finding comparison and evidence-bound release preparation.

### Changed

- Persist task dispatch intent and consumed budget before invoking tools.
- Fail closed on interrupted runs and never automatically retry write or destructive tools.
- Use bounded single-process lock stripes and synchronous FastAPI handlers for blocking work.
- Align package and chart application versions; ensure release C++ smoke test consumes stdin.

### Limitations

- Single-process SQLite only; no distributed scheduler, hard multi-tenant isolation or exactly-once external effects.
- A timed-out handler may continue running. Review uncertain external effects before submitting another run.
- Release evidence and security reports must be verified before publication.

## [1.1.0] - 2026-08-18

### Added

- Python 3.10 and 3.11 CI matrix.
- API contract tests and expanded data-ingestion edge-case coverage.
- Coverage XML and JUnit test artifacts.
- Ruff correctness gates and Python syntax validation.
- Container build and live health smoke tests.
- CodeQL, Gitleaks, Trivy, pip-audit, Dependabot, and CycloneDX SBOM automation.
- GitHub Release artifacts and GHCR image publishing.
- Security, contribution, release-readiness, and nine-tier deployment-hygiene documentation.
- Evidence-driven semantic-tag release validation with source checksums, CycloneDX SBOM attachment, and reproducibility instructions.
- Three-way vector-backend benchmark infrastructure that writes measurements only when executed.

### Changed

- Hardened `DataIngestor` with file validation, split-parameter validation, deterministic partitioning, duplicate-column detection, and explicit types.
- Reworked the production image into isolated Java, C++, Python build stages and a non-root runtime stage.
- Made NumPy/BLAS the default cosine-similarity backend; the C++ ctypes backend is explicit opt-in interoperability and pure Python remains the degradation path.
- Hardened the ctypes boundary by coercing vectors to contiguous float64 buffers before pointer passing.
- Corrected vector-backend documentation to remove unsupported C++ performance claims.

## [1.0.0] - 2025-06-20

### Added

- Java task planner.
- C++ cosine-similarity library.
- Python agent orchestrator.
- FastAPI service.
- Initial Docker and test infrastructure.

[Unreleased]: https://github.com/CoreyLeath-code/HelixAgent/compare/v1.2.0...HEAD
[1.1.0]: https://github.com/CoreyLeath-code/HelixAgent/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/CoreyLeath-code/HelixAgent/releases/tag/v1.0.0

[1.2.0]: https://github.com/CoreyLeath-code/HelixAgent/compare/v1.1.1...v1.2.0
