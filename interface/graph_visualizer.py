"""ASCII evidence trails for CLI answers."""

from retrieval.evidence_assembler import EvidenceChain


class GraphVisualizer:
    """Renders the chronological commit trail for a CLI answer."""

    def render_ascii_chain(self, chain: EvidenceChain) -> str:
        if chain.is_empty():
            return "No commit trail to display."

        lines = ["\n[Archaeological Evidence Trail]:"]
        for i, item in enumerate(chain.items):
            funcs = ", ".join(item.functions_modified[:3]) if item.functions_modified else "general"
            prefix = "\\-- " if i == len(chain.items) - 1 else "+-- "
            lines.append(f"  {prefix}[{item.date[:10]}] Commit {item.commit_hash[:8]} ({item.author})")
            lines.append(f"      Modified: {funcs}")
            lines.append(f"      Message: {item.message.splitlines()[0][:75]}")

        return "\n".join(lines)
