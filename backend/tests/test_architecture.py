"""Check dependency boundaries without importing or initializing user services."""

import ast
import unittest
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1] / "src/archive_desk"


class ArchitectureTest(unittest.TestCase):
    def test_transport_boundaries(self):
        """Local business logic must be usable without the HTTP, MCP or CLI servers."""
        transports = {"api", "cli", "mcp"}
        for file in PACKAGE.rglob("*.py"):
            layer = file.relative_to(PACKAGE).parts[0]
            if layer == "cli":
                continue  # The command starts both transports.
            for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
                if isinstance(node, ast.ImportFrom):
                    self.assertEqual(node.level, 0, f"Use absolute imports in {file}")
                    names = [f"{node.module}.{item.name}" for item in node.names]
                elif isinstance(node, ast.Import):
                    names = [item.name for item in node.names]
                else:
                    continue
                for name in names:
                    root, _, module = name.partition(".")
                    if root == "archive_desk":
                        self.assertNotIn(
                            module.split(".")[0],
                            transports - {layer},
                            f"{file.name}:{node.lineno} imports {name}",
                        )
