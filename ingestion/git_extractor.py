"""Git history extractor for repository analysis.

Extracts commits, metadata, changed files, and diffs via git subprocess,
and maps changed hunks to code symbols/functions using DiffParser.
"""

import json
import subprocess
from pathlib import Path
from typing import Optional

from config import EXTRACTED_COMMITS_PATH, TARGET_REPO_PATH
from exceptions import IngestionError
from .diff_parser import DiffParser
from .models import CommitRecord, FunctionChange

COMMIT_DELIMITER = "===CODELORE_COMMIT_DELIMITER==="
FIELD_DELIMITER = "===CODELORE_FIELD_DELIMITER==="


class GitExtractor:
    """Extracts git commit history and diffs from a target repository."""

    def __init__(self, repo_path: Path = TARGET_REPO_PATH):
        self.repo_path = Path(repo_path).resolve()
        if not (self.repo_path / ".git").exists():
            raise IngestionError(
                f"Specified path is not a valid git repository: {self.repo_path}"
            )
        self.diff_parser = DiffParser()

    def _run_git(self, args: list[str]) -> str:
        """Executes a git command in the target repo and returns stdout."""
        cmd = ["git", "-C", str(self.repo_path)] + args
        try:
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                check=True,
                encoding="utf-8",
                errors="replace",
            )
            return result.stdout
        except subprocess.CalledProcessError as err:
            raise IngestionError(
                f"Git command failed: {' '.join(cmd)}",
                details={"exit_code": err.returncode, "stderr": err.stderr},
            )

    def get_commit_count(self) -> int:
        """Returns the total number of commits in HEAD."""
        out = self._run_git(["rev-list", "--count", "HEAD"])
        return int(out.strip())

    def extract_commit_hashes(self, max_commits: Optional[int] = None) -> list[str]:
        """Returns list of commit hashes in reverse chronological order."""
        args = ["log", "--format=%H"]
        if max_commits:
            args.extend(["-n", str(max_commits)])
        out = self._run_git(args)
        return [h.strip() for h in out.splitlines() if h.strip()]

    def extract_single_commit(self, commit_hash: str) -> CommitRecord:
        """Extracts complete metadata, file diffs, and function changes for a single commit."""
        # 1. Extract metadata: %H, %an, %ae, %ad, %B
        format_str = f"%H{FIELD_DELIMITER}%an{FIELD_DELIMITER}%ae{FIELD_DELIMITER}%ad{FIELD_DELIMITER}%B"
        meta_out = self._run_git(["show", "-s", f"--format={format_str}", "--date=iso-strict", commit_hash])
        parts = meta_out.split(FIELD_DELIMITER)
        if len(parts) < 5:
            raise IngestionError(f"Malformed metadata output for commit {commit_hash}")

        chash, author_name, author_email, date_str, message = parts[0], parts[1], parts[2], parts[3], parts[4].strip()

        # 2. Extract changed files list
        stat_out = self._run_git(["show", "--name-only", "--format=", commit_hash])
        changed_files = [f.strip() for f in stat_out.splitlines() if f.strip()]

        # 3. Extract patch/diff with 3 lines of context
        diff_out = self._run_git(["show", "-p", "--format=", commit_hash])

        # 4. Parse diff by file
        function_changes: list[FunctionChange] = []
        file_diff_chunks = re_split_file_diffs(diff_out)

        for file_path, file_diff in file_diff_chunks.items():
            if not file_path:
                continue
            changes = self.diff_parser.parse_file_diff(
                commit_hash=chash,
                file_path=file_path,
                diff_text=file_diff,
            )
            function_changes.extend(changes)

        # 5. Diff summary (short high-level summary of touched areas)
        diff_summary = f"{len(changed_files)} files changed ({', '.join(changed_files[:4])}{'...' if len(changed_files) > 4 else ''})"

        return CommitRecord(
            hash=chash,
            author_name=author_name,
            author_email=author_email,
            date=date_str,
            message=message,
            files_changed=changed_files,
            diff_summary=diff_summary,
            raw_diff=diff_out[:5000],  # Bound raw diff size for memory efficiency
            function_changes=function_changes,
        )

    def extract_all_commits(
        self, max_commits: Optional[int] = None, save_cache: bool = True
    ) -> list[CommitRecord]:
        """Extracts all commits and their function-level changes."""
        hashes = self.extract_commit_hashes(max_commits=max_commits)
        # Reverse so commits are in chronological order (earliest to latest)
        chronological_hashes = list(reversed(hashes))

        records: list[CommitRecord] = []
        for h in chronological_hashes:
            rec = self.extract_single_commit(h)
            records.append(rec)

        if save_cache:
            self.save_to_cache(records)

        return records

    def save_to_cache(self, records: list[CommitRecord], cache_path: Path = EXTRACTED_COMMITS_PATH) -> None:
        """Saves extracted commit records to a JSON file."""
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        data = [r.to_dict() for r in records]
        with open(cache_path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)

    @staticmethod
    def load_from_cache(cache_path: Path = EXTRACTED_COMMITS_PATH) -> list[CommitRecord]:
        """Loads commit records from cached JSON file."""
        if not cache_path.exists():
            raise IngestionError(f"Cached commits file not found at {cache_path}")
        with open(cache_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return [CommitRecord.from_dict(d) for d in data]


def re_split_file_diffs(full_diff: str) -> dict[str, str]:
    """Splits full commit git diff output into per-file diff strings."""
    file_diffs: dict[str, str] = {}
    current_file = ""
    current_lines: list[str] = []

    for line in full_diff.splitlines():
        if line.startswith("diff --git "):
            if current_file and current_lines:
                file_diffs[current_file] = "\n".join(current_lines)
                current_lines = []
            # Extract destination file path: 'diff --git a/foo/bar.ts b/foo/bar.ts' -> 'foo/bar.ts'
            parts = line.split(" ")
            if len(parts) >= 4:
                b_path = parts[3]
                current_file = b_path[2:] if b_path.startswith("b/") else b_path
            current_lines.append(line)
        else:
            current_lines.append(line)

    if current_file and current_lines:
        file_diffs[current_file] = "\n".join(current_lines)

    return file_diffs
