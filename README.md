# HelixAgent

<!-- portfolio-lifecycle-badges:start -->
[![Latest release](https://img.shields.io/github/v/release/CoreyLeath-code/HelixAgent?display_name=tag&sort=semver)](https://github.com/CoreyLeath-code/HelixAgent/releases/latest)
[![Lifecycle documentation](https://img.shields.io/badge/lifecycle-documented-2563eb)](#ownership-promotion-and-operational-lifecycle)
[![Maintainer](https://img.shields.io/badge/maintainer-Corey%20Leath-111827)](https://github.com/CoreyLeath-code)
<!-- portfolio-lifecycle-badges:end -->

<p align="center">
  <strong>Durable autonomous-agent runtime in Python: a bounded plan/execute/observe/replan loop with governed tools, approval gates, and SQLite checkpoints for resumable runs. Agentic RAG with adaptive retrieval and cited evidence synthesis. FastAPI service with Prometheus + OpenTelemetry, optional Amazon Data Firehose + S3 lifecycle-event export, NumPy/BLAS vector operations, optional C++ ctypes interop, pure-Python fallback, and reproducible benchmarks.</strong>
</p>

<p align="center">
  <a href="https://github.com/CoreyLeath-code/HelixAgent/releases/latest"><img src="https://img.shields.io/github/v/release/CoreyLeath-code/HelixAgent?display_name=tag&sort=semver" alt="Latest release"></a>
  <a href="https://github.com/CoreyLeath-code/HelixAgent/blob/main/LICENSE"><img src="https://img.shields.io/github/license/CoreyLeath-code/HelixAgent" alt="MIT license"></a>
  <img src="https://img.shields.io/github/last-commit/CoreyLeath-code/HelixAgent/main" alt="Last commit">
</p>

<p align="center">
  <a href="https://github.com/CoreyLeath-code/HelixAgent/actions/workflows/ci-cd.yml"><img src="https://github.com/CoreyLeath-code/HelixAgent/actions/workflows/ci-cd.yml/badge.svg?branch=main" alt="Enterprise CI"></a>
  <a href="https://github.com/CoreyLeath-code/HelixAgent/actions/workflows/aws-event-lake.yml"><img src="https://github.com/CoreyLeath-code/HelixAgent/actions/workflows/aws-event-lake.yml/badge.svg?branch=main" alt="AWS Agent Event Lake"></a>
  <a href="https://github.com/CoreyLeath-code/HelixAgent/actions/workflows/security.yml"><img src="https://github.com/CoreyLeath-code/HelixAgent/actions/workflows/security.yml/badge.svg?branch=main" alt="Security and supply chain"></a>
  <a href="https://github.com/CoreyLeath-code/HelixAgent/actions/workflows/release.yml"><img src="https://github.com/CoreyLeath-code/HelixAgent/actions/workflows/release.yml/badge.svg?branch=main" alt="Release validation"></a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.10%20%7C%203.11-3776AB?logo=python&logoColor=white" alt="Python 3.10 and 3.11">
  <img src="https://img.shields.io/badge/FastAPI-API-009688?logo=fastapi&logoColor=white" alt="FastAPI">
  <img src="https://img.shields.io/badge/State-SQLite%20checkpoints-003B57?logo=sqlite&logoColor=white" alt="SQLite checkpoints">
  <a href="docs/aws-event-lake.md"><img src="https://img.shields.io/badge/AWS-Data%20Firehose%20%2B%20S3-FF9900?logo=amazonwebservices&logoColor=white" alt="AWS Data Firehose and S3"></a>
  <img src="https://img.shields.io/badge/Benchmarks-reproducible-2E8B57" alt="Reproducible benchmarks">
  <img src="https://img.shields.io/badge/Docker-non--root-2496ED?logo=docker&logoColor=white" alt="Docker">
  <a href="https://helixagent-mzekflcbhda4zdchpyhjum.streamlit.app/"><img src="https://img.shields.io/badge/Live%20demo-Streamlit-FF4B4B?logo=streamlit&logoColor=white" alt="Live Streamlit demo"></a>
</p>

HelixAgent is a durable Python agent runtime built around a bounded plan/execute/observe/replan loop with governed tools, approval gates, and SQLite checkpoints. Its included planner is deterministic and rule-based, with opt-in agentic RAG for run-local documents, adaptive query refinement, and citation-grounded answers. An optional generation adapter can provide model-backed synthesis; no hosted model provider is bundled. NumPy is the default cosine-similarity backend. The optional C++ ctypes binding is an FFI demonstration, not a performance claim; a scale-stable Python implementation is retained only for NumPy-unavailable environments.

The runtime can also mirror **allowlisted lifecycle metadata** to Amazon Data Firehose for buffered delivery into a private Amazon S3 event lake. This export is disabled by default and is deliberately separate from SQLite: SQLite remains the source of truth for resumability, while Firehose/S3 is an optional audit and analytics mirror.

## Production-readiness roadmap

The v1.2.0 candidate focuses on protected single-tenant API access, durable
dispatch intent, fail-closed interruption recovery, non-retryable side effects,
and separate checkpoint readiness. Phase 2 adds bounded admission, tool worker
capacity, finite JSON output limits and bounded POST bodies. Phase 3A adds
transactional dispatch, idempotent submission and single-process restart recovery.
Phase 3B adds local execution ownership, bounded backlog and conservative backup/restore.
Phase 4A introduces optional named principals, run ownership and durable approval attribution.
Phase 4B adds offline retention, replay-prevention tombstones and allowlisted approval audit export. See the
[roadmap and deployment boundaries](docs/PRODUCTION_READINESS.md).
Local mode is for trusted development only. Run one API process against the
SQLite database. Phase 5 adds a dedicated [Kubernetes reference chart](deploy/helm/helixagent)
and [deployment runbook](docs/KUBERNETES_REFERENCE.md). The legacy `helm/` and
`infra/helm/agentic-ai-assistant/` examples are unsupported; no HA claim. Phase 6 adds a minimal API image,
image vulnerability policy, image SBOM and build-once digest-verified promotion.
Phase 7 adds [HTTP workload and restart evidence](docs/OPERATIONS.md), with proposed
operational objectives and explicit performance boundaries. See [v1.2.0 release preparation](docs/RELEASE_PREPARATION.md) for measured results, residual risk and pending publication checks.

## Reviewer map

| Engineering claim | Where to verify it |
|---|---|
| Resumable bounded execution | [Runtime architecture](#runtime-architecture), [`tests/test_autonomous_runtime.py`](tests/test_autonomous_runtime.py) |
| Agentic RAG and source provenance | [RAG architecture and usage](docs/AGENTIC_RAG.md), [`tests/test_agentic_rag.py`](tests/test_agentic_rag.py) |
| Tool gating and runtime invariants | [System design flow](#system-design-flow), [`tests/test_runtime_invariants.py`](tests/test_runtime_invariants.py) |
| API behavior | [`tests/test_api.py`](tests/test_api.py) and [test workflows](#test-and-container-workflows) |
| Vector backend selection | [Vector benchmark](#vector-operations-benchmark) and [`tests/test_vector_backends.py`](tests/test_vector_backends.py) |
| Reproducible measurements | [Research metrics](#research-metrics-and-benchmarks), not production latency guarantees |

**Evidence boundary:** the included planner, retriever and default RAG synthesizer are deterministic; the optional generator protocol is an extension point, not a bundled or evaluated model provider.

## Features

- **Bounded autonomous execution:** A typed plan/execute/observe/replan loop enforces iteration and tool-call budgets.
- **Agentic RAG:** Run-scoped knowledge, BM25-style lexical retrieval, adaptive coverage-based query refinement, source citations, explicit insufficient-evidence responses, and optional injected generation.
- **Deterministic planning and vector backends:** The typed planner protocol uses a rule-based default; NumPy/BLAS is the default vector path, while the opt-in `ctypes` binding demonstrates C++ interop.
- **Resilient fallbacks:** The pure-Python vector implementation is used only if the declared NumPy dependency is unavailable.
- **FastAPI service:** `/`, `/health`, `/predict`, durable run, and approval endpoints with generated OpenAPI documentation.
- **Observability:** Prometheus metrics and OpenTelemetry instrumentation are attached to the API.
- **AWS agent event lake:** Optional batched `PutRecordBatch` export of redacted run/task/approval lifecycle metadata to Amazon Data Firehose and GZIP-compressed S3 objects.
- **Interactive demo:** A Streamlit interface exercises the same agent runtime.
- **Container delivery:** Multi-stage Docker build, compiled C++ extension, non-root runtime, and container health check.
- **Automated assurance:** Python 3.10/3.11 tests, coverage artifacts, API and Streamlit smoke tests, container validation, AWS event-lake validation, CodeQL, Gitleaks, Trivy, dependency auditing, and CycloneDX SBOM generation.
- **Durable autonomy:** Budgeted plan/execute/observe/replan runs, SQLite checkpoints, retries, tool timeouts, explicit approval gates, and resumable run APIs.

## System design flow

```mermaid
flowchart LR
    user["Client or Streamlit user"] --> api["FastAPI service"]
    api --> runtime["Bounded autonomous runtime"]
    runtime --> planner["Rule-based planner\n(typed Planner protocol)"]
    runtime --> registry["Governed tool registry"]
    registry --> gate{"Approval required?"}
    gate -- "yes" --> approval["Explicit operator decision"]
    approval -- "approved" --> tool["Tool execution"]
    approval -- "denied" --> failed["Fail closed and persist result"]
    gate -- "no" --> tool
    tool --> rag["RAG retrieval and cited synthesis"]
    rag --> evidence["Run-local documents and observations"]
    rag -. "coverage gap: refined retrieval" .-> runtime
    runtime --> store["SQLite run checkpoints"]
    runtime -. "allowlisted lifecycle metadata" .-> sink["Optional event sink"]
    sink -. "HELIXAGENT_EVENT_SINK=firehose" .-> firehose["Amazon Data Firehose"]
    firehose --> s3["Private S3 event lake"]
    api -. "metrics and traces" .-> observability["Prometheus and OpenTelemetry"]
```

Every state transition is owned by the runtime and persisted through the checkpoint store. The optional event sink observes those transitions without replacing checkpoint durability. The included planner is deterministic and rule-based; a planner protocol exists for extension, but the repository does not ship a hosted model provider or a distributed scheduler.

## Runtime architecture

```mermaid
flowchart TB
    request["Prompt / API request"] --> plan["Plan"]
    plan --> execute["Execute governed task"]
    execute --> observe["Observe outcome"]
    observe --> replan{"Terminal state or budget exhausted?"}
    replan -- "no" --> plan
    replan -- "yes" --> result["Persisted terminal result"]

    execute --> retrieval["Rank run-local document chunks"]
    retrieval --> coverage{"Uncovered query terms?"}
    coverage -- "budget remains" --> plan
    coverage -- "stop" --> synthesis["Cited synthesis or abstention"]
    synthesis --> result

    execute --> vector["Cosine-similarity dispatch"]
    vector --> numpy["NumPy / BLAS default"]
    vector -. "explicit opt-in" .-> cpp["C++ ctypes interop demo"]
    vector -. "NumPy unavailable" .-> python["Pure-Python fallback"]
```

The runtime separates policy from mechanism: planners propose typed tasks, the runtime owns budgets and state transitions, the registry owns tool risk and timeout policy, and the store owns durability. This keeps a future model planner from bypassing execution invariants.

| Concern | Design decision | Operational tradeoff |
|---|---|---|
| Recovery | Checkpoint every run transition in SQLite | Simple single-node durability; distributed workers require leases and a shared store |
| Safety | Pause write/destructive tools for explicit approval | Safer default with additional operator latency |
| Runaway control | Bound iterations, tool calls, retries, and tool duration | Predictable cost; a valid long task may exhaust its budget |
| Planner extensibility | Typed `Planner` protocol with rule-based default | Credential-free execution; no model provider is implemented |
| Agentic RAG | Bounded lexical retrieval, iterative evidence critique and cited synthesis | Offline and inspectable; lexical coverage is not semantic validation |
| Event export | Optional bounded Firehose queue, disabled by default | Cloud telemetry can drop or duplicate records without affecting run correctness |
| Vector interop and fallback | NumPy/BLAS default, optional C++ ctypes binding, Python degradation path | Portable behavior; C++ demonstrates FFI and is not claimed to beat BLAS |

Runtime invariants are covered by tests: terminal states are persisted, denied tools are never executed, budget exhaustion fails closed, retries are bounded, and timeout responses do not wait for a slow handler. The database location is configurable with `HELIXAGENT_RUN_DB`; the container uses the writable non-root path `/app/data/helixagent_runs.db`.

## Agentic RAG — retrieval, critique, refinement and grounded answers

Enable RAG by supplying a `rag` object when creating a durable run. The default planner
selects the local knowledge tools, retrieves ranked chunks, evaluates uncovered query terms,
and inserts focused retrieval steps only when the run has budget. It then generates
cited source extracts or explicitly abstains if nothing relevant is found.

```bash
curl -X POST http://localhost:8000/runs \
  -H 'Content-Type: application/json' \
  -d '{
    "objective": "Backups and restore",
    "rag": {
      "documents": [
        {"id": "backups", "text": "Backups run nightly."},
        {"id": "restore", "text": "Restore uses snapshots."}
      ],
      "top_k": 1,
      "max_rounds": 3
    },
    "tool_budget": 6,
    "max_iterations": 6
  }'
```

After starting the API, submit the request and poll `GET /runs/{run_id}` using
the returned ID. Inspect `final_output` and the `rag_synthesize` observation
for citation IDs, evidence status, uncovered terms and retrieval round count.
Each citation refers to precise character offsets in a submitted document, and
each adaptive retrieval step is checkpointed.

- **Default:** deterministic extractive synthesis, no credentials or external vector store.
- **Extension:** inject a trusted `RagGenerator` for model-backed synthesis; generated citation IDs
  are validated against retrieved evidence, but factual entailment is not verified.
- **Boundaries:** request-local corpus, 24,000 source bytes, up to 12 documents, up to 3 hits per
  retrieval and 4 successful retrieval rounds. Existing API authentication, body limits, timeouts,
  tool budgets and SQLite persistence apply. The legacy `/predict` endpoint is unchanged.

See [Agentic RAG architecture, API, Python adapter and evidence tests](docs/AGENTIC_RAG.md)
for the complete contract. Run `python -m pytest tests/test_agentic_rag.py -v` to verify it.

## AWS agent event lake — Amazon Data Firehose + S3

The optional AWS path exports only the `AgentEvent` allowlist defined under `agent/telemetry/`. Raw objectives, tool arguments, observation outputs, approval reasons, and final outputs are not fields in the export schema.

```mermaid
flowchart LR
    Runtime[AutonomousRuntime] --> SQLite[(SQLite checkpoints)]
    Runtime -. redacted events .-> Queue[Bounded in-memory queue]
    Queue --> Batch[PutRecordBatch]
    Batch --> Firehose[Amazon Data Firehose]
    Firehose --> S3[(Private versioned S3 bucket)]
    Firehose --> CW[CloudWatch delivery logs]
```

Supported lifecycle events include `run.submitted`, `run.started`, `plan.created`, task start/completion/retry/failure, approval request/decision, budget exhaustion, and terminal run outcomes.

Enable the producer only when an AWS workload identity is available:

```bash
HELIXAGENT_EVENT_SINK=firehose
HELIXAGENT_FIREHOSE_STREAM=helixagent-agent-events
AWS_DEFAULT_REGION=us-east-1
```

Optional producer controls:

```bash
HELIXAGENT_FIREHOSE_QUEUE_SIZE=1000
HELIXAGENT_FIREHOSE_BATCH_SIZE=100
HELIXAGENT_FIREHOSE_FLUSH_SECONDS=1.0
```

The Firehose producer is deliberately **fail-open**. Queue saturation, SDK errors, or partial batch failures increment telemetry metrics but do not turn an otherwise valid agent run into a failure. Process termination can lose queued mirror events, and retries can create duplicates; S3 must not be treated as the transactional checkpoint database.

Terraform under `infra/aws-event-lake/` defines a private S3 bucket with public-access blocking, versioning, SSE-S3 encryption, lifecycle retention, a direct-put Firehose stream with GZIP/time-partitioned S3 delivery, CloudWatch delivery logs, a Firehose service role, and a least-privilege workload writer policy containing `firehose:PutRecord` and `firehose:PutRecordBatch`.

```bash
cd infra/aws-event-lake
terraform fmt -check -recursive
terraform init -backend=false
terraform validate
```

The dedicated GitHub Actions workflow validates the event producer tests and Terraform configuration without AWS credentials. It does **not** run `terraform apply`, create billable resources, prove live Firehose-to-S3 delivery, or establish cloud throughput/durability. See [AWS agent event lake](docs/aws-event-lake.md) for deployment, IAM, S3 layout, failure semantics, and the validation boundary.

### Firehose producer metrics

| Metric | Purpose |
|---|---|
| `helixagent_firehose_records_total{status}` | Queued, delivered, error, and dropped lifecycle records |
| `helixagent_firehose_batch_size` | Records submitted per `PutRecordBatch` call |
| `helixagent_firehose_queue_depth` | Current in-memory producer queue depth |
| `helixagent_firehose_delivery_seconds` | SDK batch-call wall-clock duration |

## Research metrics and benchmarks

The benchmark is a deterministic microbenchmark of orchestration plus SQLite checkpoints. It does **not** include network search, model inference, provider latency, Firehose delivery, or S3 persistence latency.

### Measurement protocol

- Warm up the process before collecting samples, then run a fixed number of sequential executions.
- Use `time.perf_counter()` for latency measurement and nearest-rank percentiles for p95.
- Create a fresh SQLite database for each invocation and record environment metadata in the JSON output.
- Treat results as local regression evidence only: they are neither service-level objectives nor a claim about concurrent or production capacity.

| Metric | Reference result |
|---|---:|
| Successful runs | 200/200 (100%) |
| End-to-end latency, p50 | 7.798 ms |
| End-to-end latency, p95 | 8.629 ms |
| Checkpoint read latency, p50 | 0.092 ms |
| Checkpoint read latency, p95 | 0.119 ms |
| Sequential throughput | 125.666 runs/s |

Reference environment: Python 3.12.13, Windows 11 build 26200, AMD64; 20 warmups, 200 measured runs, two deterministic tasks per run, measured July 22, 2026. These are reference observations, not production SLOs or cross-hardware claims. Reproduce locally with:

```bash
python -m benchmarks.autonomy_runtime --iterations 200 --warmup 20
python -m benchmarks.vector_ops --output vector-ops-results.json
```

See [benchmark methodology and limitations](docs/BENCHMARKS.md) for metric definitions and the evaluation boundary. CI also uploads a fresh `benchmark-results.json` artifact on Python 3.11.

## Vector-operations benchmark

The vector benchmark measures the NumPy default, the optional C++ ctypes backend when its shared library is present, and the pure-Python implementation. It reports measurements from the machine that runs it; it does not rank backends or claim that C++ outperforms BLAS.

~~~bash
python -m benchmarks.vector_ops --sizes 128 1024 10000 --warmup 10 --repetitions 100 --output vector-ops-results.json
~~~

| Backend | 128 | 1k | 10k |
|---|---|---|---|
| NumPy | <fill after running: python -m benchmarks.vector_ops> | <fill after running: python -m benchmarks.vector_ops> | <fill after running: python -m benchmarks.vector_ops> |
| C++ ctypes (when available) | <fill after running: python -m benchmarks.vector_ops> | <fill after running: python -m benchmarks.vector_ops> | <fill after running: python -m benchmarks.vector_ops> |
| Pure Python | <fill after running: python -m benchmarks.vector_ops> | <fill after running: python -m benchmarks.vector_ops> | <fill after running: python -m benchmarks.vector_ops> |

## Evidence boundaries

The CI matrix exercises Python 3.10 and 3.11 quality/tests, container API health, and Streamlit startup; security and supply-chain workflows run separately. Runtime contract coverage includes terminal-run idempotence, approval gating, bounded retries and budgets, persisted failure for unknown tools, Python vector fallback properties, and allowlisted lifecycle-event emission. The AWS event-lake workflow validates producer behavior against a fake Firehose client plus Terraform formatting/provider initialization/validation; it does not make a live-AWS deployment claim. The C++ path remains optional and environment-dependent; it is an FFI demonstration rather than a claim of better performance than NumPy.

For the full claim-to-evidence map, invariant definitions, AWS integration boundary, and reproducible statistical primitives, see [claims matrix](docs/CLAIMS_MATRIX.md), [runtime invariants](docs/RUNTIME_INVARIANTS.md), [AWS event lake](docs/aws-event-lake.md), and [evaluation notes](benchmarks/eval/README.md).

## Quick start

Requires Python 3.10 or newer.

```bash
git clone https://github.com/CoreyLeath-code/HelixAgent.git
cd HelixAgent
python -m venv .venv
```

Activate the environment, then install and run the API:

```bash
# macOS/Linux
source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn api.main:app --reload
```

Open [Swagger UI](http://localhost:8000/docs), or verify the service:

```bash
curl http://localhost:8000/health
curl -X POST http://localhost:8000/predict \
  -H "Content-Type: application/json" \
  -d '{"prompt":"Compare vectors and summarize the result."}'
```

Run the Streamlit demo locally:

```bash
streamlit run streamlit_app.py
```

### Run the published container

Tagged releases publish the validated image to GitHub Container Registry. After the release workflow succeeds, pull the matching version and run the API:

```bash
docker pull ghcr.io/coreyleath-code/helixagent:1.1.0
docker run --rm -p 8000:8000 ghcr.io/coreyleath-code/helixagent:1.1.0
```

Then verify it with `curl http://localhost:8000/health`.

For an isolated package-build check, use the release gate's packaging path:

```bash
python -m pip install --upgrade build
python -m build
python -m venv .venv-wheel-check
# activate .venv-wheel-check, then:
pip install dist/*.whl
python -c "import agent, api, src; print('wheel import succeeded')"
```

## Test and container workflows

```bash
pip install -r requirements-dev.txt
pytest tests -v --cov=agent --cov=api --cov=src --cov-report=term-missing
pytest tests/test_telemetry.py tests/test_autonomous_runtime.py -v
ruff check api agent src tests streamlit_app.py
python -m benchmarks.autonomy_runtime --iterations 200 --warmup 20
terraform -chdir=infra/aws-event-lake fmt -check -recursive
terraform -chdir=infra/aws-event-lake init -backend=false
terraform -chdir=infra/aws-event-lake validate
docker build -t helixagent .
docker run --rm -p 8000:8000 helixagent
```

## Releases and reproducibility

Maintainers create releases by pushing a validated semantic-version tag; the tag workflow validates the exact commit before it can create a GitHub Release and then publishes the validated GHCR image.

~~~bash
git tag -a vX.Y.Z -m "vX.Y.Z"
git push origin vX.Y.Z
~~~

Release artifacts include the deterministic source archive, SHA-256 checksum, CycloneDX SBOM, and reproduction instructions. See [release procedure and evidence artifacts](docs/RELEASING.md) for the required changelog/version update, validation, and reproducibility guidance.

### Reproduce an evidence run

1. Start from a clean checkout and record the commit with `git rev-parse HEAD`.
2. Create a fresh virtual environment and install `requirements-dev.txt`.
3. Run the test, static-analysis, and benchmark commands below without changing the workload.
4. Retain the benchmark JSON output, Python version, operating-system details, and CPU details with the commit SHA.
5. Compare revisions on the same host; report distributions and environment changes rather than treating a single mean as a portability claim.

```bash
pytest tests -v --cov=agent --cov=api --cov=src --cov-report=term-missing
ruff check api agent src tests streamlit_app.py
python -m benchmarks.autonomy_runtime --iterations 200 --warmup 20 > autonomy-results.json
python -m benchmarks.vector_ops --sizes 128 1024 10000 --warmup 10 --repetitions 100 --output vector-ops-results.json
```

## Extended questions and answers

### Is HelixAgent a model-backed agent?

The shipped planner and default RAG synthesizer are deterministic. The RAG generator and planner protocols support trusted model-backed extensions, but no hosted model provider is bundled or evaluated.

### What makes a run durable?

The runtime checkpoints run state in SQLite. A run can be restored by ID, and terminal states are persisted so a completed run is not executed twice. This is single-node durability, not a distributed-workflow guarantee.

### Does the S3 event lake replace SQLite?

No. SQLite remains the authoritative checkpoint store. Firehose/S3 is an optional best-effort mirror for redacted operational event history and can drop or duplicate records without changing run correctness.

### How are risky tools governed?

Tools carry risk and timeout policy. A tool that requires approval pauses until an explicit decision is supplied; a denied action is not executed and its result is persisted.

### What happens when a task runs too long?

Iteration, tool-call, retry, and tool-duration budgets constrain execution. When a bound is exhausted, the runtime fails closed and records the terminal state rather than continuing unbounded work.

### Which vector implementation is used by default?

NumPy/BLAS is the default backend. The C++ ctypes path is opt-in and demonstrates safe native interop; it is not described as a performance replacement for BLAS. Pure Python is used only when NumPy is unavailable.

### What do the published benchmark numbers prove?

They describe one documented local microbenchmark of deterministic orchestration and SQLite checkpoints. They exclude external network calls, model inference, concurrent load, Firehose/S3 delivery, and provider cost; they are not production latency or quality claims.

### How can I verify the repository's release evidence?

Run the reproducibility commands above, inspect the workflow artifacts, and—after a version tag is validated—compare the GitHub Release's deterministic source archive checksum and CycloneDX SBOM to the tagged commit.

## Project map

```text
api/                    FastAPI application and monitoring
agent/                  Autonomous runtime, planner/tool contracts, and optional C++
agent/autonomy/rag.py   Adaptive retrieval, lexical evidence critique and cited synthesis
agent/autonomy/rag_models.py  Run-scoped knowledge and generator contracts
agent/telemetry/        Redacted lifecycle-event schema and optional Firehose producer
infra/aws-event-lake/   Isolated Terraform for Firehose, S3, CloudWatch, and IAM
docs/                   Engineering, deployment, and AWS event-lake notes
src/                    Data and application services
tests/                  Unit, API, telemetry, and data-processing tests
.github/workflows/      CI, AWS validation, security, and release automation
```

## Project status

HelixAgent is an engineering portfolio project and reference implementation, not a managed commercial AI platform. The repository focuses on modularity, graceful degradation, observable services, automated validation, secure delivery, and evidence-backed claims.

The Firehose/S3 integration is implemented and CI-validated at the producer/IaC level. Normal PR CI does not provision or benchmark live AWS infrastructure.

See [Autonomous runtime](docs/AUTONOMY.md), [AWS agent event lake](docs/aws-event-lake.md), [Security](SECURITY.md), [Contributing](CONTRIBUTING.md), [Changelog](CHANGELOG.md), and [deployment hygiene](docs/L6_DEPLOYMENT_HYGIENE.md).


---

## Ownership, promotion, and operational lifecycle

**Accountable owner:** [Corey Leath](https://github.com/CoreyLeath-code) maintains this portfolio repository. Contributions and operational changes should be traceable through GitHub issues, pull requests, review, and a versioned release record.

**Evidence boundary:** this repository documents a reproducible engineering project. It must not be interpreted as a claim of a continuously operated production service, live customer deployment, or managed staging environment unless that evidence is explicitly linked here.

| Lifecycle stage | Ownership and control | Promotion evidence |
|---|---|---|
| **Develop** | The change owner works in an isolated branch or local environment, uses example configuration rather than secrets, and updates tests and documentation with the code. | Local validation plus the repository's automated checks where configured. |
| **Stage** | The maintainer validates the deployable artifact and environment-specific configuration before a production promotion. | No always-on hosted staging environment is asserted by this README; staging must use non-production credentials/data and record validation results. |
| **Produce** | The maintainer approves a versioned release only after required checks, security review, and rollback expectations have been evaluated. | A Git tag, release notes, immutable artifact or image digest where applicable, and a documented rollback target. |
| **Monitor** | The maintainer owns service health, error, latency, data/model-quality, and security signals appropriate to the project. | Logs, metrics, dashboards, alerts, and an incident record where an operational deployment exists. |

### Operating expectations

- Treat configuration, credentials, datasets, model artifacts, and infrastructure state as environment-specific; do not commit secrets or production data.
- Block promotion when automated validation, dependency/security checks, or release evidence is incomplete.
- Record material incidents, remediation, and follow-up work in GitHub so ownership survives handoffs.
- Reassess this lifecycle when the project gains a real hosted environment, service-level objective, on-call rotation, or regulated-use case.

*Lifecycle statement added during the portfolio L6 audit on 2026-11-11.*
