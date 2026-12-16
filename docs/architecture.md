# HelixAgent Runtime Architecture

## High-level overview

HelixAgent is a single-service Python reference implementation of a bounded
plan/execute/observe/replan runtime. The shipped planner is deterministic and
rule-based; the planner protocol can support other implementations, but no bundled
hosted model provider, Java planner, or distributed scheduler is part of the runtime.

| Layer | Implementation | Role |
|---|---|---|
| Planner | Python | Deterministic typed-task proposal |
| Runtime | Python | Budgets, approval gates, retries, timeouts, and SQLite checkpoints |
| Agentic RAG | Python / BM25-style lexical ranking | Run-local corpus, adaptive retrieval, citation-grounded synthesis and optional generation adapter |
| Vector operations | NumPy, optional C++ ctypes, Python | NumPy/BLAS default; C++ is an FFI demonstration; Python degrades when NumPy is unavailable |
| Service | FastAPI | Health, prediction, Prometheus, and OpenTelemetry endpoints |

## Execution flow

~~~mermaid
flowchart LR
    A[User prompt] --> B[Rule-based planner]
    B --> C[Python autonomous runtime]
    C --> D[SQLite checkpoints]
    C --> E[Governed tool registry]
    E --> R[Agentic RAG tools]
    R --> S[Ranked source chunks and citations]
    S --> J{Uncovered evidence terms?}
    J -- "remaining budget" --> C
    J -- "stop" --> K[Cited synthesis or abstention]
    K --> D
    E --> F[NumPy cosine similarity default]
    F -. opt-in interop .-> G[Optional C++ ctypes binding]
    F -. NumPy unavailable .-> H[Pure-Python cosine similarity]
    C --> I[FastAPI response]
~~~

The runtime owns state transitions and execution bounds; the tool registry owns
risk and timeout policy; SQLite owns local checkpoint persistence. The optional
C++ shared library is not selected by default and is not presented as a
performance replacement for NumPy/BLAS.

## Agentic RAG subsystem

A RAG request adds a validated corpus snapshot to its goal. The default planner
routes it to read-only retrieval and synthesis tools. The runtime critiques each
successful retrieval observation and, if coverage is incomplete and budget remains,
inserts a refined retrieval task. Synthesis returns cited excerpts by default;
a trusted Python generation adapter may emit structured cited claims instead.
The registry validates tool outputs and the checkpoint stores the exact evidence
used to produce the final answer.

This is lexical, run-local retrieval, not a distributed vector store or an
evaluated model-backed reasoner. The existing vector operations remain a separate
capability. See [Agentic RAG](AGENTIC_RAG.md) for the control-flow diagram,
limits, provenance contract and runnable examples.
