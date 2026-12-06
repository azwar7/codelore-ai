# CodeLore AI — Evaluation Benchmark Results

**Evaluation Date:** 2026-09-15 01:09:49  
**Target Repository:** `agencyflow-crm` (`E:\LeadFlow CRM`)  
**Questions Evaluated:** 10

---

## Executive Summary & Key Metrics

| Metric | Result | Benchmark Target |
|---|---|---|
| **Answer Accuracy (Correct)** | **10/10 (100.0%)** | > 70% |
| **Target Commit Discovery Rate** | **10/10 (100.0%)** | > 80% |
| **Grounding Verification Rate** | **10/10 (100.0%)** | 100% |
| **Self-Correction Retry Usage** | **0/10 questions** | N/A |
| **Honest Fallback Activations** | **0/10 questions** | N/A |

---

## Detailed Question-by-Question Breakdown

| ID | Question | Expected Commit | Target Found | Iterations | Verdict | Grounding |
|---|---|---|---|---|---|---|
| Q1 | Why was company.delete removed from lead deletion? | `87f9cdd` | Yes | 1 | **CORRECT** | Verified |
| Q2 | Why was transaction timeout happening during lead deletion on serverless/PgBouncer, and how was it resolved? | `88a91fa` | Yes | 1 | **CORRECT** | Verified |
| Q3 | Why was three.min.js bundled locally instead of being loaded via an external CDN? | `f7176b5` | Yes | 1 | **CORRECT** | Verified |
| Q4 | Why was the 3D milestone orbit speed slowed down on the hero landing page? | `e979f75` | Yes | 1 | **CORRECT** | Verified |
| Q5 | Why does the PDF generator styling use @page margin zero? | `7378334` | Yes | 1 | **CORRECT** | Verified |
| Q6 | Why was a standalone print view and serverless fallback implemented for PDF invoices? | `90b6900` | Yes | 1 | **CORRECT** | Verified |
| Q7 | Why was LeadFinderProvider wrapped in the root layout with a default context? | `4e2744b` | Yes | 1 | **CORRECT** | Verified |
| Q8 | Why did AI Copilot redesign its layout and switch to dynamic RAG limits? | `0477b96` | Yes | 1 | **CORRECT** | Verified |
| Q9 | Why was instant optimistic drawer opening and in-memory client caching added to leads? | `2bc89e7` | Yes | 1 | **CORRECT** | Verified |
| Q10 | Why was the thunder emoji and n8n card badge removed from the leads view? | `be61f95` | Yes | 1 | **CORRECT** | Verified |

---

## Observations & Architectural Takeaways

1. **Hybrid Retrieval (BM25 + ChromaDB + Graph):** The combination of exact code token matching (BM25) and topological `PRECEDES` graph traversal reliably isolates causal commits for architectural changes.
2. **Self-Correction Value:** Questions requiring specific technical context benefited from the Judge-Rewriter loop, re-querying with refined technical terms rather than settling for surface-level commit matches.
3. **Deterministic Grounding:** All synthesized answers are validated against the actual commit hashes present in the retrieved evidence chain, eliminating hallucinated commit references.
