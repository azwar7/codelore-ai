"""AST and unified diff parser for mapping code changes to enclosing functions/symbols.

Supports:
- Python files via `ast` module (mapping line spans to FunctionDef/AsyncFunctionDef/ClassDef)
- TypeScript/TSX/JavaScript files via regex & hunk header analysis (Next.js components, route handlers, hooks)
"""

import ast
import re
from pathlib import Path
from typing import Optional

from exceptions import IngestionError
from .models import ChangeType, DiffHunk, FunctionChange

HUNK_HEADER_REGEX = re.compile(
    r"^@@\s+-(?P<old_start>\d+)(?:,(?P<old_lines>\d+))?\s+\+(?P<new_start>\d+)(?:,(?P<new_lines>\d+))?\s+@@(?:\s+(?P<header_symbol>.*))?$"
)

# Regex patterns for TypeScript / JavaScript functions, classes, and components
TS_FUNCTION_PATTERNS = [
    # export async function DELETE(...) / function handleRequest(...)
    re.compile(r"^(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s+([A-Za-z0-9_$]+)"),
    # export const Component = (...) => / const handler = async (...) =>
    re.compile(r"^(?:export\s+)?(?:const|let|var)\s+([A-Za-z0-9_$]+)\s*=\s*(?:async\s*)?(?:\([^)]*\)|[A-Za-z0-9_$]+)\s*(?::\s*[^=]+)?=>"),
    # class MyClass / export class Service
    re.compile(r"^(?:export\s+)?(?:default\s+)?class\s+([A-Za-z0-9_$]+)"),
    # interface MyInterface / type MyType
    re.compile(r"^(?:export\s+)?(?:interface|type)\s+([A-Za-z0-9_$]+)"),
]


class DiffParser:
    """Parses git diffs and maps changed lines to enclosing functions/symbols."""

    def parse_hunks(self, diff_text: str) -> list[DiffHunk]:
        """Extracts individual DiffHunk objects from a unified diff text."""
        hunks: list[DiffHunk] = []
        lines = diff_text.splitlines()
        current_hunk: Optional[DiffHunk] = None
        current_lines: list[str] = []

        for line in lines:
            match = HUNK_HEADER_REGEX.match(line)
            if match:
                if current_hunk:
                    current_hunk.diff_text = "\n".join(current_lines)
                    hunks.append(current_hunk)
                    current_lines = []

                old_start = int(match.group("old_start"))
                old_lines = int(match.group("old_lines") or 1)
                new_start = int(match.group("new_start"))
                new_lines = int(match.group("new_lines") or 1)
                header = (match.group("header_symbol") or "").strip()

                current_hunk = DiffHunk(
                    old_start=old_start,
                    old_lines=old_lines,
                    new_start=new_start,
                    new_lines=new_lines,
                    header=header,
                )
            elif current_hunk is not None:
                current_lines.append(line)

        if current_hunk:
            current_hunk.diff_text = "\n".join(current_lines)
            hunks.append(current_hunk)

        return hunks

    def extract_symbol_from_hunk_header(self, header: str) -> Optional[str]:
        """Extracts clean function/symbol name from git diff hunk header text."""
        if not header:
            return None

        # Clean git diff context symbol
        # Example: 'export async function DELETE(request: Request, ...' -> 'DELETE'
        for pattern in TS_FUNCTION_PATTERNS:
            match = pattern.search(header)
            if match:
                return match.group(1)

        # Fallback: extract identifier before parentheses: foo(bar) -> foo
        func_match = re.search(r"([A-Za-z0-9_$]+)\s*\(", header)
        if func_match:
            return func_match.group(1)

        # If header contains concise symbol identifier
        words = header.split()
        if words:
            candidate = words[-1].strip("(){}:,;")
            if re.match(r"^[A-Za-z0-9_$]+$", candidate):
                return candidate

        return None

    def map_python_ast(
        self, file_content: str, line_start: int, line_end: int
    ) -> Optional[tuple[str, int, int]]:
        """Uses Python AST to find the enclosing function or class for a line range."""
        try:
            tree = ast.parse(file_content)
        except Exception:
            return None

        enclosing_symbol = None
        min_span = float("inf")
        symbol_start = 0
        symbol_end = 0

        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                if hasattr(node, "lineno") and hasattr(node, "end_lineno"):
                    start = node.lineno
                    end = node.end_lineno or start
                    # Check if line range falls within node span
                    if start <= line_start and end >= line_end:
                        span = end - start
                        if span < min_span:
                            min_span = span
                            enclosing_symbol = node.name
                            symbol_start = start
                            symbol_end = end

        if enclosing_symbol:
            return enclosing_symbol, symbol_start, symbol_end
        return None

    def map_ts_symbols(
        self, file_content: str, line_start: int, line_end: int
    ) -> Optional[tuple[str, int, int]]:
        """Maps TypeScript/JavaScript line ranges to enclosing function/class definitions."""
        lines = file_content.splitlines()
        if not lines:
            return None

        # Scan backwards from line_start to find the defining symbol
        target_idx = min(line_start - 1, len(lines) - 1)
        for i in range(target_idx, -1, -1):
            line_str = lines[i].strip()
            for pattern in TS_FUNCTION_PATTERNS:
                match = pattern.search(line_str)
                if match:
                    symbol_name = match.group(1)
                    return symbol_name, i + 1, max(line_end, i + 1)

        return None

    def determine_change_type(self, hunk: DiffHunk) -> ChangeType:
        """Determines whether a hunk is primarily added, removed, or modified."""
        if hunk.old_lines == 0 and hunk.new_lines > 0:
            return ChangeType.ADDED
        elif hunk.new_lines == 0 and hunk.old_lines > 0:
            return ChangeType.REMOVED
        return ChangeType.MODIFIED

    def parse_file_diff(
        self,
        commit_hash: str,
        file_path: str,
        diff_text: str,
        file_content_at_commit: Optional[str] = None,
    ) -> list[FunctionChange]:
        """Parses a file diff and extracts all FunctionChange instances."""
        changes: list[FunctionChange] = []
        hunks = self.parse_hunks(diff_text)
        ext = Path(file_path).suffix.lower()

        for hunk in hunks:
            change_type = self.determine_change_type(hunk)
            symbol_name: Optional[str] = None
            line_start = hunk.new_start if hunk.new_lines > 0 else hunk.old_start
            line_end = line_start + max(hunk.new_lines, hunk.old_lines) - 1

            # 1. Try file content AST/heuristic mapping if file content provided
            if file_content_at_commit:
                if ext == ".py":
                    res = self.map_python_ast(file_content_at_commit, line_start, line_end)
                    if res:
                        symbol_name, line_start, line_end = res
                elif ext in [".ts", ".tsx", ".js", ".jsx", ".mjs"]:
                    res = self.map_ts_symbols(file_content_at_commit, line_start, line_end)
                    if res:
                        symbol_name, line_start, line_end = res

            # 2. Fall back to hunk header context if not resolved yet
            if not symbol_name and hunk.header:
                symbol_name = self.extract_symbol_from_hunk_header(hunk.header)

            # 3. Fall back to module-level scope based on file name
            if not symbol_name:
                stem = Path(file_path).stem
                symbol_name = f"{stem}:[module]"

            changes.append(
                FunctionChange(
                    commit_hash=commit_hash,
                    file_path=file_path,
                    function_name=symbol_name,
                    change_type=change_type,
                    line_start=line_start,
                    line_end=line_end,
                )
            )

        return changes
