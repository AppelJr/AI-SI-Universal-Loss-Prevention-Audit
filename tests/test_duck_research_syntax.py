from __future__ import annotations

import warnings
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class DuckResearchSyntaxTests(unittest.TestCase):
    def test_duck_research_compiles_without_syntax_warnings(self):
        source = (ROOT / "scripts/reviewers/duck_research.py").read_text(encoding="utf-8")
        with warnings.catch_warnings():
            warnings.simplefilter("error", SyntaxWarning)
            compile(source, "duck_research.py", "exec")


if __name__ == "__main__":
    unittest.main()
