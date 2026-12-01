"""Tests for knowledge graph construction, serialization, and queries."""

import pytest
from ingestion.models import ChangeType, CommitRecord, FunctionChange
from graph.graph_builder import GraphBuilder
from graph.graph_queries import GraphQueries
from graph.graph_store import GraphStore


@pytest.fixture
def sample_records():
    c1 = CommitRecord(
        hash="c111",
        author_name="Alice Dev",
        author_email="alice@example.com",
        date="2026-08-01T10:00:00Z",
        message="feat: initial calculate_total",
        files_changed=["src/calc.ts"],
        function_changes=[
            FunctionChange("c111", "src/calc.ts", "calculate_total", ChangeType.ADDED, 1, 10)
        ],
    )
    c2 = CommitRecord(
        hash="c222",
        author_name="Bob Dev",
        author_email="bob@example.com",
        date="2026-08-02T12:00:00Z",
        message="fix: handle discount in calculate_total",
        files_changed=["src/calc.ts"],
        function_changes=[
            FunctionChange("c222", "src/calc.ts", "calculate_total", ChangeType.MODIFIED, 5, 8)
        ],
    )
    c3 = CommitRecord(
        hash="c333",
        author_name="Alice Dev",
        author_email="alice@example.com",
        date="2026-08-03T15:00:00Z",
        message="perf: optimize calculate_total caching",
        files_changed=["src/calc.ts"],
        function_changes=[
            FunctionChange("c333", "src/calc.ts", "calculate_total", ChangeType.MODIFIED, 2, 12)
        ],
    )
    return [c1, c2, c3]


def test_graph_builder_precedes_chain(sample_records):
    builder = GraphBuilder()
    graph = builder.build(sample_records)

    # Check node types
    assert graph.nodes["commit:c111"]["type"] == "commit"
    assert graph.nodes["dev:alice@example.com"]["type"] == "developer"
    assert graph.nodes["file:src/calc.ts"]["type"] == "file"
    func_node = "func:src/calc.ts::calculate_total"
    assert graph.nodes[func_node]["type"] == "function"

    # Check PRECEDES edges: c111 -> c222 -> c333
    assert graph.has_edge("commit:c111", "commit:c222", key=f"PRECEDES:{func_node}")
    assert graph.has_edge("commit:c222", "commit:c333", key=f"PRECEDES:{func_node}")


def test_graph_queries_history_and_hotspots(sample_records, tmp_path):
    builder = GraphBuilder()
    graph = builder.build(sample_records)
    queries = GraphQueries(graph)

    # Test history query
    history = queries.get_function_history("calculate_total")
    assert len(history) == 3
    assert [h["commit_hash"] for h in history] == ["c111", "c222", "c333"]

    # Test hotspots
    hotspots = queries.get_hotspots(top_n=5)
    assert len(hotspots) >= 1
    assert hotspots[0]["name"] == "calculate_total"
    assert hotspots[0]["revision_count"] == 3

    # Test store persistence
    store_file = tmp_path / "test_graph.json"
    GraphStore.save(graph, store_file)
    loaded_graph = GraphStore.load(store_file)
    assert len(loaded_graph.nodes) == len(graph.nodes)
    assert len(loaded_graph.edges) == len(graph.edges)
