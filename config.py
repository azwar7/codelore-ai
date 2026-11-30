"""Configuration settings for CodeLore AI."""

import os
from pathlib import Path
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# Base Paths
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DOCS_DIR = BASE_DIR / "docs"

DATA_DIR.mkdir(parents=True, exist_ok=True)
DOCS_DIR.mkdir(parents=True, exist_ok=True)

# Target Repository
TARGET_REPO_PATH = Path(
    os.getenv("CODELORE_TARGET_REPO", r"E:\LeadFlow CRM")
).resolve()

# Artifact & Cache Paths
EXTRACTED_COMMITS_PATH = DATA_DIR / "extracted_commits.json"
GRAPH_PERSIST_PATH = DATA_DIR / "knowledge_graph.json"
CHROMA_PERSIST_DIR = DATA_DIR / "chroma_db"
REPORT_OUTPUT_PATH = DOCS_DIR / "repo_report.md"
EVAL_QUESTIONS_PATH = DOCS_DIR / "eval_questions.yaml"
EVAL_RESULTS_PATH = DOCS_DIR / "eval_results.md"

# LLM & Embedding Settings
DEFAULT_PROVIDER = os.getenv("CODELORE_PROVIDER", "gemini").lower()
GEMINI_MODEL = os.getenv("CODELORE_GEMINI_MODEL", "gemini-2.5-flash")
OPENAI_MODEL = os.getenv("CODELORE_OPENAI_MODEL", "gpt-4o-mini")
EMBEDDING_MODEL = os.getenv("CODELORE_EMBEDDING_MODEL", "gemini-embedding-001")

# Agentic & Retrieval Parameters
MAX_RETRIES = int(os.getenv("CODELORE_MAX_RETRIES", "2"))
MAX_GRAPH_HOPS = int(os.getenv("CODELORE_MAX_GRAPH_HOPS", "3"))
TOP_K_RETRIEVAL = int(os.getenv("CODELORE_TOP_K", "5"))
