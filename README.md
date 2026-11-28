# CodeLore AI — Codebase Institutional Memory Graph

A GraphRAG + code-archaeology engine that answers *"why was this written this way?"* questions about a codebase by combining a chronological knowledge graph over commit history with hybrid semantic retrieval and a self-correcting agentic loop.

---

## Architecture Overview

```
Raw Git History (E:\LeadFlow CRM)
        │
        ▼
[ Phase 1: Data Ingestion & AST Parsing ]
  ├── CommitRecord
  └── FunctionChange (TypeScript / TSX / Python symbol mapping)
        │
        ├────────────────────────────────┐
        ▼                                ▼
[ Phase 2: Knowledge Graph ]     [ Phase 3: Semantic Layer ]
  • NetworkX MultiDiGraph          • ChromaDB Vector Store
  • Nodes: Function, File,         • BM25Plus Lexical Index
    Commit, Developer              • Metadata: commit hash + symbols
  • Edges: MODIFIED, AUTHORED,
    CONTAINS, PRECEDES
        │                                │
        └────────────────┬───────────────┘
                         ▼
             [ Phase 4: Hybrid Retrieval ]
               • Entry Point Resolver (BM25 + ChromaDB RRF)
               • Multi-hop Graph Traversal (along PRECEDES chains)
               • Chronological Evidence Chain Assembly
                         │
                         ▼
             [ Phase 5: Self-Correction Agentic Loop ]
               • Judge Call: Evaluates evidence sufficiency
               • Query Rewriter: Reformulates queries on missing context
               • Max 2 retries with honest fallback
                         │
                         ├────────────────────────────────┐
                         ▼                                ▼
             [ Phase 6: Answer Synthesis ]    [ Phase 6.5: Repo Report ]
               • Grounded explanation           • Map-Reduce Summarization
               • Commit hash citation audit     • Hotspot Analysis
                         │                                │
                         └────────────────┬───────────────┘
                                          ▼
                             [ Phase 7: Workspace and CLI ]
                               • python main.py serve
                               • python -m interface.cli ask "<question>"
                               • python -m interface.cli report
                               • python -m interface.cli hotspots
                               • python -m interface.cli index
```

---

## Features

- **AST-Based Code Archaeology:** Identifies which functions, React components, hooks, or API route handlers were modified in each commit across Python and TypeScript/TSX codebases.
- **Topological `PRECEDES` Edges:** Chains successive revisions of individual functions over time (`Commit_A -> Commit_B -> Commit_C`), enabling direct causal tracing of a function's evolution without noise.
- **Hybrid Entry-Point Resolution:** Fuses BM25 keyword matching (essential for exact code symbols like `company.delete`) with semantic vector embeddings via Reciprocal Rank Fusion (RRF).
- **Self-Correcting Judge-Rewriter Loop:** Checks whether retrieved commits explain the architectural *why*. If evidence is missing, it reformulates the query up to 2 times or delivers an honest fallback.
- **Deterministic Grounding Verification:** Audits synthesized answers against the actual commit hashes retrieved in the evidence chain, ensuring zero hallucinations.
- **Map-Reduce Repo Narrative & Hotspots:** Automatically groups commits into architectural domains (Leads, Auth, AI Copilot, PDF, Landing Page) and detects heavily revised functions.

---

## CLI Usage

### 1. Indexing the Target Repository
```bash
python -m interface.cli index --repo "E:/LeadFlow CRM"
```
Outputs:
- Total commits extracted (`136`)
- Knowledge graph nodes (`836`) and edges (`2054`)
- BM25 and Vector search chunks indexed

### 2. Asking an Architectural Question
```bash
python -m interface.cli ask "Why was company.delete removed from lead deletion?"
```
Displays:
1. **Self-Correction Trace:** Iterations attempted, query used, and Judge verdict.
2. **Archaeological Evidence Trail:** ASCII chronological tree of modifying commits.
3. **Synthesized Grounded Answer:** Clear explanation citing specific commits (`[87f9cdd]`, `[88a91fa]`).
4. **Grounding Badge:** `[Grounded: Verified]` with verified commit hashes.

### 3. Viewing Discovered Hotspots & Starter Questions
```bash
python -m interface.cli hotspots
```
Displays the top revised functions across the project history (e.g. `LandingPage`, `LeadsPage`, `ClientsOverviewPage`) along with suggested archaeological starter questions.

### 4. Generating the Full Repository Narrative Report
```bash
python -m interface.cli report
```
Runs the Map-Reduce summarizer across all architectural domains and saves the report to `docs/repo_report.md`.

### 5. Opening the Graph Workspace
```bash
python main.py serve
```
Serves the chat and knowledge graph together at `http://127.0.0.1:8000`. Search a symbol, click a node for its commit history, and ask why it changed. The answer highlights the cited commits on the graph.

---

## Evaluation Benchmark

The benchmark harness tests CodeLore AI against 10 real-world architectural questions derived from `E:\LeadFlow CRM` git history:

```bash
python -m tests.eval.run_eval
```

### Results Summary (`docs/eval_results.md`):
- **Answer Accuracy:** **10/10 (100%)**
- **Target Commit Discovery Rate:** **10/10 (100%)**
- **Grounding Verification Rate:** **100% Verified**

---

## Running Automated Tests

```bash
python -m pytest tests/ -v
```
Executes all 12 unit and integration tests across Ingestion, Graph, Retrieval, and Agentic loops.
