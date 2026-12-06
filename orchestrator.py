"""Central pipeline orchestrator for CodeLore AI."""

from pathlib import Path
from typing import Optional
import networkx as nx

from agentic.retry_controller import AgenticLoopResult, IterationLog
from config import (
    CHROMA_PERSIST_DIR,
    EXTRACTED_COMMITS_PATH,
    GRAPH_PERSIST_PATH,
    REPORT_OUTPUT_PATH,
    TARGET_REPO_PATH,
)
from exceptions import CodeLoreError
from generation.answer_synthesizer import SynthesizedAnswer
from graph.graph_builder import GraphBuilder
from graph.graph_queries import GraphQueries
from graph.graph_store import GraphStore
from ingestion.git_extractor import GitExtractor
from ingestion.models import CommitRecord
from providers.factory import get_provider
from reporting.hotspot_finder import HotspotFinder
from reporting.report_synthesizer import ReportSynthesizer
from reporting.theme_clusterer import ThemeClusterer
from reporting.theme_summarizer import ThemeSummarizer
from retrieval.bm25_indexer import BM25Indexer
from retrieval.entry_point_resolver import EntryPointResolver
from retrieval.hybrid_retriever import HybridRetriever
from semantic.chunker import CommitChunker
from semantic.embedder import Embedder
from semantic.vector_store import VectorStore


class CodeLoreOrchestrator:
    """Coordinates indexing, hybrid retrieval, self-correction, synthesis, and reporting."""

    def __init__(self, repo_path: Optional[Path] = None):
        self.repo_path = Path(repo_path) if repo_path is not None else TARGET_REPO_PATH
        self.extractor = GitExtractor(self.repo_path)
        self.provider = None
        self.records: list[CommitRecord] = []
        self.graph: Optional[nx.MultiDiGraph] = None
        self.bm25: Optional[BM25Indexer] = None
        self.vector_store: Optional[VectorStore] = None
        self.retriever: Optional[HybridRetriever] = None

    def _ensure_provider(self):
        if self.provider is None:
            self.provider = get_provider()

    def index(self, force_refresh: bool = False) -> dict[str, int]:
        """Indexes repository history: extracts commits, builds knowledge graph, and indexes BM25 & vectors."""
        # 1. Extract Commits
        if not force_refresh and EXTRACTED_COMMITS_PATH.exists():
            self.records = GitExtractor.load_from_cache(EXTRACTED_COMMITS_PATH)
        else:
            self.records = self.extractor.extract_all_commits(save_cache=True)

        # 2. Build Knowledge Graph
        if force_refresh or self.graph is None:
            if not force_refresh and GRAPH_PERSIST_PATH.exists():
                self.graph = GraphStore.load(GRAPH_PERSIST_PATH)
            else:
                builder = GraphBuilder()
                self.graph = builder.build(self.records)
                GraphStore.save(self.graph, GRAPH_PERSIST_PATH)

        # 3. Index Chunks for BM25 and Vector Search
        chunker = CommitChunker()
        chunks = chunker.chunk_all(self.records)
        self.bm25 = BM25Indexer(chunks)
        self.vector_store = VectorStore(persist_dir=CHROMA_PERSIST_DIR)

        # 4. Populate Vector Store Embeddings if needed
        needs_population = force_refresh
        if self.vector_store.use_chroma and self.vector_store._collection is not None:
            if self.vector_store._collection.count() < len(chunks):
                needs_population = True

        if needs_population:
            self._ensure_provider()
            embedder = Embedder(self.provider)
            texts = [c.text for c in chunks]
            all_embeddings = []
            batch_size = 25
            for i in range(0, len(texts), batch_size):
                batch = texts[i : i + batch_size]
                embs = embedder.embed_batch(batch)
                all_embeddings.extend(embs)
            self.vector_store.add_chunks(chunks, all_embeddings)

        vector_count = (
            self.vector_store._collection.count()
            if (self.vector_store.use_chroma and self.vector_store._collection is not None)
            else len(chunks)
        )

        return {
            "commits_count": len(self.records),
            "graph_nodes": len(self.graph.nodes),
            "graph_edges": len(self.graph.edges),
            "indexed_chunks": len(chunks),
            "vector_count": vector_count,
        }

    def _ensure_ready_for_queries(self) -> None:
        """Ensures knowledge graph and indices are loaded into memory."""
        if not self.records or self.graph is None or self.bm25 is None:
            self.index(force_refresh=False)

        if self.retriever is None:
            embedder = None
            try:
                self._ensure_provider()
                embedder = Embedder(self.provider)
            except Exception:
                embedder = None

            resolver = EntryPointResolver(
                bm25_indexer=self.bm25,
                vector_store=self.vector_store,
                embedder=embedder,
            )
            self.retriever = HybridRetriever(
                resolver=resolver,
                graph=self.graph,
                commit_records=self.records,
            )

    def ask(self, question: str) -> tuple[SynthesizedAnswer, AgenticLoopResult]:
        """Executes question answering through the shared RAG service."""
        from retrieval.evidence_assembler import EvidenceAssembler
        from services.rag_service import RAGService

        if getattr(self, "_rag", None) is None:
            self._rag = RAGService(orchestrator=self)
        result = self._rag.answer_question(question)

        chain = EvidenceAssembler().assemble(
            query=question,
            commit_records_by_hash={item["commit_hash"]: item for item in result.evidence_items},
            entry_points=[item["commit_hash"] for item in result.evidence_items],
        )
        logs = [
            IterationLog(
                iteration=log["iteration"],
                query_used=log["query_used"],
                commits_found=log["commits_found"],
                verdict_sufficient=log["verdict_sufficient"],
                judge_reason=log["judge_reason"],
            )
            for log in result.iteration_logs
        ]
        loop_result = AgenticLoopResult(
            query=question,
            final_evidence=chain,
            is_sufficient=not result.is_fallback,
            honest_fallback=result.is_fallback,
            iterations_count=len(logs),
            iteration_logs=logs,
        )
        answer = SynthesizedAnswer(
            query=question,
            answer=result.answer,
            is_grounded=result.is_grounded,
            citations=result.citations,
            is_fallback=result.is_fallback,
        )
        return answer, loop_result

    def generate_report(self) -> str:
        """Generates comprehensive repository evolution narrative report and hotspots."""
        self._ensure_ready_for_queries()
        self._ensure_provider()

        # 1. Cluster commits into themes
        clusterer = ThemeClusterer()
        clusters = clusterer.cluster(self.records)

        # 2. Map step: summarize each theme
        summarizer = ThemeSummarizer(provider=self.provider)
        theme_summaries = [summarizer.summarize_theme(c) for c in clusters]

        # 3. Discover hotspots
        hotspot_finder = HotspotFinder(self.graph)
        hotspots = hotspot_finder.find_hotspots(top_n=8)

        # 4. Reduce step: synthesize report
        synthesizer = ReportSynthesizer(provider=self.provider)
        report_md = synthesizer.synthesize_report(
            theme_summaries=theme_summaries,
            hotspots=hotspots,
            output_path=REPORT_OUTPUT_PATH,
        )

        return report_md

    def get_hotspots(self, top_n: int = 8):
        """Returns top code hotspots and starter questions."""
        self._ensure_ready_for_queries()
        finder = HotspotFinder(self.graph)
        return finder.find_hotspots(top_n=top_n)
