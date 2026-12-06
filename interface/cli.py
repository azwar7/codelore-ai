"""Interactive Command-Line Interface for CodeLore AI built with Typer and Rich."""

from pathlib import Path
from typing import Optional
import typer
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.table import Table

from orchestrator import CodeLoreOrchestrator
from interface.graph_visualizer import GraphVisualizer

app = typer.Typer(
    help="CodeLore AI — GraphRAG Code Archaeology & Institutional Memory Assistant",
    no_args_is_help=True,
)
console = Console()
visualizer = GraphVisualizer()


@app.command()
def index(
    repo_path: Optional[str] = typer.Option(
        None, "--repo", "-r", help="Path to target git repository"
    ),
    force: bool = typer.Option(
        False, "--force", "-f", help="Force re-extraction and rebuild of all indexes"
    ),
):
    """Indexes the repository: extracts git history, builds knowledge graph, and creates BM25/Vector stores."""
    console.print(Panel.fit("[bold cyan]CodeLore AI — Repository Indexing[/bold cyan]", border_style="cyan"))

    orchestrator = CodeLoreOrchestrator(Path(repo_path) if repo_path else None)

    with console.status("[bold green]Extracting git history & constructing Knowledge Graph...[/bold green]"):
        stats = orchestrator.index(force_refresh=force)

    table = Table(title="Indexing Results", border_style="green")
    table.add_column("Component", style="cyan")
    table.add_column("Count", justify="right", style="bold green")

    table.add_row("Commits Extracted", str(stats["commits_count"]))
    table.add_row("Knowledge Graph Nodes", str(stats["graph_nodes"]))
    table.add_row("Knowledge Graph Edges", str(stats["graph_edges"]))
    table.add_row("Search Chunks Indexed", str(stats["indexed_chunks"]))

    console.print(table)
    console.print("[bold green][OK] Repository indexing complete and persisted.[/bold green]\n")


@app.command()
def ask(
    question: str = typer.Argument(..., help="The 'why' question about the codebase"),
    repo_path: Optional[str] = typer.Option(None, "--repo", "-r", help="Target git repository"),
):
    """Asks a 'why' question using hybrid retrieval and the self-correcting agentic loop."""
    console.print(Panel.fit(f"[bold yellow]Question:[/bold yellow] {question}", border_style="yellow"))

    orchestrator = CodeLoreOrchestrator(Path(repo_path) if repo_path else None)

    with console.status("[bold cyan]Searching knowledge graph & executing self-correction loop...[/bold cyan]"):
        answer, loop_result = orchestrator.ask(question)

    # Display Iteration Details
    iter_table = Table(title="Agentic Self-Correction Trace", border_style="magenta")
    iter_table.add_column("Iter", justify="center", style="bold")
    iter_table.add_column("Query Attempted", style="cyan")
    iter_table.add_column("Commits Found", justify="center")
    iter_table.add_column("Judge Verdict", style="bold")
    iter_table.add_column("Judge Rationale", style="dim")

    for log in loop_result.iteration_logs:
        verdict_str = "[green]Sufficient[/green]" if log.verdict_sufficient else "[red]Insufficient[/red]"
        iter_table.add_row(
            str(log.iteration),
            log.query_used,
            str(len(log.commits_found)),
            verdict_str,
            log.judge_reason[:80] + ("..." if len(log.judge_reason) > 80 else ""),
        )
    console.print(iter_table)

    # Render Evidence Trail
    ascii_trail = visualizer.render_ascii_chain(loop_result.final_evidence)
    console.print(f"[dim]{ascii_trail}[/dim]\n")

    # Display Final Answer
    grounding_badge = (
        "[bold green][Grounded: Verified][/bold green]"
        if answer.is_grounded
        else "[bold red][Grounding Warning][/bold red]"
    )
    fallback_badge = " [bold yellow][Honest Fallback][/bold yellow]" if answer.is_fallback else ""

    panel_title = f"Synthesized Answer {grounding_badge}{fallback_badge}"
    console.print(Panel(Markdown(answer.answer), title=panel_title, border_style="green" if answer.is_grounded else "red"))

    if answer.citations:
        console.print(f"[bold cyan]Verified Commit Citations:[/bold cyan] {', '.join(f'`{c}`' for c in answer.citations)}\n")


@app.command()
def report(
    repo_path: Optional[str] = typer.Option(None, "--repo", "-r", help="Target git repository"),
):
    """Generates a comprehensive narrative report of the repository's evolution and hotspots."""
    console.print(Panel.fit("[bold blue]Generating Codebase Institutional Memory Report (Map-Reduce)[/bold blue]", border_style="blue"))

    orchestrator = CodeLoreOrchestrator(Path(repo_path) if repo_path else None)

    with console.status("[bold green]Clustering modules and synthesizing narrative report...[/bold green]"):
        report_md = orchestrator.generate_report()

    console.print(Markdown(report_md))
    console.print("\n[bold green][OK] Full report saved to docs/repo_report.md[/bold green]\n")


@app.command()
def hotspots(
    top_n: int = typer.Option(8, "--limit", "-n", help="Number of hotspots to display"),
    repo_path: Optional[str] = typer.Option(None, "--repo", "-r", help="Target git repository"),
):
    """Displays the most revised code symbols and suggested starter questions."""
    orchestrator = CodeLoreOrchestrator(Path(repo_path) if repo_path else None)
    items = orchestrator.get_hotspots(top_n=top_n)

    table = Table(title=f"Top {len(items)} Code Hotspots (Most Revised Symbols)", border_style="cyan")
    table.add_column("Symbol Name", style="bold yellow")
    table.add_column("File Path", style="dim")
    table.add_column("Revisions", justify="center", style="bold green")
    table.add_column("Suggested Starter Question", style="cyan")

    for item in items:
        table.add_row(
            item.symbol_name,
            item.file_path,
            str(item.revision_count),
            item.suggested_question,
        )

    console.print(table)


@app.command()
def serve(
    host: str = typer.Option("127.0.0.1", "--host", "-h", help="Host address to bind"),
    port: int = typer.Option(8000, "--port", "-p", help="Port to listen on"),
    open_browser: bool = typer.Option(True, "--open/--no-open", help="Open browser on startup"),
):
    """Launches the unified CodeLore AI Graph RAG browser workspace and FastAPI server."""
    import uvicorn
    import webbrowser
    import threading
    import time

    console.print(Panel.fit(
        f"[bold cyan]CodeLore AI — Unified Graph RAG Workspace[/bold cyan]\n"
        f"[dim]Serving at http://{host}:{port}[/dim]",
        border_style="cyan",
    ))

    url = f"http://{host}:{port}"
    if open_browser:
        def _open():
            time.sleep(1.2)
            webbrowser.open(url)
        threading.Thread(target=_open, daemon=True).start()

    uvicorn.run("server:app", host=host, port=port, reload=False)


if __name__ == "__main__":
    app()


