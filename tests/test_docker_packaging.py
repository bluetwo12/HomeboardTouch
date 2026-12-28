"""Check the Dockerfile includes every local Python dependency of the server."""
import ast
import shlex
import unittest
from pathlib import Path


class DockerPackaging(unittest.TestCase):
    def test_local_server_modules_are_copied(self):
        root = Path(__file__).resolve().parents[1]
        copied = set()
        for line in (root / 'Dockerfile').read_text().splitlines():
            if line.startswith('COPY '):
                parts = shlex.split(line)
                copied.update(parts[1:-1])
        pending = ['server.py']
        needed = set()
        while pending:
            filename = pending.pop()
            if filename in needed:
                continue
            needed.add(filename)
            tree = ast.parse((root / filename).read_text())
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    modules = [alias.name.split('.')[0] for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    modules = [node.module.split('.')[0]]
                else:
                    continue
                for module in modules:
                    dependency = module + '.py'
                    if (root / dependency).is_file():
                        pending.append(dependency)
        self.assertFalse(needed - copied, f'Missing Docker modules: {sorted(needed - copied)}')
