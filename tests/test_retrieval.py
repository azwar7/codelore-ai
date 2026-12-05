"""Tests for BM25, EntryPointResolver, and HybridRetriever."""

import pytest
from ingestion.models import ChangeType, CommitRecord, FunctionChange
from graph.graph_builder import GraphBuilder
from semantic.chunker import CommitChunker
from semantic.vector_store import VectorStore
from retrieval.bm25_indexer import BM25Indexer
from retrieval.entry_point_resolver import EntryPointResolver
from retrieval.evidence_assembler import EvidenceAssembler
from retrieval.hybrid_retriever import HybridRetriever


@pytest.fixture
def mock_commits():
    c1 = CommitRecord(
        hash="87f9cdd9f",
        author_name="Dev Azwar",
        author_email="dev@example.com",
        date="2026-09-06T01:36:02Z",
        message="fix(leads): completely remove company.delete from lead deletion",
        files_changed=["agencyflow/src/app/api/v1/leads/[id]/route.ts"],
        function_changes=[
            FunctionChange("87f9cdd9f", "route.ts", "DELETE", ChangeType.MODIFIED, 119, 175)
        ],
        diff_summary="completely remove company.delete from lead deletion",
        raw_diff="@@ -119,8 +119,6 @@ export async function DELETE\n- prisma.company.delete",
    )
    c2 = CommitRecord(
        hash="f7176b5aa",
        author_name="Dev Azwar",
        author_email="dev@example.com",
        date="2026-08-10T14:20:00Z",
        message="fix(landing): bundle three.min.js locally to comply with CSP and render 3D hero visualization",
        files_changed=["agencyflow/public/three.min.js", "agencyflow/src/components/Hero.tsx"],
        function_changes=[
            FunctionChange("f7176b5aa", "Hero.tsx", "HeroVisualization", ChangeType.MODIFIED, 10, 50)
        ],
        diff_summary="bundle three.min.js locally for CSP",
        raw_diff="bundle three.min.js locally to comply with CSP",
    )
    return [c1, c2]


def test_bm25_exact_symbol_match(mock_commits):
    chunker = CommitChunker()
    chunks = chunker.chunk_all(mock_commits)
    indexer = BM25Indexer(chunks)

    results = indexer.query("company.delete lead deletion")
    assert len(results) > 0
    assert results[0]["commit_hash"] == "87f9cdd9f"

    results_csp = indexer.query("three.min.js CSP hero visualization")
    assert len(results_csp) > 0
    assert results_csp[0]["commit_hash"] == "f7176b5aa"


def test_evidence_assembler_chronological_order(mock_commits):
    assembler = EvidenceAssembler()
    chain = assembler.assemble(
        query="Why was company.delete removed?",
        commit_records_by_hash={c.hash: c for c in mock_commits},
        entry_points=["87f9cdd9f"],
    )

    assert len(chain.items) == 2
    # c2 is Aug 10, c1 is Sep 06 -> c2 should precede c1
    assert chain.items[0].commit_hash == "f7176b5aa"
    assert chain.items[1].commit_hash == "87f9cdd9f"
    prompt_text = chain.format_for_prompt()
    assert "Evidence #1" in prompt_text
    assert "Commit `f7176b5aa`" in prompt_text


def test_hybrid_retriever_pipeline(mock_commits):
    builder = GraphBuilder()
    graph = builder.build(mock_commits)

    chunker = CommitChunker()
    chunks = chunker.chunk_all(mock_commits)
    bm25 = BM25Indexer(chunks)
    vector_store = VectorStore()

    resolver = EntryPointResolver(bm25_indexer=bm25, vector_store=vector_store, embedder=None)
    retriever = HybridRetriever(resolver=resolver, graph=graph, commit_records=mock_commits)

    chain = retriever.retrieve("company.delete from lead deletion")
    assert not chain.is_empty()
    hashes = chain.get_commit_hashes()
    assert "87f9cdd9f" in hashes
