"""Theme clusterer grouping commits into logical architectural modules."""

from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from ingestion.models import CommitRecord


@dataclass
class ThemeCluster:
    """A collection of commits belonging to a distinct architectural area or theme."""
    theme_name: str
    description: str
    commits: list[CommitRecord] = field(default_factory=list)

    def get_commit_hashes(self) -> list[str]:
        return [c.hash for c in self.commits]


class ThemeClusterer:
    """Groups commits deterministically by directory path and module domains."""

    DEFAULT_THEME_RULES = [
        ("Leads & CRM Pipeline", ["leads", "lead", "drawer", "activity", "outreach"]),
        ("Authentication & Tenant Isolation", ["auth", "login", "logout", "tenant", "session", "middleware", "password"]),
        ("AI Copilot & Lead Intelligence", ["ai", "copilot", "context", "huggingface", "n8n"]),
        ("PDF & Invoicing Engine", ["pdf", "invoice", "proposal", "print"]),
        ("Landing Page & 3D Visualization", ["landing", "hero", "three", "milestone", "orbit"]),
        ("Database & Infrastructure", ["postgres", "sqlite", "prisma", "migration", "db", "tunnel", "rate-limit"]),
    ]

    def cluster(self, records: list[CommitRecord]) -> list[ThemeCluster]:
        """Classifies commit records into theme clusters."""
        clusters: dict[str, ThemeCluster] = {}

        for theme_name, keywords in self.DEFAULT_THEME_RULES:
            clusters[theme_name] = ThemeCluster(
                theme_name=theme_name,
                description=f"Changes involving {', '.join(keywords)}",
                commits=[],
            )

        general_cluster = ThemeCluster(
            theme_name="General Platform & UI Polish",
            description="General styling, configurations, and miscellaneous enhancements",
            commits=[],
        )

        for rec in records:
            # Check message and changed file paths
            haystack = (
                rec.message.lower() + " " + " ".join(f.lower() for f in rec.files_changed)
            )

            matched_theme = None
            for theme_name, keywords in self.DEFAULT_THEME_RULES:
                if any(kw in haystack for kw in keywords):
                    matched_theme = theme_name
                    break

            if matched_theme:
                clusters[matched_theme].commits.append(rec)
            else:
                general_cluster.commits.append(rec)

        result = [c for c in clusters.values() if len(c.commits) > 0]
        if general_cluster.commits:
            result.append(general_cluster)

        return result
