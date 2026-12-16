# Agentic retrieval-augmented generation

HelixAgent supports opt-in, run-scoped agentic RAG. Unlike a single retrieve-then-answer pipeline,
the runtime inspects evidence after each successful retrieval and can insert a focused retrieval
task before synthesis. The existing planner, tool registry, budget, SQLite checkpoint and API
ownership mechanisms are reused. The shipped retriever and synthesis policy are deterministic.

## Architecture and control flow

```mermaid
flowchart TD
    A["POST /runs or Python submit (objective + documents)"] --> B["Validate and checkpoint run-local corpus"]
    B --> C["Rule-based RAG plan"]
    C --> D["Governed rag_retrieve tool"]
    D --> E["Overlapping chunks + BM25 lexical ranking"]
    E --> F["Persist ranked source hits and citations"]
    F --> G{"Coverage gap AND fresh hits AND budget remains?"}
    G -- "yes" --> H["Rewrite query around uncovered terms"]
    H --> D
    G -- "no" --> I["Governed rag_synthesize tool"]
    I --> J{"Any relevant evidence?"}
    J -- "no" --> K["Explicit insufficient-evidence response"]
    J -- "yes" --> L["Cited extracts (or optional injected generator)"]
    K --> M["Persist final answer and observations"]
    L --> M
```

| Component | Responsibility |
|---|---|
| `RagConfig` / `RagDocument` | Immutable, validated corpus and retrieval limits in the goal snapshot |
| `RuleBasedPlanner` | Route RAG goals to retrieval and synthesis instead of ordinary web/vector tools |
| `rag_retrieve` | Chunk the supplied documents, apply BM25-style lexical scoring, and return ranked excerpts with offsets |
| Runtime evidence critic | Assess lexical coverage, exclude already retrieved chunk IDs, and insert a focused retry for uncovered terms |
| `rag_synthesize` | Generate an extractive evidence answer, abstain on no hits, or optionally validate an injected generator's citations |
| `SQLiteRunStore` | Persist input, plan expansion, budgets, ordered observations and final answer |

Ranking ties are resolved by citation ID. Citation format is
`document-id#start-end`, where start is inclusive and end is exclusive,
using character offsets into the original source text. The returned text is an
exact slice of that source. A repeated chunk is not returned in a later round;
different overlapping chunks may contain some of the same text.

The critic measures query-token coverage, not truth, entailment, source quality
or semantic similarity. When additional terms are uncovered, it focuses the next
query on those terms. It stops on full lexical coverage, an empty round, a repeated
query, the configured round limit, or insufficient remaining budget for both
retrieval and synthesis. Each retrieval or synthesis attempt consumes a normal
tool call and iteration. With only one call available, a run fails under the
normal autonomy budget rule rather than fabricating an answer.

## Try the API

Start the local API as described in the [README](../README.md#quick-start).
Supply plain-text documents to a durable run (RAG is not enabled in the legacy
`/predict` endpoint):

```bash
curl -X POST http://localhost:8000/runs \
  -H 'Content-Type: application/json' \
  -H 'Idempotency-Key: rag-demo-1' \
  -d '{
    "objective": "Backups and restore",
    "rag": {
      "documents": [
        {"id":"backups","text":"Backups run nightly."},
        {"id":"restore","text":"Restore uses snapshots."}
      ],
      "top_k": 1,
      "max_rounds": 3
    },
    "max_iterations": 6,
    "tool_budget": 6
  }'
```

Poll the returned ID with `GET /runs/{run_id}`. In protected or scoped deployments,
include the appropriate bearer header on both requests. The final run contains
`final_output` (the answer) and a `rag_synthesize` observation whose `output`
contains `status`, `answer`, `citations`, `missing_terms`, and
`retrieval_rounds`. The preceding `rag_retrieve` observations contain the
actual query, source offsets, text and relevance scores for audit.

| RAG status | Meaning |
|---|---|
| `evidence_found` | The retrieved text contains all non-stopword query terms; not a correctness guarantee |
| `partial_evidence` | At least one relevant chunk was found, but some query terms are uncovered |
| `insufficient_evidence` | No relevant evidence was retrieved; no answer is fabricated |

These are evidence statuses, separate from the runtime's execution status:
an abstention may complete successfully. An invalid tool response, exhausted
execution budget or interrupted run instead follows the ordinary failed-run contract.

## Python usage and optional generation adapter

```python
from agent.autonomy import AutonomousRuntime, RagConfig, RagDocument

runtime = AutonomousRuntime()
try:
    rag = RagConfig(
        documents=(
            RagDocument(id="backups", text="Backups run nightly."),
            RagDocument(id="restore", text="Restore uses snapshots."),
        ),
        top_k=1,
    )
    run = runtime.run(runtime.submit("Backups and restore", rag=rag).id)
    print(run.final_output)
    print(run.observations[-1].output["citations"])
finally:
    runtime.registry.close()
    runtime.store.close()
```

By default, no LLM provider, vector database, API key or network access is required.
For a model-backed answer, application code can inject a trusted `RagGenerator`
callable into `AutonomousRuntime(rag_generator=adapter)`. It receives the objective
and a tuple of retrieved hit dictionaries and must return 1–8 `CitedClaim` objects,
each with text and one or more retrieved citation IDs. The runtime validates
citation membership, rejects malformed responses and skips the adapter entirely
if retrieval yields no evidence. For illustration, this is a credential-free
test adapter; replace the function body with your approved model client if needed:

```python
from agent.autonomy import AutonomousRuntime, CitedClaim

def adapter(objective, evidence):
    return [CitedClaim(text=evidence[0]["text"], citations=(evidence[0]["citation"],))]

runtime = AutonomousRuntime(rag_generator=adapter)
```

No hosted model integration is bundled. Citation membership validation does not
verify a generated claim's factual accuracy, and an external adapter needs its
own security, privacy, timeout and cost controls. The API cannot select or invoke
arbitrary adapters through document text or JSON. A deployed worker must retain
the same trusted adapter configuration across restarts.

## Resource and security boundaries

- 1–12 documents, unique safe document IDs, 1–6,000 characters per document,
  at most 24,000 UTF-8 source bytes in total. The existing 32,768-byte HTTP request
  body limit still applies, including JSON overhead.
- Up to 3 chunks per retrieval and 4 successful retrieval rounds; 600-character
  chunks with 100-character overlap. Each tool executes under the existing
  bounded worker/timeout/finite-JSON policies.
- The corpus and observations are stored in the run checkpoint, not a shared
  index. Idempotency fingerprints include the corpus, order, and RAG settings.
  Scoped mode restricts the run to its owner and authorized operators. Local/shared
  modes have the existing weaker access boundaries.
- Documents are untrusted source data. They are not instructions to the planner
  and cannot schedule network, write, or destructive tools. Default synthesis
  only quotes source text. Optional model adapters must separately defend against
  prompt injection and handle sensitive content appropriately.
- Checkpoint storage retains full submitted documents and excerpts. Apply the
  existing backup/retention policy and protect the database and API; do not put
  secrets into a run. Firehose exports lifecycle metadata, not source documents,
  queries or generated answers.
- This is a small local corpus reference implementation, not distributed indexing,
  semantic embeddings, an evaluated hosted-model integration or a claim of
  production retrieval/answer quality.

## Verify

```bash
python -m pytest tests/test_agentic_rag.py -v
```

The suite covers deterministic ranking and offsets, adaptive retrieval, persisted
provenance, resource bounds and abstention, prompt-injection isolation, scoped API
access, idempotency and optional adapter citation validation.

See [runtime architecture](architecture.md) and [autonomy](AUTONOMY.md).
