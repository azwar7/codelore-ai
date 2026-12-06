"""Map step: Summarizes individual theme clusters with cited commit hashes."""

from dataclasses import dataclass
from typing import Optional

from providers.base import LLMProvider
from providers.factory import get_provider
from .theme_clusterer import ThemeCluster


@dataclass
class ThemeSummary:
    """Summary of changes and architectural rationale for a specific theme."""
    theme_name: str
    summary_markdown: str
    commit_count: int


class ThemeSummarizer:
    """Produces focused architectural evolution summaries for theme clusters."""

    def __init__(self, provider: Optional[LLMProvider] = None):
        self.provider = provider or get_provider()

    def summarize_theme(self, cluster: ThemeCluster) -> ThemeSummary:
        """Summarizes a single theme cluster."""
        commits_text = []
        for i, c in enumerate(cluster.commits[:25]):  # Cap at 25 most informative commits per cluster
            commits_text.append(f"- [{c.hash[:8]}] {c.date[:10]} | {c.author_name}: {c.message}")

        prompt = (
            f"You are writing a section for an architectural evolution report on a software codebase.\n"
            f"Theme: {cluster.theme_name}\n"
            f"Description: {cluster.description}\n\n"
            f"Commits in this theme ({len(cluster.commits)} total):\n"
            + "\n".join(commits_text)
            + "\n\n"
            f"Summarize the technical evolution of this module:\n"
            f"1. What core features or fixes were implemented?\n"
            f"2. What problems, regressions, or architectural decisions drove these changes?\n"
            f"3. CITE the commit hash (e.g. [`abc1234`]) whenever you refer to a specific change.\n"
            f"Keep the summary under 200 words, focused on the 'why'."
        )

        summary_text = self.provider.generate_text(
            prompt=prompt,
            system_instruction="You are a principal engineer documenting codebase architecture history.",
            temperature=0.2,
        )

        return ThemeSummary(
            theme_name=cluster.theme_name,
            summary_markdown=summary_text,
            commit_count=len(cluster.commits),
        )
