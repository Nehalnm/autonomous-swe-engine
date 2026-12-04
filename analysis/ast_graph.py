"""Conservative AST-based repository symbol and dependency index."""
from __future__ import annotations
import ast
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Set, Tuple
import networkx as nx

IGNORE_DIRS = {".git", "venv", ".venv", "__pycache__", "node_modules", ".pytest_cache", "dist", "build", ".mypy_cache", ".ruff_cache"}

@dataclass
class SymbolInfo:
    name: str
    kind: str
    file_path: str
    lineno: int
    end_lineno: int
    calls: List[str]
    qualified_name: str = ""
    symbol_id: str = ""
    module: str = ""
    imports: Dict[str, str] = field(default_factory=dict)

class _CallCollector(ast.NodeVisitor):
    def __init__(self):
        self.calls: Set[str] = set()
    def visit_FunctionDef(self, node):
        return
    def visit_AsyncFunctionDef(self, node):
        return
    def visit_ClassDef(self, node):
        return
    def visit_Lambda(self, node):
        return
    def visit_Call(self, node):
        if isinstance(node.func, ast.Name):
            self.calls.add(node.func.id)
        elif isinstance(node.func, ast.Attribute):
            self.calls.add(node.func.attr)
        self.generic_visit(node)

class _DefinitionVisitor(ast.NodeVisitor):
    def __init__(self, index, rel_path, module):
        self.index, self.rel_path, self.module = index, rel_path, module
        self.scope: List[str] = []
    def visit_ClassDef(self, node):
        self.index._add_definition(node, "class", self.rel_path, self.module, self.scope)
        self.scope.append(node.name)
        for child in node.body:
            self.visit(child)
        self.scope.pop()
    def visit_FunctionDef(self, node):
        self._visit_function(node, "function")
    def visit_AsyncFunctionDef(self, node):
        self._visit_function(node, "async_function")
    def _visit_function(self, node, kind):
        self.index._add_definition(node, kind, self.rel_path, self.module, self.scope)
        for decorator in node.decorator_list:
            self.visit(decorator)
        defaults = list(node.args.defaults) + [v for v in node.args.kw_defaults if v is not None]
        for default in defaults:
            self.visit(default)
        self.scope.append(node.name)
        for child in node.body:
            self.visit(child)
        self.scope.pop()

class RepoASTGraph:
    """Build a conservative Python symbol/call index for a repository.

    symbols remains keyed by simple names for compatibility. Use symbols_by_id
    or get_symbol for unique definitions. Only unambiguous static call edges
    are added to graph.
    """
    def __init__(self, repo_dir: Path):
        self.repo_dir = Path(repo_dir).resolve()
        self.graph = nx.DiGraph()
        self.module_graph = nx.DiGraph()
        self.symbols: Dict[str, List[SymbolInfo]] = {}
        self.symbols_by_id: Dict[str, SymbolInfo] = {}
        self.file_modules: Dict[str, str] = {}
        self.module_imports: Dict[str, Dict[str, str]] = {}
        self.test_file_imports: Dict[str, Set[str]] = {}
        self.parse_errors: List[Dict[str, str]] = []
        self.unresolved_calls: List[Dict[str, str]] = []
        self.indexed_files: List[str] = []

    @staticmethod
    def _module_name(rel_path: str) -> str:
        parts = list(Path(rel_path).with_suffix("").parts)
        if parts and parts[-1] == "__init__":
            parts.pop()
        return ".".join(parts)

    @staticmethod
    def _extract_imports(tree: ast.Module, current_module: str, is_package: bool = False) -> Dict[str, str]:
        aliases: Dict[str, str] = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    aliases[alias.asname or alias.name.split(".")[0]] = alias.name
            elif isinstance(node, ast.ImportFrom):
                base = node.module or ""
                if node.level:
                    parts = current_module.split(".") if current_module else []
                    package = parts if is_package else parts[:-1]
                    keep = max(0, len(package) - node.level + 1)
                    base = ".".join(package[:keep] + ([base] if base else []))
                for alias in node.names:
                    if alias.name != "*":
                        aliases[alias.asname or alias.name] = ".".join(p for p in (base, alias.name) if p)
        return aliases

    def build(self) -> None:
        self.graph.clear()
        self.module_graph.clear()
        self.symbols.clear()
        self.symbols_by_id.clear()
        self.file_modules.clear()
        self.module_imports.clear()
        self.test_file_imports.clear()
        self.parse_errors.clear()
        self.unresolved_calls.clear()
        self.indexed_files.clear()

        py_files = sorted(
            p for p in self.repo_dir.rglob("*.py")
            if not any(part in IGNORE_DIRS for part in p.relative_to(self.repo_dir).parts)
        )
        for path in py_files:
            rel = path.relative_to(self.repo_dir).as_posix()
            module = self._module_name(rel)
            self.file_modules[rel] = module
            try:
                tree = ast.parse(path.read_text(encoding="utf-8"), filename=rel)
            except (SyntaxError, UnicodeDecodeError) as exc:
                self.parse_errors.append({"file": rel, "error": str(exc)})
                continue
            self.indexed_files.append(rel)
            imports = self._extract_imports(tree, module, is_package=Path(rel).name == "__init__.py")
            self.module_imports[module] = imports
            self.module_graph.add_node(module, file=rel)
            for imported in imports.values():
                imported_module = imported.rsplit(".", 1)[0] if "." in imported else imported
                if imported_module and imported_module != module:
                    self.module_graph.add_edge(module, imported_module)
            if Path(rel).name.startswith("test_") or Path(rel).name.endswith("_test.py"):
                self.test_file_imports[rel] = set(imports.values())
            _DefinitionVisitor(self, rel, module).visit(tree)
        self._resolve_call_edges()

    def _add_definition(self, node, kind, rel_path, module, parent_scope):
        name = node.name
        qualified = ".".join(parent_scope + [name])
        symbol_id = f"{rel_path}::{qualified}"
        if symbol_id in self.symbols_by_id:
            symbol_id = f"{symbol_id}@L{node.lineno}"
        collector = _CallCollector()
        for child in node.body:
            collector.visit(child)
        info = SymbolInfo(
            name=name, kind=kind, file_path=rel_path,
            lineno=node.lineno, end_lineno=getattr(node, "end_lineno", node.lineno),
            calls=sorted(collector.calls), qualified_name=qualified,
            symbol_id=symbol_id, module=module,
            imports=dict(self.module_imports.get(module, {})),
        )
        self.symbols.setdefault(name, []).append(info)
        self.symbols_by_id[symbol_id] = info
        self.graph.add_node(symbol_id, file=rel_path, symbol=name, qualified_name=qualified,
                            kind=kind, line=info.lineno, module=module)

    def _resolve_call_edges(self):
        by_module_name: Dict[Tuple[str, str], List[SymbolInfo]] = {}
        by_qualified: Dict[str, List[SymbolInfo]] = {}
        for info in self.symbols_by_id.values():
            by_module_name.setdefault((info.module, info.name), []).append(info)
            by_qualified.setdefault(f"{info.module}.{info.qualified_name}", []).append(info)
        for caller in self.symbols_by_id.values():
            imports = self.module_imports.get(caller.module, {})
            for call in caller.calls:
                candidates: List[SymbolInfo] = []
                imported = imports.get(call)
                if imported:
                    candidates.extend(by_qualified.get(imported, []))
                    candidates.extend(
                        item for item in self.symbols_by_id.values()
                        if item.module == imported and item.name == call
                    )
                else:
                    # Prefer the nearest lexical owner (for example, a class)
                    # before module-level names. Otherwise duplicate method
                    # names in different classes make self.helper() ambiguous.
                    scoped_candidates: List[SymbolInfo] = []
                    if "." in caller.qualified_name:
                        owner = caller.qualified_name.rsplit(".", 1)[0]
                        scoped_candidates = by_qualified.get(
                            f"{caller.module}.{owner}.{call}", []
                        )
                    if scoped_candidates:
                        candidates.extend(scoped_candidates)
                    else:
                        candidates.extend(by_module_name.get((caller.module, call), []))

                    # Attribute calls such as alias.function() are collected by
                    # their terminal name. Resolve only against explicitly
                    # imported modules; ambiguity remains unresolved.
                    for imported_target in imports.values():
                        candidates.extend(
                            item for item in self.symbols_by_id.values()
                            if item.module == imported_target and item.name == call
                        )
                unique = {item.symbol_id: item for item in candidates}
                if len(unique) == 1:
                    target = next(iter(unique.values()))
                    if target.symbol_id != caller.symbol_id:
                        self.graph.add_edge(caller.symbol_id, target.symbol_id)
                else:
                    self.unresolved_calls.append({
                        "caller": caller.symbol_id, "call": call,
                        "reason": "unresolved" if not unique else "ambiguous",
                    })

    def get_symbol(self, symbol_id: str) -> Optional[SymbolInfo]:
        return self.symbols_by_id.get(symbol_id)

    def find_symbols(self, symbol_name: str) -> List[SymbolInfo]:
        return list(self.symbols.get(symbol_name, []))

    def get_blast_radius(self, symbol_name: str, transitive: bool = True) -> Dict[str, object]:
        matches = [self.symbols_by_id[symbol_name]] if symbol_name in self.symbols_by_id else self.find_symbols(symbol_name)
        definitions = [f"{s.file_path}:{s.lineno}-{s.end_lineno} ({s.kind})" for s in matches]
        callers: Set[str] = set()
        callees: Set[str] = set()
        impacted: Set[str] = set()
        for info in matches:
            if info.symbol_id not in self.graph:
                continue
            callers.update(self.graph.predecessors(info.symbol_id))
            callees.update(self.graph.successors(info.symbol_id))
            if transitive:
                impacted.update(nx.ancestors(self.graph, info.symbol_id))
        return {
            "symbol": symbol_name, "definitions": definitions,
            "callers": sorted(callers), "callees": sorted(callees),
            "impacted_callers": sorted(impacted), "ambiguous": len(matches) > 1,
            "symbol_ids": sorted(s.symbol_id for s in matches),
        }

    def get_relevant_test_files(self, file_paths: Iterable[str]) -> List[str]:
        targets = {Path(p).as_posix() for p in file_paths}
        stems = {Path(p).stem for p in targets}
        modules = {self.file_modules[p] for p in targets if p in self.file_modules}
        found: Set[str] = set()
        for path in self.indexed_files:
            candidate = Path(path)
            if not (candidate.name.startswith("test_") or candidate.name.endswith("_test.py")):
                continue
            stem = candidate.stem.removeprefix("test_").removesuffix("_test")
            imports = self.test_file_imports.get(path, set())
            related = any(
                imported == target or imported.startswith(target + ".") or target.startswith(imported + ".")
                for imported in imports for target in modules
            )
            if stem in stems or related:
                found.add(path)
        return sorted(found)

    def get_file_dependencies(self, file_path: str, transitive: bool = False) -> Dict[str, List[str]]:
        module = self.file_modules.get(Path(file_path).as_posix())
        if module is None or module not in self.module_graph:
            return {"dependencies": [], "dependents": []}
        if transitive:
            deps, dependents = nx.descendants(self.module_graph, module), nx.ancestors(self.module_graph, module)
        else:
            deps, dependents = set(self.module_graph.successors(module)), set(self.module_graph.predecessors(module))
        return {"dependencies": sorted(deps), "dependents": sorted(dependents)}

    def get_repo_map(self, max_files: int = 40) -> str:
        file_symbols: Dict[str, List[str]] = {}
        for info in self.symbols_by_id.values():
            file_symbols.setdefault(info.file_path, []).append(
                f"{info.qualified_name} [{info.kind}] (L{info.lineno})"
            )
        lines = [
            f"- {path}: {', '.join(sorted(file_symbols[path]))}"
            for path in sorted(file_symbols)[:max_files]
        ]
        return "\n".join(lines) if lines else "No Python symbols indexed."
