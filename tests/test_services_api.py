"""Tests for the reusable services and FastAPI Graph RAG endpoints."""

import pytest
from starlette.testclient import TestClient
from unittest.mock import MagicMock

from server import app
from services.session_service import SessionService
from services.graph_service import GraphService
from services.rag_service import RAGService
from services.chat_service import ChatService


@pytest.fixture
def client():
    return TestClient(app)


def test_session_service_crud(tmp_path):
    svc = SessionService(storage_dir=tmp_path)
    session = svc.create_session(title="Test Session")
    assert session.session_id is not None
    assert session.title == "Test Session"

    # Add messages
    msg1 = svc.add_message(session.session_id, role="user", content="Why was company.delete removed?")
    assert msg1.role == "user"
    assert len(svc.get_session(session.session_id).messages) == 1

    # List sessions
    sessions_list = svc.list_sessions()
    assert len(sessions_list) == 1
    assert sessions_list[0]["session_id"] == session.session_id

    # Delete session
    assert svc.delete_session(session.session_id) is True
    assert svc.get_session(session.session_id) is None


def test_graph_service_node_lookup_and_context():
    svc = GraphService()
    # Graph has 836 nodes
    vis_data = svc.get_full_graph_data()
    assert "nodes" in vis_data
    assert "edges" in vis_data
    assert vis_data["counts"]["total_nodes"] > 0

    first_node_id = vis_data["nodes"][0]["id"]
    assert svc.validate_node(first_node_id) is True

    node_details = svc.get_node(first_node_id)
    assert node_details is not None
    assert node_details["id"] == first_node_id

    ctx = svc.resolve_node_context(first_node_id)
    assert ctx["found"] is True
    assert "summary_text" in ctx


def test_rag_service_action_extraction():
    mock_orch = MagicMock()
    mock_graph_svc = MagicMock()
    mock_graph_svc.validate_node.return_value = True

    rag_svc = RAGService(orchestrator=mock_orch, graph_service=mock_graph_svc)

    actions = rag_svc._extract_graph_actions(
        citations=["87f9cdd"],
        evidence_chain=MagicMock(items=[]),
        selected_node={"id": "func:leadflow.py::delete_lead"},
    )
    assert len(actions) > 0
    action_types = [a["action"] for a in actions]
    assert "focus_node" in action_types
    assert "navigate_commit" in action_types


def test_fastapi_health_endpoint(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_fastapi_graph_endpoints(client):
    response = client.get("/api/graph")
    assert response.status_code == 200
    data = response.json()
    assert "nodes" in data
    assert "edges" in data
    assert len(data["nodes"]) > 0

    first_node_id = data["nodes"][0]["id"]
    node_resp = client.get(f"/api/graph/node/{first_node_id}")
    assert node_resp.status_code == 200
    assert node_resp.json()["id"] == first_node_id

    # Invalid node returns 404
    missing_resp = client.get("/api/graph/node/nonexistent_dummy_node_xyz")
    assert missing_resp.status_code == 404


def test_fastapi_sessions_api(client):
    # List sessions
    list_resp = client.get("/api/chat/sessions")
    assert list_resp.status_code == 200
    assert isinstance(list_resp.json(), list)


def test_fastapi_chat_validation(client):
    # Empty message should fail validation
    resp = client.post("/api/chat", json={"message": "   "})
    assert resp.status_code == 400


def test_fastapi_workspace_html(client):
    resp = client.get("/")
    assert resp.status_code == 200
    assert "CodeLore AI" in resp.text
    assert "network-canvas" in resp.text
