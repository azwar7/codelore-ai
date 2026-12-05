"""Assembles chronological evidence chains from retrieved commits and graph neighbors."""

from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class EvidenceItem:
    """A single piece of commit evidence with message and diff details."""
    commit_hash: str
    author: str
    date: str
    message: str
    files_changed: list[str] = field(default_factory=list)
    functions_modified: list[str] = field(default_factory=list)
    diff_snippet: str = ""

    def to_markdown(self, index: int, is_primary_match: bool = False) -> str:
        files_str = ", ".join(self.files_changed[:5]) + ("..." if len(self.files_changed) > 5 else "")
        funcs_str = ", ".join(self.functions_modified[:8]) if self.functions_modified else "general"
        diff_block = f"\n```diff\n{self.diff_snippet[:1500]}\n```" if self.diff_snippet else ""

        tag = " [PRIMARY MATCH]" if is_primary_match else ""
        return (
            f"#### Evidence #{index}:{tag} Commit `{self.commit_hash[:10]}`\n"
            f"- **Author**: {self.author}\n"
            f"- **Date**: {self.date}\n"
            f"- **Message**: {self.message.strip()}\n"
            f"- **Files**: {files_str}\n"
            f"- **Functions Touched**: {funcs_str}"
            f"{diff_block}\n"
        )


@dataclass
class EvidenceChain:
    """An ordered, chronological chain of evidence ready for LLM evaluation and synthesis."""
    query: str
    items: list[EvidenceItem] = field(default_factory=list)
    entry_points: list[str] = field(default_factory=list)

    def is_empty(self) -> bool:
        return len(self.items) == 0

    def get_commit_hashes(self) -> set[str]:
        """Returns set of all commit hashes in this chain."""
        return {item.commit_hash for item in self.items}

    def format_for_prompt(self) -> str:
        """Formats the entire evidence chain into markdown for LLM prompt context."""
        if not self.items:
            return "No relevant commit evidence found."

        entry_set = set(self.entry_points)
        header = (
            f"### Assembled Evidence Chain ({len(self.items)} commits in chronological order)\n"
            f"Query: \"{self.query}\"\n\n"
        )
        body = "\n".join(
            item.to_markdown(i + 1, is_primary_match=(item.commit_hash in entry_set))
            for i, item in enumerate(self.items)
        )
        return header + body


class EvidenceAssembler:
    """Sorts, formats, and deduplicates retrieved commit nodes into an EvidenceChain."""

    def assemble(
        self,
        query: str,
        commit_records_by_hash: dict[str, Any],
        entry_points: list[str],
    ) -> EvidenceChain:
        """Constructs a chronological EvidenceChain from gathered commit records."""
        items: list[EvidenceItem] = []

        for chash, rec in commit_records_by_hash.items():
            if isinstance(rec, EvidenceItem):
                items.append(rec)
            elif hasattr(rec, "hash"):  # CommitRecord object
                funcs = [fc.function_name for fc in rec.function_changes if fc.function_name]
                items.append(
                    EvidenceItem(
                        commit_hash=rec.hash,
                        author=rec.author_name,
                        date=rec.date,
                        message=rec.message,
                        files_changed=rec.files_changed,
                        functions_modified=funcs,
                        diff_snippet=rec.raw_diff[:1200] if rec.raw_diff else rec.diff_summary,
                    )
                )
            elif isinstance(rec, dict):
                items.append(
                    EvidenceItem(
                        commit_hash=rec.get("hash", chash),
                        author=rec.get("author", "Unknown"),
                        date=rec.get("date", ""),
                        message=rec.get("message", ""),
                        files_changed=rec.get("files_changed", []),
                        functions_modified=rec.get("functions_modified", []),
                        diff_snippet=rec.get("diff_snippet", ""),
                    )
                )

        # Sort strictly chronologically (earliest to latest)
        items.sort(key=lambda x: x.date)
        # ponytail: keep 8 commits so judge prompts stay small; raise if answers miss older context
        if len(items) > 8:
            entry = set(entry_points)
            primary = [item for item in items if item.commit_hash in entry]
            rest = [item for item in items if item.commit_hash not in entry]
            if len(primary) >= 8:
                chosen = primary[-8:]
            else:
                chosen = primary + rest[-(8 - len(primary)):]
            items = sorted(chosen, key=lambda x: x.date)

        return EvidenceChain(
            query=query,
            items=items,
            entry_points=entry_points,
        )
