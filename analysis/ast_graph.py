import ast
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Set
import networkx as nx


IGNORE_DIRS = {".git", "venv", ".venv", "__pycache__", "node_modules", ".pytest_cache", "dist", "build"}


@dataclass
class SymbolInfo:
    name: str
    kind: str  # "function", "async_function", or "class"
    file_path: str
    lineno: int
    end_lineno: int
    calls: List[str]


class RepoASTGraph:
    """Parses a Python repository into an AST call-graph to compute symbol blast radius."""

    def __init__(self, repo_dir: Path):
        self.repo_dir = repo_dir
        self.graph = nx.DiGraph()
        self.symbols: Dict[str, List[SymbolInfo]] = {}

    def build(self) -> None:
        """Scans all .py files in the repo and builds a directed call graph."""
        self.graph.clear()
        self.symbols.clear()

        py_files = [
            p for p in self.repo_dir.rglob("*.py")
            if not any(part in IGNORE_DIRS for part in p.parts)
        ]

        # Pass 1: Index all function and class definitions
        for file_path in py_files:
            rel_path = file_path.relative_to(self.repo_dir).as_posix()
            try:
                source = file_path.read_text(encoding="utf-8", errors="ignore")
                tree = ast.parse(source, filename=rel_path)
            except SyntaxError:
                continue

            self._index_tree(tree, rel_path)

        # Pass 2: Connect caller -> callee edges in NetworkX
        for sym_name, infos in self.symbols.items():
            for info in infos:
                caller_node = f"{info.file_path}::{info.name}"
                self.graph.add_node(caller_node, file=info.file_path, symbol=info.name, line=info.lineno)
                for called_name in info.calls:
                    if called_name in self.symbols:
                        for target in self.symbols[called_name]:
                            callee_node = f"{target.file_path}::{target.name}"
                            if caller_node != callee_node:
                                self.graph.add_edge(caller_node, callee_node)

    def _index_tree(self, tree: ast.AST, rel_path: str) -> None:
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                kind = (
                    "class" if isinstance(node, ast.ClassDef)
                    else "async_function" if isinstance(node, ast.AsyncFunctionDef)
                    else "function"
                )
                calls = self._extract_calls(node)
                info = SymbolInfo(
                    name=node.name,
                    kind=kind,
                    file_path=rel_path,
                    lineno=node.lineno,
                    end_lineno=getattr(node, "end_lineno", node.lineno),
                    calls=calls,
                )
                self.symbols.setdefault(node.name, []).append(info)

    @staticmethod
    def _extract_calls(node: ast.AST) -> List[str]:
        called: Set[str] = set()
        for child in ast.walk(node):
            if isinstance(child, ast.Call):
                if isinstance(child.func, ast.Name):
                    called.add(child.func.id)
                elif isinstance(child.func, ast.Attribute):
                    called.add(child.func.attr)
        return list(called)

    def get_blast_radius(self, symbol_name: str) -> Dict[str, List[str]]:
        """Returns definitions, direct callers, and downstream callees for a symbol."""
        definitions = [
            f"{s.file_path}:{s.lineno}-{s.end_lineno} ({s.kind})"
            for s in self.symbols.get(symbol_name, [])
        ]
        callers: Set[str] = set()
        callees: Set[str] = set()

        for s in self.symbols.get(symbol_name, []):
            node_id = f"{s.file_path}::{s.name}"
            if node_id in self.graph:
                callers.update(self.graph.predecessors(node_id))
                callees.update(self.graph.successors(node_id))

        return {
            "symbol": symbol_name,
            "definitions": definitions,
            "callers": sorted(callers),
            "callees": sorted(callees),
        }

    def get_repo_map(self, max_files: int = 40) -> str:
        """Generates a compact structural map of files and symbols for the Explorer Agent."""
        file_to_symbols: Dict[str, List[str]] = {}
        for infos in self.symbols.values():
            for s in infos:
                file_to_symbols.setdefault(s.file_path, []).append(f"{s.name} (L{s.lineno})")

        lines = []
        for fpath in sorted(file_to_symbols.keys())[:max_files]:
            syms = ", ".join(sorted(file_to_symbols[fpath]))
            lines.append(f"- {fpath}: {syms}")
        return "\n".join(lines) if lines else "No Python symbols indexed."
