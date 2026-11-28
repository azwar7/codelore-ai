# Project Scope: CodeLore AI

CodeLore AI is an institutional memory graph and code-archaeology engine built to answer "why was this written this way?" questions about a codebase. The target repository is the local repository located at `E:\LeadFlow CRM` (136 commits, Next.js / React / TypeScript / Prisma architecture). 

The system operates strictly on local git history (commit messages, author metadata, unified diffs, and AST symbol mapping) without external issue tracker dependencies. 

The stack comprises:
- **Core:** Python 3.13 (`.venv`)
- **Ingestion & AST:** Local git extraction, TypeScript/JavaScript regex & AST line-range symbol parser
- **Knowledge Graph:** `networkx.MultiDiGraph` with `Function`, `File`, `Commit`, and `Developer` nodes, linked by `MODIFIED`, `AUTHORED`, `CONTAINS`, and chronological `PRECEDES` edges
- **Semantic & Lexical Search:** ChromaDB vector embeddings + BM25 keyword index
- **Agentic Loop:** LLM Judge and Query Rewriter with a max-3 retry limit
- **Generation & Reporting:** Grounded synthesis with commit hash citation verification, Map-Reduce narrative repo report generation, and hotspot discovery
- **Interface:** Typer / Rich interactive CLI (`ask` and `report` subcommands)
