# Releasing HelixAgent

## Release policy

HelixAgent uses semantic versions and immutable, tag-driven evidence releases.

- **PATCH**: bug fixes, documentation corrections, and small internal improvements.
- **MINOR**: backward-compatible capabilities or meaningful engineering milestones.
- **MAJOR**: intentional breaking public API changes.

A commit message does not determine a version. The maintainer selects it after reviewing
the public API, the changelog, and the validation evidence.

## Preflight

Before creating a release tag:

1. Merge the intended change set to `main`.
2. Set `[project].version` in `pyproject.toml` to the release version without the
   `v` prefix.
3. Move the corresponding items from `[Unreleased]` into a dated
   `## [X.Y.Z]` section in `CHANGELOG.md`.
4. Run the repository validation commands:

   ~~~bash
   pip install -r requirements-dev.txt
   ruff check api agent src tests streamlit_app.py --select E9,F63,F7,F82
   pytest
   docker build -t helixagent-release .
   ~~~

5. Review the changelog for evidence-bound statements only. Do not add benchmark,
   coverage, or performance values unless they came from a documented run.

The release workflow verifies the version/tag and changelog-section consistency. A
mismatch fails before publication.

## Create a release

From the validated `main` commit:

~~~bash
git tag -a vX.Y.Z -m "vX.Y.Z"
git push origin vX.Y.Z
~~~

Only newly-created annotated semantic-version tags matching `v*.*.*` start the
release workflow. The workflow rejects tag-update events, checks out the exact tag
commit, runs validation and security/SBOM work, then creates a GitHub Release only
if those required jobs succeed. It refuses to overwrite an existing GitHub Release.

## Evidence artifacts

A successful release attaches:

- a source archive made from the tagged commit;
- a SHA-256 checksum for that archive;
- a CycloneDX SBOM; and
- release reproduction instructions.

The workflow does not run vector timing on GitHub-hosted hardware because shared
runner measurements are not a useful performance claim. Reproduce the vector
experiment on the target host instead:

~~~bash
python -m benchmarks.vector_ops --output vector-ops-results.json
~~~

NumPy/BLAS is the default vector backend. The C++ ctypes backend demonstrates safe
native interoperability and is not claimed to outperform NumPy/BLAS. Pure Python
is the fallback when NumPy is unavailable.

## v1.2.0 image promotion contract

Review the main-branch image-policy.json and full trivy-image.json before tagging.
The image gate blocks all critical and fixable high findings, retains unresolved
high findings and rejects malformed/mismatched reports. A passing gate is not a
zero-vulnerability claim; obtain maintainer risk acceptance for residual findings.
The release job builds no second image: it verifies the checksummed archive and
image ID, pushes the validated content, and checks the registry digest against
the original configuration ID. GitHub release follows successful promotion.
Use the attached image-digest.txt for deployment; semantic tags alone can move.
The historical manual rebuild workflow is retired. If publication is partial,
inspect the tag workflow and registry before retrying; never replace the tag or
rebuild a release silently. Source and image SBOMs and full image findings are
attached. The API image excludes the dashboard, training and development stack.

Before image promotion, verify that neither the GitHub release nor the GHCR tag exists. Registry errors other than explicit manifest/name-not-found fail closed. Partial publication requires manual reconciliation. This is a workflow guard, not a registry-enforced immutability guarantee; restrict package writers. Review the HTTP resilience artifact and the actual image-policy findings before tagging.

A version-specific residual-risk baseline under security/release-baselines/ is mandatory for image validation. New or changed high findings (including package version or multiplicity) fail closed; the original critical/fixable-high gate remains in force. Review and approve the disclosed residual findings separately, before tag creation. See [release preparation](RELEASE_PREPARATION.md). The tag scan may differ from the main candidate scan; the baseline is a ceiling, not an exemption from the original gate.
