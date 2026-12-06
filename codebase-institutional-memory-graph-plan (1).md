# Codebase Institutional Memory Graph — Project Plan

A GraphRAG + code-archaeology system that answers "why was this written this way?" questions about a codebase by combining a knowledge graph over commit history with hybrid semantic retrieval and a self-correcting agentic loop.

**Target repo:** agencyflow-crm project repo

**Conventions carried over from your curriculum:** one-responsibility-per-file, custom exception types per layer, reuse of your existing multi-provider LLM gateway (`providers/base.py`) for every LLM call.

---

## Phase 0 — Scoping & Requirements

**Objective:** Lock down what "done" looks like before writing code.

**Tasks:**
- Confirm the target repo and clone/copy it locally if it isn't already.
- Run `git log --oneline | wc -l` to know your data volume (expect tens to low hundreds of commits for a curriculum project — small enough to process without batching concerns).
- Manually skim 15–20 commit messages. If most are one-liners like "fix bug," flag this now — the archaeology has nothing to dig up. If needed, you can enrich the corpus by also including PR-style descriptions from your own dev notes, if you kept any.
- Write 8–10 concrete "why" questions you want the system to answer (e.g. "why does the retriever use RRF instead of simple score averaging?", "why was the grounding validation step added?"). This is your evaluation set for Phase 8 — write it now, before you've biased yourself by seeing what the system retrieves.
- Decide the tech stack (recommended, reusing what you already know): Python 3.11+, GitPython (or raw `git log` via subprocess), `networkx` for the graph, ChromaDB for the vector store, your existing multi-provider gateway for embeddings + LLM calls, Typer or argparse for the CLI.

**Deliverables:**
- `docs/eval_questions.yaml` — your 8–10 test questions with notes on what a correct answer should reference.
- `docs/scope.md` — one paragraph confirming repo, stack, and constraints (no Issues, local git only).

**Definition of done:** you can point to a specific commit range and specific question set and say "the system succeeds if it can answer N of these correctly, with citations."

---

## Phase 1 — Data Ingestion

**Objective:** Turn raw git history into clean, structured records — no graph or retrieval logic yet.

**Requirements:**
- Extract every commit: hash, author, date, message, and the diff (changed files + hunks).
- Parse each diff to identify *which functions/classes* were touched, not just which files. This is the detail that makes multi-hop traversal possible later — file-level granularity alone is too coarse.

**Tasks:**
1. `ingestion/git_extractor.py` — wraps `git log -p --follow` (or GitPython) to pull raw commit + diff text into memory.
2. `ingestion/diff_parser.py` — parses unified diff hunks, and for Python files, uses the `ast` module to map line ranges in the diff to enclosing function/class names. (This is the fiddly part — a diff hunk touching lines 40–45 needs to be matched against the function whose body spans those lines. Expect to spend real time here; it's the part that separates this from a tutorial project.)
3. `ingestion/models.py` — dataclasses: `CommitRecord` (hash, author, date, message, files_changed), `FunctionChange` (commit_hash, file_path, function_name, change_type: added/modified/removed).
4. `exceptions.py` — add `IngestionError` to your existing exception set (alongside `ProviderError`, `SchemaValidationError`, `DatabaseError`) for malformed diffs or unparseable commits.

**Deliverables:** a script that outputs a clean JSON/JSONL file of `CommitRecord` + `FunctionChange` objects for the whole repo history.

**Definition of done:** run it on your target repo, spot-check 10 commits against `git show <hash>` manually, confirm the extracted function names actually match what changed.

---

## Phase 2 — Graph Construction

**Objective:** Build the structural knowledge graph — the part that makes multi-hop "why" questions answerable.

**Requirements:**
- Node types: `Function`, `File`, `Commit`, `Developer`.
- Edge types: `MODIFIED` (commit → function), `AUTHORED` (developer → commit), `CONTAINS` (file → function), `PRECEDES` (commit → commit, same function, chronological — this is what lets you trace a function's *history*, not just its current state).

**Tasks:**
1. `graph/graph_builder.py` — consumes Phase 1's output, builds a `networkx.MultiDiGraph` with the node/edge types above.
2. `graph/graph_store.py` — serializes the graph to disk (JSON or GraphML) so you don't rebuild it on every run.
3. `graph/graph_queries.py` — core traversal functions: `get_history(function_name)` returns all commits that touched it in order; `get_neighbors(node, depth=N)` for general multi-hop expansion.
4. Add `GraphError` to your exceptions for broken traversals (e.g. node not found, cycle detection if needed).

**Deliverables:** a persisted graph file + a small script that prints the full commit history of any given function by name, for manual verification.

**Definition of done:** pick 3 functions you know changed multiple times; confirm the graph returns their full, correctly-ordered history.

---

## Phase 3 — Semantic Layer (Vector DB)

**Objective:** Build the classic RAG half — a searchable index over the *text* of commit messages and diffs, so natural-language questions can find an entry point into the graph.

**Tasks:**
1. `semantic/chunker.py` — one chunk per commit (message + a short diff summary), not arbitrary token windows. Keep the chunk small enough to embed cleanly but rich enough to be findable.
2. `semantic/embedder.py` — wraps your multi-provider gateway's embedding calls.
3. `semantic/vector_store.py` — Chroma wrapper: `add(chunks)`, `query(text, k)`. Reuse the same patterns as your legal project's Chroma integration.
4. Store each chunk's metadata (commit hash, functions touched) alongside the embedding — this is what lets a vector hit become a graph entry point in Phase 4.

**Deliverables:** a populated Chroma collection; a script that takes a plain-English query and returns the top-k matching commits with metadata.

**Definition of done:** query it with 3–4 of your Phase 0 questions and confirm at least one relevant commit surfaces in the top 5 results, even before any graph logic runs.

---

## Phase 4 — Hybrid Retrieval Engine

**Objective:** Combine semantic search (finds *where* to start) with graph traversal (finds *the full story*).

**Requirements:**
- BM25 or keyword matching alongside vector search, so exact function/variable names aren't missed by pure semantic similarity (same hybrid principle as your legal project's BM25 + Chroma fusion).
- A clear traversal depth limit (start with 2–3 hops) to avoid pulling in irrelevant history.

**Tasks:**
1. `retrieval/entry_point_resolver.py` — runs hybrid search (Phase 3's vector store + a BM25 index over the same chunks) to find the most likely commit(s)/function(s) the question is about.
2. `retrieval/hybrid_retriever.py` — orchestrator: takes the entry point, calls `graph_queries.get_history()` and `get_neighbors()`, assembles the raw evidence set.
3. `retrieval/evidence_assembler.py` — formats the assembled commits/diffs/messages into a clean, ordered evidence chain ready for the LLM steps.
4. Add `RetrievalError` to your exceptions for the case where resolution finds nothing above a confidence threshold.

**Deliverables:** given a question, this layer returns an ordered evidence chain (list of commits with messages, in chronological order) — no LLM involved yet, just retrieval.

**Definition of done:** for 5 of your Phase 0 questions, manually verify the assembled evidence chain actually contains the commit(s) that explain the answer.

---

## Phase 5 — Self-Correction / Agentic Loop

**Objective:** This is the layer that separates the project from plain RAG — the system checks its own retrieval before answering.

**Requirements:** two distinct LLM calls, both through your multi-provider gateway:
- A **judge call**: given the question + assembled evidence, does this evidence actually explain the "why," or is it irrelevant/incomplete?
- A **query-rewrite call**: if the judge says no, rewrite the original question into better search terms (e.g. "the retry logic" → "timeout handling exponential backoff") and re-run Phase 4.

**Tasks:**
1. `agentic/self_correction.py` — the judge call; returns a structured verdict (`sufficient: bool`, `reason: str`).
2. `agentic/query_rewriter.py` — the rewrite call; returns a new query string.
3. `agentic/retry_controller.py` — loop logic: max 2–3 retries, then falls back to an honest "couldn't trace a clear reason" response rather than looping forever or guessing.
4. Both LLM calls should use strict JSON output (you already built retry-on-malformed-JSON logic in your News Sentiment Analyzer — reuse that pattern here).

**Deliverables:** the full retrieve → judge → (retry or proceed) loop, runnable end-to-end and logging each iteration's decision for debugging.

**Definition of done:** deliberately ask a question with no real answer in the history and confirm the system honestly gives up after retries instead of fabricating a plausible-sounding story.

---

## Phase 6 — Answer Synthesis

**Objective:** The final LLM call — turn a confirmed evidence chain into a readable, cited answer.

**Tasks:**
1. `generation/answer_synthesizer.py` — prompts the LLM with the question + evidence chain, instructing it to explain the "why" and cite specific commit hashes/dates.
2. `generation/citation_formatter.py` — post-processes the LLM output to guarantee every claim is tied to a real commit hash from the evidence chain (don't trust the LLM to get formatting right unassisted — validate and reformat).
3. Grounding check: verify every cited commit hash in the output actually exists in the evidence chain that was passed in (reuse the grounding-validation approach from your legal project).

**Deliverables:** given a confirmed evidence chain, this returns a final answer string with inline citations.

**Definition of done:** run all 8–10 Phase 0 questions end-to-end (full pipeline) and manually grade each answer as correct / partially correct / wrong / honest-fallback.

---

## Phase 6.5 — Repo Report Generation

**Objective:** Before a developer asks any specific question, give them a standing, cited narrative report of the repo's evolution — plus a ranked list of "hot" functions/areas that make good starter questions. This turns the tool from "blank box, ask me anything" into "here's the story so far, now dig deeper if you want."

**Why this sits here:** it reuses Phase 6's grounding/citation logic directly (every claim in the report must trace back to a real commit hash, same discipline as the Q&A answers), so it belongs after Answer Synthesis and before the CLI wraps everything together.

**Requirements:**
- The report must be **grounded**, not a free-form AI summary — every themed claim cites the commit hash(es) it's based on, checked against the same evidence-based grounding validator built in Phase 6.
- Structure as **map → reduce**: summarize small groups of related commits first, then stitch those into one cohesive narrative. Don't try to summarize the entire history in a single LLM call — it won't scale past a small repo and tends to produce a shallow, generic result even on a small one.
- Theme grouping starts simple (by file/folder path — deterministic, fast, no LLM needed) rather than by embedding-based clustering. Only upgrade to embedding clustering later if file-path grouping produces a report that feels too fragmented (e.g., one feature that touched multiple unrelated folders).

**Tasks:**
1. `reporting/theme_clusterer.py` — groups commits by the file(s)/module(s) they touched, using Phase 1's `FunctionChange` records. Pure logic, no LLM call.
2. `reporting/theme_summarizer.py` — one LLM call per theme cluster (via the multi-provider gateway): "what changed in this area and why," citing commit hashes. This is the "map" step.
3. `reporting/report_synthesizer.py` — one LLM call that takes all theme summaries and produces a single cohesive narrative report (ordered by theme or by overall chronology — pick one and be consistent). This is the "reduce" step.
4. `reporting/hotspot_finder.py` — pure graph query, no LLM: uses Phase 2's `PRECEDES` chains to find the top N most-revised functions. These become the tool's suggested starter questions (e.g. "this function changed 6 times — ask why").
5. Reuse Phase 6's grounding checker on the final report output: every cited commit hash must exist in the theme cluster it's attached to.
6. Add `ReportGenerationError` to `exceptions.py` for the case where a theme cluster is empty or the reduce step produces ungrounded claims that fail validation.

**Deliverables:** `docs/repo_report.md` (or rendered directly in the CLI) containing a narrative history of the repo plus a "suggested questions" list generated from hotspots.

**Definition of done:** the report reads coherently to someone unfamiliar with the repo, every factual claim in it traces to a real commit, and at least 3 of the auto-suggested questions are ones you'd genuinely want to ask.

---

## Phase 7 — Interface & Demo

**Objective:** Make it demoable — this is what a recruiter or client actually sees.

**Tasks:**
1. `interface/cli.py` — two subcommands: `report` (runs/shows Phase 6.5's repo report and suggested questions — the natural first thing a new user runs) and `ask "<question>"` (the existing retry-loop-then-answer flow, printing each retry iteration live).
2. `interface/graph_visualizer.py` (optional but high-impact) — export the traced path for a given answer as a small graph image (e.g. via `pyvis` or a static `networkx` + `matplotlib` render) showing function → commit → commit → commit, so you can literally show the "detective trail" in a demo video.
3. Write a short `README.md` with a GIF or screenshot of the CLI in action — ideally showing the `report` command first, then a suggested question fed into `ask`, plus the traced-path visualization.

**Deliverables:** a working CLI + at least one visual artifact for your portfolio.

**Definition of done:** you can run a live demo end-to-end for someone who's never seen the project, in under 2 minutes, and it's visually clear what's happening.

---

## Phase 8 — Evaluation

**Objective:** Prove it actually works, with numbers, not vibes.

**Tasks:**
1. `tests/eval/run_eval.py` — runs your Phase 0 question set through the full pipeline automatically, logs each answer.
2. Score each: correct / partially correct / wrong / honest fallback.
3. Track how many questions needed a retry loop (Phase 5) to reach a good answer — this is a genuinely interesting metric to report ("the self-correction loop improved answer quality on X% of questions").
4. Write results into `docs/eval_results.md`.

**Deliverables:** a small, honest report of what works and what doesn't — this is more credible in a portfolio than claiming it's perfect.

**Definition of done:** you have real numbers you can quote (e.g. "7/10 questions answered correctly, 2 correctly flagged as unclear, 1 wrong").

---

## Suggested File Structure

```
project_root/
  ingestion/
    git_extractor.py
    diff_parser.py
    models.py
  graph/
    graph_builder.py
    graph_store.py
    graph_queries.py
  semantic/
    chunker.py
    embedder.py
    vector_store.py
  retrieval/
    entry_point_resolver.py
    hybrid_retriever.py
    evidence_assembler.py
  agentic/
    self_correction.py
    query_rewriter.py
    retry_controller.py
  generation/
    answer_synthesizer.py
    citation_formatter.py
  reporting/
    theme_clusterer.py
    theme_summarizer.py
    report_synthesizer.py
    hotspot_finder.py
  interface/
    cli.py
    graph_visualizer.py
  exceptions.py          # ProviderError, SchemaValidationError, DatabaseError,
                          # IngestionError, GraphError, RetrievalError,
                          # ReportGenerationError
  config.py
  orchestrator.py        # ties all phases together end-to-end
  docs/
    scope.md
    eval_questions.yaml
    eval_results.md
    repo_report.md        # generated output, not hand-written
  tests/
    test_ingestion.py
    test_graph.py
    test_retrieval.py
    test_agentic.py
    eval/
      run_eval.py
```

## Realistic Time Estimate

| Phase | Effort |
|---|---|
| 0 — Scoping | 1–2 hrs |
| 1 — Ingestion | 4–6 hrs (diff parsing is the time sink) |
| 2 — Graph construction | 3–4 hrs |
| 3 — Semantic layer | 2–3 hrs (mostly reused from your legal project) |
| 4 — Hybrid retrieval | 4–5 hrs |
| 5 — Self-correction loop | 4–5 hrs |
| 6 — Answer synthesis | 2–3 hrs |
| 6.5 — Repo report generation | 3–5 hrs |
| 7 — Interface & demo | 3–4 hrs |
| 8 — Evaluation | 2–3 hrs |

**Total: roughly 28–40 hours** — a serious week-plus project, appropriately scoped for "complex but not very large."

---

## Note on Scale: Small Repo vs. Large Repo

This plan is sized for the stated target (tens to low hundreds of commits). At that scale, the full architecture — graph + hybrid retrieval + self-correction — is more machinery than the problem strictly requires; a single well-crafted prompt with the whole history pasted in could answer most "why" questions almost as well. The value of building it this way is in demonstrating the skills (graph modeling, hybrid retrieval, agentic self-correction, grounded citation), which are real and in-demand, even if the small target repo doesn't create genuine pressure for them.

The problem this tool solves — "why was this written this way?" — becomes genuinely acute on **large, old, multi-contributor codebases**, where history can't fit in a single prompt and institutional knowledge is actually lost. If you later point this at a bigger real-world repo, revisit these before running it:

- **Batch ingestion (Phase 1):** process commits in chunks rather than loading full history into memory at once.
- **Parallelize diff parsing (Phase 1):** the AST-mapping step is already the slowest part at small scale; on a large repo it should run across multiple commits concurrently.
- **Cost control on LLM calls (Phases 3, 5, 6, 6.5):** batch/group aggressively before calling the model — the report step in particular must summarize *groups* of commits, never one call per commit, or costs scale linearly with repo size.
- **Smarter theme grouping (Phase 6.5):** file-path grouping is fine for a small repo; a large repo with features spanning many folders may need embedding-based clustering to keep the report coherent.
- **Storage (Phases 2–3):** `networkx` (in-memory graph) and a small Chroma collection are fine here; a genuinely large repo may eventually warrant a persisted graph database or a larger-scale vector store, though this is optional for a portfolio project.
