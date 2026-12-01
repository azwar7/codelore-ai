"""Tests for GitExtractor and DiffParser."""

import pytest
from ingestion.diff_parser import DiffParser
from ingestion.git_extractor import GitExtractor
from ingestion.models import ChangeType, CommitRecord


def test_diff_parser_ts_hunk():
    parser = DiffParser()
    sample_diff = """@@ -119,8 +119,6 @@ export async function DELETE(request: Request, { params }: { params: Promise<{ i
       return NextResponse.json({ success: false, error: 'Lead not found' }, { status: 404 });
     }
-    const companyName = existingLead.companyName?.trim();
"""
    changes = parser.parse_file_diff(
        commit_hash="87f9cdd",
        file_path="src/app/api/v1/leads/[id]/route.ts",
        diff_text=sample_diff,
    )

    assert len(changes) == 1
    assert changes[0].function_name == "DELETE"
    assert changes[0].commit_hash == "87f9cdd"
    assert changes[0].change_type == ChangeType.MODIFIED


def test_diff_parser_arrow_component():
    parser = DiffParser()
    sample_diff = """@@ -45,12 +45,15 @@ export const LeadCard = ({ lead }: LeadCardProps) => {
   return <div>{lead.name}</div>
 }
"""
    changes = parser.parse_file_diff(
        commit_hash="abc1234",
        file_path="src/components/LeadCard.tsx",
        diff_text=sample_diff,
    )

    assert len(changes) == 1
    assert changes[0].function_name == "LeadCard"


def test_diff_parser_python_ast():
    parser = DiffParser()
    py_code = """
def calculate_score(val):
    base = 10
    return base * val

class ModelWrapper:
    def execute(self):
        return True
"""
    # Line 3 is inside calculate_score
    res = parser.map_python_ast(py_code, 3, 3)
    assert res is not None
    assert res[0] == "calculate_score"

    # Line 7 is inside ModelWrapper
    res2 = parser.map_python_ast(py_code, 7, 7)
    assert res2 is not None
    assert res2[0] == "execute"


def test_git_extractor_instantiation():
    extractor = GitExtractor()
    count = extractor.get_commit_count()
    assert count > 0
    hashes = extractor.extract_commit_hashes(max_commits=5)
    assert len(hashes) == 5
