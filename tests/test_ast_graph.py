import textwrap
from pathlib import Path

from analysis.ast_graph import RepoASTGraph


def write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(content), encoding="utf-8")


def test_duplicate_names_are_distinguished_and_not_cross_linked(tmp_path):
    write(tmp_path / "alpha.py", """
        def validate(value):
            return value > 0
        def run_alpha(value):
            return validate(value)
    """)
    write(tmp_path / "beta.py", """
        def validate(value):
            return bool(value)
        def run_beta(value):
            return validate(value)
    """)
    index = RepoASTGraph(tmp_path)
    index.build()
    assert len(index.find_symbols("validate")) == 2
    assert index.get_blast_radius("alpha.py::run_alpha")["callees"] == ["alpha.py::validate"]
    assert index.get_blast_radius("beta.py::run_beta")["callees"] == ["beta.py::validate"]
    assert index.get_blast_radius("validate")["ambiguous"] is True


def test_nested_calls_belong_to_nested_function(tmp_path):
    write(tmp_path / "module.py", """
        def inner_helper():
            return 1
        def outer():
            def nested():
                return inner_helper()
            return nested()
    """)
    index = RepoASTGraph(tmp_path)
    index.build()
    assert "module.py::inner_helper" not in index.get_blast_radius("module.py::outer")["callees"]
    assert "module.py::inner_helper" in index.get_blast_radius("module.py::outer.nested")["callees"]


def test_transitive_callers_are_reported(tmp_path):
    write(tmp_path / "module.py", """
        def leaf():
            return 1
        def middle():
            return leaf()
        def top():
            return middle()
    """)
    index = RepoASTGraph(tmp_path)
    index.build()
    result = index.get_blast_radius("module.py::leaf")
    assert result["callers"] == ["module.py::middle"]
    assert result["impacted_callers"] == ["module.py::middle", "module.py::top"]


def test_imported_symbol_resolution_and_test_discovery(tmp_path):
    write(tmp_path / "services" / "inventory.py", """
        def reserve_stock():
            return 1
    """)
    write(tmp_path / "checkout.py", """
        from services.inventory import reserve_stock
        def process_order():
            return reserve_stock()
    """)
    write(tmp_path / "tests" / "test_checkout.py", """
        from checkout import process_order
        def test_order():
            assert process_order() == 1
    """)
    index = RepoASTGraph(tmp_path)
    index.build()
    assert index.get_blast_radius("services/inventory.py::reserve_stock")["callers"] == ["checkout.py::process_order"]
    assert index.get_relevant_test_files(["checkout.py"]) == ["tests/test_checkout.py"]


def test_duplicate_definitions_in_same_file_keep_unique_ids(tmp_path):
    write(tmp_path / "module.py", """
        def calculate(value):
            return value + 1

        def calculate(value):
            return value + 2

        def caller(value):
            return calculate(value)
    """)
    index = RepoASTGraph(tmp_path)
    index.build()
    matches = index.find_symbols("calculate")
    assert len(matches) == 2
    assert len({item.symbol_id for item in matches}) == 2
    assert index.get_blast_radius("module.py::caller")["callees"] == []
    assert any(
        item["caller"] == "module.py::caller" and item["call"] == "calculate"
        and item["reason"] == "ambiguous"
        for item in index.unresolved_calls
    )


def test_aliased_module_import_resolves_attribute_call(tmp_path):
    write(tmp_path / "services" / "inventory.py", """
        def reserve_stock():
            return 1
    """)
    write(tmp_path / "checkout.py", """
        import services.inventory as inv

        def process_order():
            return inv.reserve_stock()
    """)
    index = RepoASTGraph(tmp_path)
    index.build()
    assert index.get_blast_radius("services/inventory.py::reserve_stock")["callers"] == [
        "checkout.py::process_order"
    ]


def test_class_method_calls_resolve_within_their_class(tmp_path):
    write(tmp_path / "module.py", """
        class First:
            def helper(self):
                return 1

            def run(self):
                return self.helper()

        class Second:
            def helper(self):
                return 2

            def run(self):
                return self.helper()
    """)
    index = RepoASTGraph(tmp_path)
    index.build()
    first = index.get_blast_radius("module.py::First.helper")
    second = index.get_blast_radius("module.py::Second.helper")
    assert first["callers"] == ["module.py::First.run"]
    assert second["callers"] == ["module.py::Second.run"]


def test_relative_import_from_package_init_resolves(tmp_path):
    write(tmp_path / "pkg" / "__init__.py", """
        from .helpers import package_helper

        def package_entry():
            return package_helper()
    """)
    write(tmp_path / "pkg" / "helpers.py", """
        def package_helper():
            return 1
    """)
    index = RepoASTGraph(tmp_path)
    index.build()
    assert index.get_blast_radius("pkg/helpers.py::package_helper")["callers"] == [
        "pkg/__init__.py::package_entry"
    ]

