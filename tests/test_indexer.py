"""Tests for slurp.indexer — static code indexing without graphify."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from click.testing import CliRunner

from slurp.cli import cli
import slurp.indexer as indexer_mod
from slurp.indexer import (
    _CPP_TS_AVAILABLE,
    _CSHARP_TS_AVAILABLE,
    _C_TS_AVAILABLE,
    _KOTLIN_TS_AVAILABLE,
    _PHP_TS_AVAILABLE,
    _JAVA_TS_AVAILABLE,
    _RUBY_TS_AVAILABLE,
    _RUST_TS_AVAILABLE,
    _SCALA_TS_AVAILABLE,
    _SWIFT_TS_AVAILABLE,
    _TREE_SITTER_AVAILABLE,
    _file_id,
    _index_c_regex,
    _index_csharp_regex,
    _index_java_regex,
    _index_ruby_regex,
    _index_kotlin_regex,
    _index_php_regex,
    _index_rust_regex,
    _index_scala_regex,
    _index_swift_regex,
    _tree_is_broken,
    format_parser_summary,
    index_c,
    index_cpp,
    index_csharp,
    index_elixir,
    index_java,
    index_lua,
    index_powershell,
    index_kotlin,
    index_php,
    index_ruby,
    index_rust,
    index_scala,
    index_swift,
    _index_typescript_regex,
    _parse_ts_tree,
    parser_summary,
    _should_skip,
    index_go,
    index_project,
    iter_source_files,
    index_python,
    index_typescript,
)

# The slurp package itself, independent of the working directory.
_SLURP_PACKAGE = Path(__file__).resolve().parent.parent / "slurp"

# ---------------------------------------------------------------------------
# Sample source fixtures
# ---------------------------------------------------------------------------

PYTHON_MODULE = '''\
"""Auth module."""
import os
from pathlib import Path

def authenticate_user(username: str, password: str) -> dict | None:
    """Validate credentials."""
    user = db.find(username)
    return user

class AuthService:
    def __init__(self) -> None:
        self.db = None

    def login(self, username: str, password: str) -> dict:
        return authenticate_user(username, password)

    async def async_login(self, username: str) -> dict:
        return {}

class TokenValidator:
    def validate(self, token: str) -> bool:
        return bool(token)
'''

TS_MODULE = '''\
import { User } from \'./models\';

interface AuthConfig {
    timeout: number;
}

class AuthService {
    authenticate(username: string): Promise<User> {
        return Promise.resolve({} as User);
    }
}

function validateToken(token: string): boolean {
    return token.length > 0;
}

const hashPassword = (password: string) => password;
export const getUser = async (id: number) => ({} as User);
'''

GO_MODULE = '''\
package auth

import (
    "errors"
    "time"
)

type User struct {
    ID       int64
    Username string
}

type Authenticator interface {
    Authenticate(username string) (*User, error)
}

func NewAuthService() *AuthService {
    return &AuthService{}
}

type AuthService struct {
    secret string
}

func (s *AuthService) Authenticate(username string) (*User, error) {
    if username == "" {
        return nil, errors.New("required")
    }
    return &User{}, nil
}

func ValidateToken(token string) bool {
    return len(token) > 0
}
'''


# ===========================================================================
# _file_id helper
# ===========================================================================

class TestFileId:
    def test_single_file(self):
        assert _file_id(Path("auth.py")) == "auth"

    def test_nested_path(self):
        assert _file_id(Path("src/auth/service.py")) == "src.auth.service"

    def test_dash_replaced_with_underscore(self):
        assert _file_id(Path("my-module.py")) == "my_module"

    def test_deep_nesting(self):
        assert _file_id(Path("a/b/c/d.ts")) == "a.b.c.d"

    def test_no_extension(self):
        # Path with no extension — with_suffix("") is a no-op
        assert _file_id(Path("Makefile")) == "Makefile"

    def test_typescript_extension_stripped(self):
        assert _file_id(Path("src/api.ts")) == "src.api"

    def test_go_extension_stripped(self):
        assert _file_id(Path("cmd/main.go")) == "cmd.main"


# ===========================================================================
# _should_skip helper
# ===========================================================================

class TestShouldSkip:
    def test_skips_git(self):
        assert _should_skip(Path("/project/.git/config"))

    def test_skips_pycache(self):
        assert _should_skip(Path("/project/src/__pycache__/auth.pyc"))

    def test_skips_node_modules(self):
        assert _should_skip(Path("/project/node_modules/lodash/index.js"))

    def test_skips_venv(self):
        assert _should_skip(Path("/project/.venv/lib/python3.12/site.py"))

    def test_skips_egg_info(self):
        assert _should_skip(Path("/project/mypackage.egg-info/PKG-INFO"))

    def test_skips_build_dir(self):
        assert _should_skip(Path("/project/build/output.js"))

    def test_does_not_skip_src(self):
        assert not _should_skip(Path("/project/src/auth.py"))

    def test_does_not_skip_tests(self):
        assert not _should_skip(Path("/project/tests/test_auth.py"))

    def test_does_not_skip_root_file(self):
        assert not _should_skip(Path("auth.py"))


# ===========================================================================
# index_python
# ===========================================================================

class TestIndexPython:
    def test_module_node_created(self, tmp_path):
        f = tmp_path / "auth.py"
        f.write_text(PYTHON_MODULE)
        nodes, _ = index_python(f, tmp_path)
        module_nodes = [n for n in nodes if n["type"] == "module"]
        assert len(module_nodes) == 1
        assert module_nodes[0]["label"] == "auth"

    def test_function_extracted(self, tmp_path):
        f = tmp_path / "auth.py"
        f.write_text(PYTHON_MODULE)
        nodes, _ = index_python(f, tmp_path)
        labels = {n["label"] for n in nodes if n["type"] == "function"}
        assert "authenticate_user" in labels

    def test_class_extracted(self, tmp_path):
        f = tmp_path / "auth.py"
        f.write_text(PYTHON_MODULE)
        nodes, _ = index_python(f, tmp_path)
        labels = {n["label"] for n in nodes if n["type"] == "class"}
        assert "AuthService" in labels
        assert "TokenValidator" in labels

    def test_method_inside_class_has_class_in_id(self, tmp_path):
        f = tmp_path / "auth.py"
        f.write_text(PYTHON_MODULE)
        nodes, _ = index_python(f, tmp_path)
        method_ids = {n["id"] for n in nodes if n["label"] == "login"}
        assert any("AuthService" in nid for nid in method_ids)

    def test_async_function_type_is_function(self, tmp_path):
        f = tmp_path / "auth.py"
        f.write_text(PYTHON_MODULE)
        nodes, _ = index_python(f, tmp_path)
        async_nodes = [n for n in nodes if n["label"] == "async_login"]
        assert len(async_nodes) == 1
        assert async_nodes[0]["type"] == "function"

    def test_import_extracted(self, tmp_path):
        f = tmp_path / "auth.py"
        f.write_text(PYTHON_MODULE)
        nodes, _ = index_python(f, tmp_path)
        import_nodes = [n for n in nodes if n["type"] == "import"]
        labels = {n["label"] for n in import_nodes}
        assert "os" in labels

    def test_from_import_extracted(self, tmp_path):
        f = tmp_path / "auth.py"
        f.write_text(PYTHON_MODULE)
        nodes, _ = index_python(f, tmp_path)
        import_labels = {n["label"] for n in nodes if n["type"] == "import"}
        assert "pathlib.Path" in import_labels

    def test_import_star_skipped(self, tmp_path):
        f = tmp_path / "mod.py"
        f.write_text("from os import *\n")
        nodes, _ = index_python(f, tmp_path)
        import_nodes = [n for n in nodes if n["type"] == "import"]
        assert not import_nodes

    def test_contains_edges_created(self, tmp_path):
        f = tmp_path / "auth.py"
        f.write_text(PYTHON_MODULE)
        _, edges = index_python(f, tmp_path)
        relations = {e["relation"] for e in edges}
        assert "contains" in relations

    def test_imports_from_edges_created(self, tmp_path):
        f = tmp_path / "auth.py"
        f.write_text(PYTHON_MODULE)
        _, edges = index_python(f, tmp_path)
        relations = {e["relation"] for e in edges}
        assert "imports_from" in relations

    def test_node_schema(self, tmp_path):
        f = tmp_path / "auth.py"
        f.write_text("def foo(): pass\n")
        nodes, _ = index_python(f, tmp_path)
        for n in nodes:
            assert "id" in n
            assert "label" in n
            assert "type" in n
            assert "source_file" in n
            assert "source_location" in n
            assert "file_type" in n

    def test_edge_schema(self, tmp_path):
        f = tmp_path / "auth.py"
        f.write_text("def foo(): pass\n")
        _, edges = index_python(f, tmp_path)
        for e in edges:
            assert "source" in e
            assert "target" in e
            assert "relation" in e

    def test_file_type_is_code(self, tmp_path):
        f = tmp_path / "auth.py"
        f.write_text("def foo(): pass\n")
        nodes, _ = index_python(f, tmp_path)
        for n in nodes:
            assert n["file_type"] == "code"

    def test_source_location_has_l_prefix(self, tmp_path):
        f = tmp_path / "auth.py"
        f.write_text("def foo(): pass\n")
        nodes, _ = index_python(f, tmp_path)
        func = next(n for n in nodes if n["type"] == "function")
        assert func["source_location"].startswith("L")

    def test_syntax_error_returns_empty(self, tmp_path):
        f = tmp_path / "bad.py"
        f.write_text("def (: broken\n")
        nodes, edges = index_python(f, tmp_path)
        assert nodes == []
        assert edges == []

    def test_empty_file(self, tmp_path):
        f = tmp_path / "empty.py"
        f.write_text("")
        nodes, edges = index_python(f, tmp_path)
        assert len(nodes) == 1  # just the module node
        assert nodes[0]["type"] == "module"
        assert edges == []

    def test_nested_function_has_parent_in_id(self, tmp_path):
        f = tmp_path / "mod.py"
        f.write_text("def outer():\n    def inner():\n        pass\n")
        nodes, _ = index_python(f, tmp_path)
        inner = next(n for n in nodes if n["label"] == "inner")
        assert "outer" in inner["id"]

    def test_multiple_classes_all_extracted(self, tmp_path):
        f = tmp_path / "auth.py"
        f.write_text(PYTHON_MODULE)
        nodes, _ = index_python(f, tmp_path)
        class_labels = {n["label"] for n in nodes if n["type"] == "class"}
        assert "AuthService" in class_labels
        assert "TokenValidator" in class_labels

    def test_relative_source_file(self, tmp_path):
        (tmp_path / "src").mkdir()
        f = tmp_path / "src" / "auth.py"
        f.write_text("def foo(): pass\n")
        nodes, _ = index_python(f, tmp_path)
        for n in nodes:
            assert not Path(n["source_file"]).is_absolute()

    def test_node_ids_are_unique(self, tmp_path):
        f = tmp_path / "auth.py"
        f.write_text(PYTHON_MODULE)
        nodes, _ = index_python(f, tmp_path)
        ids = [n["id"] for n in nodes]
        assert len(ids) == len(set(ids))


# ===========================================================================
# index_typescript (regex fallback — tree-sitter not installed)
# ===========================================================================

class TestIndexTypescript:
    def test_module_node_always_present(self, tmp_path):
        f = tmp_path / "auth.ts"
        f.write_text(TS_MODULE)
        nodes, _ = index_typescript(f, tmp_path)
        module_nodes = [n for n in nodes if n["type"] == "module"]
        assert len(module_nodes) == 1

    def test_function_extracted(self, tmp_path):
        f = tmp_path / "auth.ts"
        f.write_text(TS_MODULE)
        nodes, _ = index_typescript(f, tmp_path)
        labels = {n["label"] for n in nodes if n["type"] == "function"}
        assert "validateToken" in labels

    def test_class_extracted(self, tmp_path):
        f = tmp_path / "auth.ts"
        f.write_text(TS_MODULE)
        nodes, _ = index_typescript(f, tmp_path)
        labels = {n["label"] for n in nodes if n["type"] == "class"}
        assert "AuthService" in labels

    def test_interface_extracted(self, tmp_path):
        f = tmp_path / "auth.ts"
        f.write_text(TS_MODULE)
        nodes, _ = index_typescript(f, tmp_path)
        labels = {n["label"] for n in nodes if n["type"] == "interface"}
        assert "AuthConfig" in labels

    def test_arrow_function_extracted(self, tmp_path):
        f = tmp_path / "auth.ts"
        f.write_text(TS_MODULE)
        nodes, _ = index_typescript(f, tmp_path)
        labels = {n["label"] for n in nodes}
        assert "hashPassword" in labels

    def test_exported_arrow_function_extracted(self, tmp_path):
        f = tmp_path / "auth.ts"
        f.write_text(TS_MODULE)
        nodes, _ = index_typescript(f, tmp_path)
        labels = {n["label"] for n in nodes}
        assert "getUser" in labels

    def test_import_extracted(self, tmp_path):
        f = tmp_path / "auth.ts"
        f.write_text(TS_MODULE)
        nodes, _ = index_typescript(f, tmp_path)
        import_nodes = [n for n in nodes if n["type"] == "import"]
        assert len(import_nodes) >= 1
        assert any("models" in n["label"] for n in import_nodes)

    def test_empty_file_returns_module_node(self, tmp_path):
        f = tmp_path / "empty.ts"
        f.write_text("")
        nodes, edges = index_typescript(f, tmp_path)
        assert len(nodes) == 1
        assert nodes[0]["type"] == "module"
        assert edges == []

    def test_tsx_file_accepted(self, tmp_path):
        f = tmp_path / "Component.tsx"
        f.write_text("export function Button() { return null; }\n")
        nodes, _ = index_typescript(f, tmp_path)
        assert any(n["label"] == "Button" for n in nodes)

    def test_js_file_accepted(self, tmp_path):
        f = tmp_path / "utils.js"
        f.write_text("function greet(name) { return 'Hello ' + name; }\n")
        nodes, _ = index_typescript(f, tmp_path)
        assert any(n["label"] == "greet" for n in nodes)

    def test_node_schema(self, tmp_path):
        f = tmp_path / "auth.ts"
        f.write_text("function foo(): void {}\n")
        nodes, _ = index_typescript(f, tmp_path)
        for n in nodes:
            assert "id" in n
            assert "label" in n
            assert "type" in n
            assert "source_file" in n
            assert "source_location" in n
            assert "file_type" in n

    def test_contains_edges(self, tmp_path):
        f = tmp_path / "auth.ts"
        f.write_text(TS_MODULE)
        _, edges = index_typescript(f, tmp_path)
        assert any(e["relation"] == "contains" for e in edges)

    def test_export_keyword_does_not_duplicate(self, tmp_path):
        f = tmp_path / "auth.ts"
        f.write_text("export function foo() {}\n")
        nodes, _ = index_typescript(f, tmp_path)
        foo_nodes = [n for n in nodes if n["label"] == "foo"]
        assert len(foo_nodes) == 1

    def test_abstract_class(self, tmp_path):
        f = tmp_path / "base.ts"
        f.write_text("abstract class BaseService { abstract init(): void; }\n")
        nodes, _ = index_typescript(f, tmp_path)
        assert any(n["label"] == "BaseService" for n in nodes)

    def test_missing_file_returns_module_only(self, tmp_path):
        f = tmp_path / "nonexistent.ts"
        nodes, edges = index_typescript(f, tmp_path)
        assert len(nodes) == 1
        assert nodes[0]["type"] == "module"
        assert edges == []


# ===========================================================================
# index_go
# ===========================================================================

class TestIndexGo:
    def test_package_node_created(self, tmp_path):
        f = tmp_path / "auth.go"
        f.write_text(GO_MODULE)
        nodes, _ = index_go(f, tmp_path)
        module_nodes = [n for n in nodes if n["type"] == "module"]
        assert len(module_nodes) == 1
        assert module_nodes[0]["label"] == "auth"

    def test_struct_extracted_as_class(self, tmp_path):
        f = tmp_path / "auth.go"
        f.write_text(GO_MODULE)
        nodes, _ = index_go(f, tmp_path)
        class_labels = {n["label"] for n in nodes if n["type"] == "class"}
        assert "User" in class_labels
        assert "AuthService" in class_labels

    def test_interface_extracted(self, tmp_path):
        f = tmp_path / "auth.go"
        f.write_text(GO_MODULE)
        nodes, _ = index_go(f, tmp_path)
        iface_labels = {n["label"] for n in nodes if n["type"] == "interface"}
        assert "Authenticator" in iface_labels

    def test_function_extracted(self, tmp_path):
        f = tmp_path / "auth.go"
        f.write_text(GO_MODULE)
        nodes, _ = index_go(f, tmp_path)
        func_labels = {n["label"] for n in nodes if n["type"] == "function"}
        assert "NewAuthService" in func_labels
        assert "ValidateToken" in func_labels

    def test_method_on_receiver_extracted(self, tmp_path):
        f = tmp_path / "auth.go"
        f.write_text(GO_MODULE)
        nodes, _ = index_go(f, tmp_path)
        func_labels = {n["label"] for n in nodes if n["type"] == "function"}
        assert "Authenticate" in func_labels

    def test_imports_extracted(self, tmp_path):
        f = tmp_path / "auth.go"
        f.write_text(GO_MODULE)
        nodes, _ = index_go(f, tmp_path)
        import_nodes = [n for n in nodes if n["type"] == "import"]
        import_labels = {n["label"] for n in import_nodes}
        assert "errors" in import_labels
        assert "time" in import_labels

    def test_single_import(self, tmp_path):
        f = tmp_path / "main.go"
        f.write_text('package main\nimport "fmt"\nfunc main() {}\n')
        nodes, _ = index_go(f, tmp_path)
        import_nodes = [n for n in nodes if n["type"] == "import"]
        assert any(n["label"] == "fmt" for n in import_nodes)

    def test_empty_file_returns_empty(self, tmp_path):
        f = tmp_path / "empty.go"
        f.write_text("")
        nodes, edges = index_go(f, tmp_path)
        # No package declaration → still returns a module node with stem as name
        assert isinstance(nodes, list)
        assert isinstance(edges, list)

    def test_node_schema(self, tmp_path):
        f = tmp_path / "auth.go"
        f.write_text(GO_MODULE)
        nodes, _ = index_go(f, tmp_path)
        for n in nodes:
            assert "id" in n
            assert "label" in n
            assert "type" in n
            assert "source_file" in n
            assert "source_location" in n
            assert "file_type" in n

    def test_contains_edges(self, tmp_path):
        f = tmp_path / "auth.go"
        f.write_text(GO_MODULE)
        _, edges = index_go(f, tmp_path)
        assert any(e["relation"] == "contains" for e in edges)

    def test_imports_from_edges(self, tmp_path):
        f = tmp_path / "auth.go"
        f.write_text(GO_MODULE)
        _, edges = index_go(f, tmp_path)
        assert any(e["relation"] == "imports_from" for e in edges)


# ===========================================================================
# index_project
# ===========================================================================

def _make_project(tmp_path: Path) -> None:
    """Write a small multi-file project into tmp_path."""
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "auth.py").write_text(PYTHON_MODULE)
    (tmp_path / "src" / "utils.ts").write_text(TS_MODULE)
    (tmp_path / "cmd").mkdir()
    (tmp_path / "cmd" / "main.go").write_text(GO_MODULE)


class TestIndexProject:
    def test_indexes_python_files(self, tmp_path):
        (tmp_path / "auth.py").write_text(PYTHON_MODULE)
        graph = index_project(tmp_path)
        labels = {n["label"] for n in graph["nodes"]}
        assert "authenticate_user" in labels

    def test_indexes_typescript_files(self, tmp_path):
        (tmp_path / "utils.ts").write_text(TS_MODULE)
        graph = index_project(tmp_path)
        labels = {n["label"] for n in graph["nodes"]}
        assert "validateToken" in labels

    def test_indexes_go_files(self, tmp_path):
        (tmp_path / "main.go").write_text(GO_MODULE)
        graph = index_project(tmp_path)
        labels = {n["label"] for n in graph["nodes"]}
        assert "ValidateToken" in labels

    def test_indexes_multiple_languages(self, tmp_path):
        _make_project(tmp_path)
        graph = index_project(tmp_path)
        types_found = {n["type"] for n in graph["nodes"]}
        assert "module" in types_found
        assert "function" in types_found
        assert "class" in types_found

    def test_output_has_required_keys(self, tmp_path):
        graph = index_project(tmp_path)
        assert "nodes" in graph
        assert "links" in graph
        assert "built_at_commit" in graph

    def test_built_at_commit_is_none(self, tmp_path):
        graph = index_project(tmp_path)
        assert graph["built_at_commit"] is None

    def test_skips_pycache(self, tmp_path):
        (tmp_path / "__pycache__").mkdir()
        (tmp_path / "__pycache__" / "auth.cpython-312.pyc").write_text("")
        (tmp_path / "auth.py").write_text("def foo(): pass\n")
        graph = index_project(tmp_path)
        for n in graph["nodes"]:
            assert "__pycache__" not in n.get("source_file", "")

    def test_skips_node_modules(self, tmp_path):
        (tmp_path / "node_modules" / "lodash").mkdir(parents=True)
        (tmp_path / "node_modules" / "lodash" / "index.js").write_text(
            "function identity(x) { return x; }\n"
        )
        (tmp_path / "app.ts").write_text("function main() {}\n")
        graph = index_project(tmp_path)
        for n in graph["nodes"]:
            assert "node_modules" not in n.get("source_file", "")

    def test_node_ids_are_unique(self, tmp_path):
        _make_project(tmp_path)
        graph = index_project(tmp_path)
        ids = [n["id"] for n in graph["nodes"]]
        assert len(ids) == len(set(ids))

    def test_all_edge_endpoints_known(self, tmp_path):
        _make_project(tmp_path)
        graph = index_project(tmp_path)
        node_ids = {n["id"] for n in graph["nodes"]}
        for e in graph["links"]:
            assert e["source"] in node_ids, f"unknown source: {e['source']}"
            assert e["target"] in node_ids, f"unknown target: {e['target']}"

    def test_applies_ignore_type_rule(self, tmp_path):
        (tmp_path / "auth.py").write_text(PYTHON_MODULE)
        from slurp.ignore import SlurpIgnore

        ignore = SlurpIgnore(type_rules=["import"])
        graph = index_project(tmp_path, ignore)
        types = {n["type"] for n in graph["nodes"]}
        assert "import" not in types

    def test_applies_ignore_id_rule(self, tmp_path):
        (tmp_path / "auth.py").write_text("def secret_fn(): pass\n")
        from slurp.ignore import SlurpIgnore

        ignore = SlurpIgnore(id_rules=["*.secret_fn"])
        graph = index_project(tmp_path, ignore)
        labels = {n["label"] for n in graph["nodes"]}
        assert "secret_fn" not in labels

    def test_empty_directory(self, tmp_path):
        graph = index_project(tmp_path)
        assert graph["nodes"] == []
        assert graph["links"] == []

    def test_graphify_format_compatible(self, tmp_path):
        (tmp_path / "auth.py").write_text("def foo(): pass\n")
        graph = index_project(tmp_path)
        # The loader.py accepts this format — verify the keys are correct
        assert isinstance(graph["nodes"], list)
        assert isinstance(graph["links"], list)
        for n in graph["nodes"]:
            assert isinstance(n["id"], str)
            assert isinstance(n["label"], str)


# ===========================================================================
# slurp index CLI command
# ===========================================================================

class TestIndexCLI:
    def test_basic_invocation(self, tmp_path):
        (tmp_path / "app.py").write_text("def main(): pass\n")
        runner = CliRunner()
        result = runner.invoke(
            cli,
            ["index", str(tmp_path), "--output", str(tmp_path / "graph.json")],
        )
        assert result.exit_code == 0, result.output

    def test_creates_output_file(self, tmp_path):
        (tmp_path / "app.py").write_text("def main(): pass\n")
        out = tmp_path / "out" / "graph.json"
        runner = CliRunner()
        runner.invoke(cli, ["index", str(tmp_path), "--output", str(out)])
        assert out.exists()

    def test_output_is_valid_json(self, tmp_path):
        (tmp_path / "app.py").write_text("def hello(): pass\n")
        out = tmp_path / "graph.json"
        runner = CliRunner()
        runner.invoke(cli, ["index", str(tmp_path), "--output", str(out)])
        data = json.loads(out.read_text())
        assert "nodes" in data
        assert "links" in data

    def test_output_contains_nodes(self, tmp_path):
        (tmp_path / "app.py").write_text("def hello(): pass\n")
        out = tmp_path / "graph.json"
        runner = CliRunner()
        runner.invoke(cli, ["index", str(tmp_path), "--output", str(out)])
        data = json.loads(out.read_text())
        assert len(data["nodes"]) > 0

    def test_next_command_shown(self, tmp_path):
        (tmp_path / "app.py").write_text("def main(): pass\n")
        out = tmp_path / "graph.json"
        runner = CliRunner()
        result = runner.invoke(cli, ["index", str(tmp_path), "--output", str(out)])
        assert "Next:" in result.output

    def test_node_count_shown(self, tmp_path):
        (tmp_path / "app.py").write_text("def main(): pass\n")
        out = tmp_path / "graph.json"
        runner = CliRunner()
        result = runner.invoke(cli, ["index", str(tmp_path), "--output", str(out)])
        assert "nodes" in result.output

    def test_default_output_path(self, tmp_path):
        (tmp_path / "app.py").write_text("def main(): pass\n")
        runner = CliRunner()
        result = runner.invoke(cli, ["index", str(tmp_path)])
        assert result.exit_code == 0, result.output
        assert (tmp_path / "graphify-out" / "graph.json").exists()

    def test_empty_project_exits_successfully(self, tmp_path):
        runner = CliRunner()
        result = runner.invoke(
            cli,
            ["index", str(tmp_path), "--output", str(tmp_path / "graph.json")],
        )
        assert result.exit_code == 0

    def test_output_graphify_format(self, tmp_path):
        (tmp_path / "app.py").write_text("def main(): pass\n")
        out = tmp_path / "graph.json"
        runner = CliRunner()
        runner.invoke(cli, ["index", str(tmp_path), "--output", str(out)])
        data = json.loads(out.read_text())
        assert "built_at_commit" in data
        assert data["built_at_commit"] is None


# ---------------------------------------------------------------------------
# Fixtures for parser tests
# ---------------------------------------------------------------------------

TS_RICH_CLASS = '''\
export class UserService {
  private cache = new Map<string, User>();
  constructor(private db: Database) {}
  async findUser(id: string): Promise<User | null> {
    const localHelper = () => { return null; };
    return this.db.get(id);
  }
  static create(): UserService { return new UserService(null); }
  get size(): number { return this.cache.size; }
  set limit(v: number) { this._limit = v; }
  private handle = (e: Event) => { console.log(e); };
}
export function formatName(u: User): string { return u.first; }
'''


def _regex_nodes(source: str, name: str = "svc.ts"):
    """Run the regex fallback directly and return (nodes, edges)."""
    rel = Path(name)
    return _index_typescript_regex(source, rel, _file_id(rel))


def _ids(nodes) -> set[str]:
    return {n["id"] for n in nodes}


# ---------------------------------------------------------------------------
# Fix 1 + 2 — tree-sitter availability
# ---------------------------------------------------------------------------


class TestTreeSitterAvailable:
    def test_flag_is_a_bool(self):
        assert isinstance(_TREE_SITTER_AVAILABLE, bool)

    def test_flag_true_when_package_importable(self):
        try:
            import tree_sitter  # noqa: F401
            import tree_sitter_typescript  # noqa: F401
        except ImportError:
            pytest.skip("tree-sitter not installed in this environment")
        assert _TREE_SITTER_AVAILABLE is True

    @pytest.mark.skipif(not _TREE_SITTER_AVAILABLE, reason="requires the 'ts' extra")
    def test_tree_sitter_path_extracts_constructor(self, tmp_path):
        path = tmp_path / "svc.ts"
        path.write_text(TS_RICH_CLASS, encoding="utf-8")
        nodes, _ = index_typescript(path, tmp_path)
        assert "svc.UserService.constructor" in _ids(nodes)

    @pytest.mark.skipif(not _TREE_SITTER_AVAILABLE, reason="requires the 'ts' extra")
    def test_tree_sitter_nests_local_function_under_method(self, tmp_path):
        """The distinguishing capability: regex cannot reach this depth."""
        path = tmp_path / "svc.ts"
        path.write_text(TS_RICH_CLASS, encoding="utf-8")
        nodes, _ = index_typescript(path, tmp_path)
        assert "svc.UserService.findUser.localHelper" in _ids(nodes)

    @pytest.mark.skipif(not _TREE_SITTER_AVAILABLE, reason="requires the 'ts' extra")
    def test_parse_ts_tree_returns_a_tree(self):
        tree = _parse_ts_tree(b"class A { foo() {} }")
        assert tree.root_node.type == "program"

    def test_parse_ts_tree_raises_when_unavailable(self, monkeypatch):
        monkeypatch.setattr(indexer_mod, "_TREE_SITTER_AVAILABLE", False)
        with pytest.raises(RuntimeError, match="not installed"):
            _parse_ts_tree(b"class A {}")


# ---------------------------------------------------------------------------
# Fix 3 — regex fallback captures class members
# ---------------------------------------------------------------------------


class TestTSRegexFallback:
    def test_constructor_extracted(self):
        nodes, _ = _regex_nodes(TS_RICH_CLASS)
        assert "svc.UserService.constructor" in _ids(nodes)

    def test_async_method_extracted(self):
        nodes, _ = _regex_nodes(TS_RICH_CLASS)
        assert "svc.UserService.findUser" in _ids(nodes)

    def test_static_method_extracted(self):
        nodes, _ = _regex_nodes(TS_RICH_CLASS)
        assert "svc.UserService.create" in _ids(nodes)

    def test_getter_extracted(self):
        nodes, _ = _regex_nodes(TS_RICH_CLASS)
        assert "svc.UserService.size" in _ids(nodes)

    def test_setter_extracted(self):
        nodes, _ = _regex_nodes(TS_RICH_CLASS)
        assert "svc.UserService.limit" in _ids(nodes)

    def test_arrow_property_extracted(self):
        nodes, _ = _regex_nodes(TS_RICH_CLASS)
        assert "svc.UserService.handle" in _ids(nodes)

    def test_generator_method_extracted(self):
        nodes, _ = _regex_nodes(
            "class S {\n  protected async *stream() { yield 1; }\n}\n"
        )
        assert "svc.S.stream" in _ids(nodes)

    def test_members_are_functions(self):
        nodes, _ = _regex_nodes(TS_RICH_CLASS)
        member = next(n for n in nodes if n["id"] == "svc.UserService.findUser")
        assert member["type"] == "function"

    def test_contains_edge_links_class_to_method(self):
        _, edges = _regex_nodes(TS_RICH_CLASS)
        assert {"source": "svc.UserService", "target": "svc.UserService.findUser",
                "relation": "contains"} in edges

    def test_no_file_to_method_edge(self):
        """The method must hang off the class, never off the module."""
        _, edges = _regex_nodes(TS_RICH_CLASS)
        assert not any(
            e["source"] == "svc" and e["target"] == "svc.UserService.findUser"
            for e in edges
        )

    def test_local_function_not_a_top_level_symbol(self):
        nodes, _ = _regex_nodes(TS_RICH_CLASS)
        assert "svc.localHelper" not in _ids(nodes)

    def test_nested_ids_use_module_class_method(self):
        nodes, _ = _regex_nodes(TS_RICH_CLASS)
        for nid in ("svc.UserService.constructor", "svc.UserService.create"):
            assert nid.count(".") == 2
            assert nid.startswith("svc.UserService.")

    def test_top_level_function_still_extracted(self):
        nodes, _ = _regex_nodes(TS_RICH_CLASS)
        assert "svc.formatName" in _ids(nodes)

    def test_top_level_arrow_const_still_extracted(self):
        nodes, _ = _regex_nodes("export const run = () => 1;\n")
        assert "svc.run" in _ids(nodes)

    def test_control_flow_is_not_a_member(self):
        source = (
            "class S {\n"
            "  go() {\n"
            "    if (x) { return 1; }\n"
            "    for (const a of b) { while (c) {} }\n"
            "  }\n"
            "}\n"
        )
        ids = _ids(_regex_nodes(source)[0])
        for keyword in ("if", "for", "while", "return"):
            assert f"svc.S.{keyword}" not in ids

    def test_nested_callback_is_not_a_member(self):
        source = (
            "class S {\n"
            "  run() {\n"
            "    items.forEach(function inner() { return 1; });\n"
            "  }\n"
            "}\n"
        )
        assert "svc.S.inner" not in _ids(_regex_nodes(source)[0])

    def test_comment_lines_are_ignored(self):
        source = (
            "class S {\n"
            "  // fake() is only mentioned in a comment\n"
            "  /* other() too */\n"
            "  real() {}\n"
            "}\n"
        )
        ids = _ids(_regex_nodes(source)[0])
        assert "svc.S.real" in ids
        assert "svc.S.fake" not in ids

    def test_two_classes_keep_their_own_members(self):
        source = (
            "class A {\n  alpha() {}\n}\n"
            "class B {\n  beta() {}\n}\n"
        )
        ids = _ids(_regex_nodes(source)[0])
        assert "svc.A.alpha" in ids
        assert "svc.B.beta" in ids
        assert "svc.A.beta" not in ids

    def test_empty_class_yields_only_the_class(self):
        ids = _ids(_regex_nodes("class Empty {}\n")[0])
        assert ids == {"svc.Empty"}

    def test_unterminated_class_does_not_raise(self):
        nodes, _ = _regex_nodes("class Broken {\n  method() {\n")
        assert "svc.Broken" in _ids(nodes)


# ---------------------------------------------------------------------------
# Fix 4 — parser summary
# ---------------------------------------------------------------------------


class TestParserSummary:
    def test_python_only(self):
        assert parser_summary({".py"}) == [("Python", "ast", False)]

    def test_empty_set_yields_nothing(self):
        assert parser_summary(set()) == []

    def test_unknown_extension_ignored(self):
        assert parser_summary({".md", ".txt"}) == []

    @pytest.mark.skipif(not _TREE_SITTER_AVAILABLE, reason="requires the 'ts' extra")
    def test_python_and_ts_with_tree_sitter(self):
        assert parser_summary({".py", ".ts"}) == [
            ("Python", "ast", False),
            ("TypeScript", "tree-sitter", False),
        ]

    def test_python_and_ts_without_tree_sitter(self, monkeypatch):
        monkeypatch.setattr(indexer_mod, "_TREE_SITTER_AVAILABLE", False)
        assert parser_summary({".py", ".ts"}) == [
            ("Python", "ast", False),
            ("TypeScript", "regex fallback", True),
        ]

    def test_python_and_go(self):
        assert parser_summary({".py", ".go"}) == [
            ("Python", "ast", False),
            ("Go", "regex", False),
        ]

    def test_jsx_counts_as_typescript(self, monkeypatch):
        monkeypatch.setattr(indexer_mod, "_TREE_SITTER_AVAILABLE", True)
        assert parser_summary({".jsx"}) == [("TypeScript", "tree-sitter", False)]

    def test_order_is_python_typescript_go(self, monkeypatch):
        monkeypatch.setattr(indexer_mod, "_TREE_SITTER_AVAILABLE", True)
        langs = [lang for lang, _, _ in parser_summary({".go", ".ts", ".py"})]
        assert langs == ["Python", "TypeScript", "Go"]


class TestParserSummaryCLI:
    @staticmethod
    def _project(tmp_path, python=True, ts=False, go=False, java=False):
        if python:
            (tmp_path / "a.py").write_text("def hello():\n    pass\n", encoding="utf-8")
        if ts:
            (tmp_path / "b.ts").write_text(TS_RICH_CLASS, encoding="utf-8")
        if java:
            (tmp_path / "D.java").write_text(
                "class D {\n  void run() { helper(); }\n  void helper() {}\n}\n", encoding="utf-8")
        if go:
            (tmp_path / "c.go").write_text(
                "package main\n\nfunc Handle() error { return nil }\n", encoding="utf-8")
        return tmp_path

    def _run(self, tmp_path, **kw):
        root = self._project(tmp_path, **kw)
        return CliRunner().invoke(
            cli, ["index", str(root), "--output", str(tmp_path / "g.json")]
        )

    def test_python_only_output(self, tmp_path):
        result = self._run(tmp_path)
        assert result.exit_code == 0, result.output
        assert "Parsers: Python (ast)" in result.output

    @pytest.mark.skipif(not _TREE_SITTER_AVAILABLE, reason="requires the 'ts' extra")
    def test_python_and_ts_output(self, tmp_path):
        result = self._run(tmp_path, ts=True)
        assert "Python (ast)" in result.output
        assert "TypeScript (tree-sitter)" in result.output

    def test_python_and_go_output(self, tmp_path):
        result = self._run(tmp_path, go=True)
        assert "Python (ast)" in result.output
        assert "Go (regex)" in result.output

    def test_fallback_shown_without_tree_sitter(self, tmp_path, monkeypatch):
        monkeypatch.setattr(indexer_mod, "_TREE_SITTER_AVAILABLE", False)
        result = self._run(tmp_path, ts=True)
        assert "TypeScript (regex fallback)" in result.output

    # v1.5.1: the hint gave `uv sync --extra ts`, which only works in a clone of the
    # repository, and named the ts extra whatever language had fallen back.
    _UV_TOOL_NOTE = ("uv tool install replaces the extras installed before: "
                     "name every extra you use in one command")

    def test_install_hint_shown_on_fallback(self, tmp_path, monkeypatch):
        monkeypatch.setattr(indexer_mod, "_TREE_SITTER_AVAILABLE", False)
        result = self._run(tmp_path, ts=True)
        assert result.exit_code == 0, result.output
        assert "Install the 'ts' extra for full TypeScript support:" in result.output
        assert 'pip install "slurp-graph[ts]"' in result.output
        assert 'uv tool install "slurp-graph[ts]"' in result.output
        assert self._UV_TOOL_NOTE in result.output
        assert "uv sync" not in result.output

    def test_install_hint_names_the_extra_of_the_language_that_fell_back(
            self, tmp_path, monkeypatch):
        monkeypatch.setattr(indexer_mod, "_JAVA_TS_AVAILABLE", False)
        result = self._run(tmp_path, python=False, java=True)
        assert "Java (regex fallback)" in result.output
        assert "Install the 'java' extra for full Java support:" in result.output
        assert 'pip install "slurp-graph[java]"' in result.output
        assert 'uv tool install "slurp-graph[java]"' in result.output
        assert "[ts]" not in result.output and "'ts'" not in result.output

    def test_install_hint_asks_for_every_missing_extra_together(self, tmp_path, monkeypatch):
        monkeypatch.setattr(indexer_mod, "_TREE_SITTER_AVAILABLE", False)
        monkeypatch.setattr(indexer_mod, "_JAVA_TS_AVAILABLE", False)
        result = self._run(tmp_path, ts=True, java=True)
        assert ("Install the 'ts' and 'java' extras for full TypeScript and Java support:"
                in result.output)
        assert 'pip install "slurp-graph[ts,java]"' in result.output
        assert 'uv tool install "slurp-graph[ts,java]"' in result.output

    @pytest.mark.skipif(not _TREE_SITTER_AVAILABLE, reason="requires the 'ts' extra")
    def test_no_install_hint_when_tree_sitter_present(self, tmp_path):
        result = self._run(tmp_path, ts=True)
        assert "Install the" not in result.output
        assert "slurp-graph[" not in result.output

    def test_no_hint_for_a_python_only_project(self, tmp_path):
        result = self._run(tmp_path)
        assert "Install the" not in result.output
        assert "slurp-graph[" not in result.output

    def test_the_hint_takes_its_commands_from_the_shared_helper(self, tmp_path, monkeypatch):
        from slurp import _extras
        monkeypatch.setattr(indexer_mod, "_TREE_SITTER_AVAILABLE", False)
        lines = self._run(tmp_path, ts=True).output.splitlines()
        pip, uv_tool, note = _extras.install_lines(["ts"])
        start = lines.index("  Install the 'ts' extra for full TypeScript support:")
        assert lines[start + 1:start + 4] == [f"    {pip}", f"    {uv_tool}", f"  {note}"]

    def test_no_install_hint_suggests_uv_sync_or_pip_without_uv_tool(self):
        # `uv sync --extra X` only works in a clone of the repository (and drops the
        # extras it is not given); an installed slurp takes extras with pip or uv tool.
        # v1.5.1: and a hint that gives `pip install` gives `uv tool install` too — every
        # function of the package with a string saying `pip install` has one saying
        # `uv tool install` (in practice, only slurp._extras writes the commands).
        import ast
        package = Path(indexer_mod.__file__).parent
        uv_sync, pip_alone = [], []
        for path in sorted(package.rglob("*.py")):
            text = path.read_text(encoding="utf-8")
            rel = str(path.relative_to(package))
            if "uv sync" in text:
                uv_sync.append(rel)
            for fn in ast.walk(ast.parse(text)):
                if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                strings = [n.value for n in ast.walk(fn)
                           if isinstance(n, ast.Constant) and isinstance(n.value, str)]
                if (any("pip install" in s for s in strings)
                        and not any("uv tool install" in s for s in strings)):
                    pip_alone.append(f"{rel}:{fn.lineno} {fn.name}")
        assert uv_sync == []
        assert pip_alone == []

    def test_parsers_line_precedes_saved_line(self, tmp_path):
        result = self._run(tmp_path)
        assert result.output.index("Parsers:") < result.output.index("Saved:")


# ---------------------------------------------------------------------------
# Fix 2 — warning only when tree-sitter is installed but fails
# ---------------------------------------------------------------------------


class TestStaleWarning:
    @pytest.mark.skipif(not _TREE_SITTER_AVAILABLE, reason="requires the 'ts' extra")
    def test_parse_failure_warns_on_stderr(self, tmp_path, capsys):
        path = tmp_path / "svc.ts"
        path.write_text(TS_RICH_CLASS, encoding="utf-8")

        def boom(*_a, **_kw):
            raise ValueError("simulated parser explosion")

        original = indexer_mod._parse_ts_tree
        indexer_mod._parse_ts_tree = boom
        try:
            index_typescript(path, tmp_path)
        finally:
            indexer_mod._parse_ts_tree = original

        assert "tree-sitter failed" in capsys.readouterr().err

    @pytest.mark.skipif(not _TREE_SITTER_AVAILABLE, reason="requires the 'ts' extra")
    def test_warning_names_the_file_and_the_error(self, tmp_path, capsys):
        path = tmp_path / "svc.ts"
        path.write_text(TS_RICH_CLASS, encoding="utf-8")

        def boom(*_a, **_kw):
            raise ValueError("simulated parser explosion")

        original = indexer_mod._parse_ts_tree
        indexer_mod._parse_ts_tree = boom
        try:
            index_typescript(path, tmp_path)
        finally:
            indexer_mod._parse_ts_tree = original

        err = capsys.readouterr().err
        assert "svc.ts" in err
        assert "simulated parser explosion" in err
        assert "falling back to regex" in err

    @pytest.mark.skipif(not _TREE_SITTER_AVAILABLE, reason="requires the 'ts' extra")
    def test_parse_failure_still_returns_regex_nodes(self, tmp_path):
        path = tmp_path / "svc.ts"
        path.write_text(TS_RICH_CLASS, encoding="utf-8")

        def boom(*_a, **_kw):
            raise ValueError("simulated parser explosion")

        original = indexer_mod._parse_ts_tree
        indexer_mod._parse_ts_tree = boom
        try:
            nodes, _ = index_typescript(path, tmp_path)
        finally:
            indexer_mod._parse_ts_tree = original

        assert "svc.UserService.findUser" in _ids(nodes)

    def test_missing_tree_sitter_is_silent(self, tmp_path, monkeypatch, capsys):
        """An absent optional extra must never print anything."""
        monkeypatch.setattr(indexer_mod, "_TREE_SITTER_AVAILABLE", False)
        path = tmp_path / "svc.ts"
        path.write_text(TS_RICH_CLASS, encoding="utf-8")
        index_typescript(path, tmp_path)
        captured = capsys.readouterr()
        assert captured.err == ""
        assert captured.out == ""

    def test_missing_tree_sitter_still_indexes(self, tmp_path, monkeypatch):
        monkeypatch.setattr(indexer_mod, "_TREE_SITTER_AVAILABLE", False)
        path = tmp_path / "svc.ts"
        path.write_text(TS_RICH_CLASS, encoding="utf-8")
        nodes, _ = index_typescript(path, tmp_path)
        assert "svc.UserService.constructor" in _ids(nodes)


# ---------------------------------------------------------------------------
# Java / Rust / C# / Ruby — sample sources
# ---------------------------------------------------------------------------

JAVA_SOURCE = '''\
package com.example.app;
import java.util.List;

@Service
public class UserService extends BaseService implements Repo, Closeable {
    @Autowired
    private final UserRepo repo;
    public UserService(UserRepo r) { this.repo = r; }
    @Override
    public <T extends Comparable<T>> List<T> findAll(int page) { return null; }
    protected void helper() { if (true) { return; } }
}
'''

RUST_SOURCE = '''\
use std::collections::HashMap;
pub mod config {
    pub struct Settings { pub name: String }
}
pub trait Storage { fn get(&self, k: &str) -> Option<String>; }
pub struct Db { conn: String }
impl Storage for Db {
    fn get(&self, k: &str) -> Option<String> { None }
}
impl Db { pub fn new() -> Self { Db { conn: String::new() } } }
pub enum Mode { Fast, Slow }
macro_rules! my_macro { () => {}; }
pub fn helper<'a, T: Clone>(x: &'a T) -> &'a T { x }
fn private_fn() {}
'''

CSHARP_SOURCE = '''\
using System.Threading.Tasks;
namespace MyApp.Controllers {
    public interface IRepo { void Save(); }
    [Authorize]
    public class HomeController : ControllerBase, IRepo {
        [HttpGet]
        public async Task<IActionResult> Index(int id) { return null; }
        public string Name { get; set; }
        public HomeController() {}
        public void Save() {}
    }
}
'''

RUBY_SOURCE = '''\
module Auth
  CONFIG = 5
  HANDLER = Proc.new { |x| x }
  class UserService < Base
    include Comparable
    extend Forwardable
    prepend Loggable
    attr_accessor :name, :email
    attr_reader :id
    def initialize(id); @id = id; end
    def self.create; new(1); end
    def method_missing(n); super; end
  end
end
'''


def _write(tmp_path: Path, name: str, source: str) -> Path:
    path = tmp_path / name
    path.write_text(source, encoding="utf-8")
    return path


def _node(nodes, node_id: str) -> dict:
    return next(n for n in nodes if n["id"] == node_id)


def _relations(edges, relation: str) -> set[tuple[str, str]]:
    return {(e["source"], e["target"]) for e in edges if e["relation"] == relation}


# ---------------------------------------------------------------------------
# Java
# ---------------------------------------------------------------------------


class TestIndexJava:
    @pytest.mark.skipif(not _JAVA_TS_AVAILABLE, reason="requires the 'java' extra")
    def test_class_and_methods(self, tmp_path):
        nodes, _ = index_java(_write(tmp_path, "UserService.java", JAVA_SOURCE), tmp_path)
        ids = _ids(nodes)
        assert "UserService.UserService" in ids
        assert "UserService.UserService.findAll" in ids

    @pytest.mark.skipif(not _JAVA_TS_AVAILABLE, reason="requires the 'java' extra")
    def test_package_extracted(self, tmp_path):
        nodes, _ = index_java(_write(tmp_path, "UserService.java", JAVA_SOURCE), tmp_path)
        assert any(n["type"] == "package" and n["label"] == "com.example.app" for n in nodes)

    @pytest.mark.skipif(not _JAVA_TS_AVAILABLE, reason="requires the 'java' extra")
    def test_constructor_typed_as_constructor(self, tmp_path):
        nodes, _ = index_java(_write(tmp_path, "UserService.java", JAVA_SOURCE), tmp_path)
        assert _node(nodes, "UserService.UserService.UserService")["type"] == "constructor"

    @pytest.mark.skipif(not _JAVA_TS_AVAILABLE, reason="requires the 'java' extra")
    def test_field_extracted(self, tmp_path):
        nodes, _ = index_java(_write(tmp_path, "UserService.java", JAVA_SOURCE), tmp_path)
        assert _node(nodes, "UserService.UserService.repo")["type"] == "field"

    @pytest.mark.skipif(not _JAVA_TS_AVAILABLE, reason="requires the 'java' extra")
    def test_class_annotation_recorded(self, tmp_path):
        nodes, _ = index_java(_write(tmp_path, "UserService.java", JAVA_SOURCE), tmp_path)
        assert "@Service" in _node(nodes, "UserService.UserService")["annotations"]

    @pytest.mark.skipif(not _JAVA_TS_AVAILABLE, reason="requires the 'java' extra")
    def test_field_annotation_recorded(self, tmp_path):
        nodes, _ = index_java(_write(tmp_path, "UserService.java", JAVA_SOURCE), tmp_path)
        assert "@Autowired" in _node(nodes, "UserService.UserService.repo")["annotations"]

    @pytest.mark.skipif(not _JAVA_TS_AVAILABLE, reason="requires the 'java' extra")
    def test_method_annotation_recorded(self, tmp_path):
        nodes, _ = index_java(_write(tmp_path, "UserService.java", JAVA_SOURCE), tmp_path)
        assert "@Override" in _node(nodes, "UserService.UserService.findAll")["annotations"]

    @pytest.mark.skipif(not _JAVA_TS_AVAILABLE, reason="requires the 'java' extra")
    def test_visibility_recorded(self, tmp_path):
        nodes, _ = index_java(_write(tmp_path, "UserService.java", JAVA_SOURCE), tmp_path)
        assert _node(nodes, "UserService.UserService.repo")["visibility"] == "private"
        assert _node(nodes, "UserService.UserService.helper")["visibility"] == "protected"

    @pytest.mark.skipif(not _JAVA_TS_AVAILABLE, reason="requires the 'java' extra")
    def test_generics_in_signature(self, tmp_path):
        nodes, _ = index_java(_write(tmp_path, "UserService.java", JAVA_SOURCE), tmp_path)
        assert "<T extends Comparable<T>>" in _node(
            nodes, "UserService.UserService.findAll")["signature"]

    @pytest.mark.skipif(not _JAVA_TS_AVAILABLE, reason="requires the 'java' extra")
    def test_extends_edge(self, tmp_path):
        _, edges = index_java(_write(tmp_path, "UserService.java", JAVA_SOURCE), tmp_path)
        assert ("UserService.UserService", "BaseService") in _relations(edges, "extends")

    @pytest.mark.skipif(not _JAVA_TS_AVAILABLE, reason="requires the 'java' extra")
    def test_implements_edges(self, tmp_path):
        _, edges = index_java(_write(tmp_path, "UserService.java", JAVA_SOURCE), tmp_path)
        implements = _relations(edges, "implements")
        assert ("UserService.UserService", "Repo") in implements
        assert ("UserService.UserService", "Closeable") in implements

    @pytest.mark.skipif(not _JAVA_TS_AVAILABLE, reason="requires the 'java' extra")
    def test_inner_class_is_nested_in_the_id(self, tmp_path):
        source = "public class Outer {\n  static class Inner {\n    void ping() {}\n  }\n}\n"
        nodes, _ = index_java(_write(tmp_path, "Outer.java", source), tmp_path)
        assert "Outer.Outer.Inner.ping" in _ids(nodes)

    def test_regex_fallback_extracts_class_and_methods(self):
        nodes, _ = _index_java_regex(JAVA_SOURCE, Path("UserService.java"), "UserService")
        ids = _ids(nodes)
        assert "UserService.UserService" in ids
        assert "UserService.UserService.findAll" in ids

    def test_regex_fallback_records_annotations(self):
        nodes, _ = _index_java_regex(JAVA_SOURCE, Path("UserService.java"), "UserService")
        assert "@Service" in _node(nodes, "UserService.UserService")["annotations"]

    def test_regex_fallback_records_visibility(self):
        nodes, _ = _index_java_regex(JAVA_SOURCE, Path("UserService.java"), "UserService")
        assert _node(nodes, "UserService.UserService.helper")["visibility"] == "protected"

    def test_regex_fallback_extends_and_implements(self):
        _, edges = _index_java_regex(JAVA_SOURCE, Path("UserService.java"), "UserService")
        assert ("UserService.UserService", "BaseService") in _relations(edges, "extends")
        assert ("UserService.UserService", "Repo") in _relations(edges, "implements")

    def test_regex_fallback_skips_control_flow(self):
        nodes, _ = _index_java_regex(JAVA_SOURCE, Path("UserService.java"), "UserService")
        assert "UserService.UserService.if" not in _ids(nodes)


# ---------------------------------------------------------------------------
# Rust
# ---------------------------------------------------------------------------


class TestIndexRust:
    @pytest.mark.skipif(not _RUST_TS_AVAILABLE, reason="requires the 'rust' extra")
    def test_struct_trait_enum_extracted(self, tmp_path):
        nodes, _ = index_rust(_write(tmp_path, "db.rs", RUST_SOURCE), tmp_path)
        ids = _ids(nodes)
        assert {"db.Db", "db.Storage", "db.Mode"} <= ids

    @pytest.mark.skipif(not _RUST_TS_AVAILABLE, reason="requires the 'rust' extra")
    def test_node_types(self, tmp_path):
        nodes, _ = index_rust(_write(tmp_path, "db.rs", RUST_SOURCE), tmp_path)
        assert _node(nodes, "db.Db")["type"] == "struct"
        assert _node(nodes, "db.Storage")["type"] == "trait"
        assert _node(nodes, "db.Mode")["type"] == "enum"
        assert _node(nodes, "db.config")["type"] == "module"

    @pytest.mark.skipif(not _RUST_TS_AVAILABLE, reason="requires the 'rust' extra")
    def test_macro_typed_as_macro(self, tmp_path):
        nodes, _ = index_rust(_write(tmp_path, "db.rs", RUST_SOURCE), tmp_path)
        assert _node(nodes, "db.my_macro")["type"] == "macro"

    @pytest.mark.skipif(not _RUST_TS_AVAILABLE, reason="requires the 'rust' extra")
    def test_visibility_pub_vs_private(self, tmp_path):
        nodes, _ = index_rust(_write(tmp_path, "db.rs", RUST_SOURCE), tmp_path)
        assert _node(nodes, "db.helper")["visibility"] == "pub"
        assert _node(nodes, "db.private_fn")["visibility"] == "private"

    @pytest.mark.skipif(not _RUST_TS_AVAILABLE, reason="requires the 'rust' extra")
    def test_lifetimes_in_signature(self, tmp_path):
        nodes, _ = index_rust(_write(tmp_path, "db.rs", RUST_SOURCE), tmp_path)
        helper = _node(nodes, "db.helper")
        assert helper["lifetimes"] == ["a"]
        assert "'a" in helper["signature"]

    @pytest.mark.skipif(not _RUST_TS_AVAILABLE, reason="requires the 'rust' extra")
    def test_impl_trait_creates_implements_edge(self, tmp_path):
        _, edges = index_rust(_write(tmp_path, "db.rs", RUST_SOURCE), tmp_path)
        assert ("db.Db", "Storage") in _relations(edges, "implements")

    @pytest.mark.skipif(not _RUST_TS_AVAILABLE, reason="requires the 'rust' extra")
    def test_inherent_impl_has_no_implements_edge(self, tmp_path):
        source = "pub struct A;\nimpl A { pub fn go() {} }\n"
        _, edges = index_rust(_write(tmp_path, "a.rs", source), tmp_path)
        assert _relations(edges, "implements") == set()

    @pytest.mark.skipif(not _RUST_TS_AVAILABLE, reason="requires the 'rust' extra")
    def test_impl_methods_attach_to_the_type(self, tmp_path):
        nodes, _ = index_rust(_write(tmp_path, "db.rs", RUST_SOURCE), tmp_path)
        assert "db.Db.new" in _ids(nodes)

    @pytest.mark.skipif(not _RUST_TS_AVAILABLE, reason="requires the 'rust' extra")
    def test_use_creates_imports_from_edge(self, tmp_path):
        _, edges = index_rust(_write(tmp_path, "db.rs", RUST_SOURCE), tmp_path)
        assert any(e["relation"] == "imports_from" for e in edges)

    def test_regex_fallback_extracts_items(self):
        nodes, _ = _index_rust_regex(RUST_SOURCE, Path("db.rs"), "db")
        ids = _ids(nodes)
        assert {"db.Db", "db.Storage", "db.Mode", "db.my_macro"} <= ids

    def test_regex_fallback_visibility(self):
        nodes, _ = _index_rust_regex(RUST_SOURCE, Path("db.rs"), "db")
        assert _node(nodes, "db.helper")["visibility"] == "pub"
        assert _node(nodes, "db.private_fn")["visibility"] == "private"

    def test_regex_fallback_lifetimes(self):
        nodes, _ = _index_rust_regex(RUST_SOURCE, Path("db.rs"), "db")
        assert _node(nodes, "db.helper")["lifetimes"] == ["a"]

    def test_regex_fallback_implements_edge(self):
        _, edges = _index_rust_regex(RUST_SOURCE, Path("db.rs"), "db")
        assert ("db.Db", "Storage") in _relations(edges, "implements")


# ---------------------------------------------------------------------------
# C#
# ---------------------------------------------------------------------------


class TestIndexCSharp:
    @pytest.mark.skipif(not _CSHARP_TS_AVAILABLE, reason="requires the 'csharp' extra")
    def test_namespace_nested_in_id(self, tmp_path):
        nodes, _ = index_csharp(_write(tmp_path, "Home.cs", CSHARP_SOURCE), tmp_path)
        assert "Home.MyApp.Controllers.HomeController.Index" in _ids(nodes)

    @pytest.mark.skipif(not _CSHARP_TS_AVAILABLE, reason="requires the 'csharp' extra")
    def test_class_attribute_recorded(self, tmp_path):
        nodes, _ = index_csharp(_write(tmp_path, "Home.cs", CSHARP_SOURCE), tmp_path)
        node = _node(nodes, "Home.MyApp.Controllers.HomeController")
        assert "[Authorize]" in node["attributes"]

    @pytest.mark.skipif(not _CSHARP_TS_AVAILABLE, reason="requires the 'csharp' extra")
    def test_method_attribute_recorded(self, tmp_path):
        nodes, _ = index_csharp(_write(tmp_path, "Home.cs", CSHARP_SOURCE), tmp_path)
        node = _node(nodes, "Home.MyApp.Controllers.HomeController.Index")
        assert "[HttpGet]" in node["attributes"]

    @pytest.mark.skipif(not _CSHARP_TS_AVAILABLE, reason="requires the 'csharp' extra")
    def test_async_method_flagged(self, tmp_path):
        nodes, _ = index_csharp(_write(tmp_path, "Home.cs", CSHARP_SOURCE), tmp_path)
        assert _node(nodes, "Home.MyApp.Controllers.HomeController.Index")["is_async"] is True

    @pytest.mark.skipif(not _CSHARP_TS_AVAILABLE, reason="requires the 'csharp' extra")
    def test_sync_method_not_flagged_async(self, tmp_path):
        nodes, _ = index_csharp(_write(tmp_path, "Home.cs", CSHARP_SOURCE), tmp_path)
        assert "is_async" not in _node(nodes, "Home.MyApp.Controllers.HomeController.Save")

    @pytest.mark.skipif(not _CSHARP_TS_AVAILABLE, reason="requires the 'csharp' extra")
    def test_property_typed_as_property(self, tmp_path):
        nodes, _ = index_csharp(_write(tmp_path, "Home.cs", CSHARP_SOURCE), tmp_path)
        node = _node(nodes, "Home.MyApp.Controllers.HomeController.Name")
        assert node["type"] == "property"
        assert node["label_qualified"] == "HomeController.Name"

    @pytest.mark.skipif(not _CSHARP_TS_AVAILABLE, reason="requires the 'csharp' extra")
    def test_interface_prefix_detected(self, tmp_path):
        nodes, _ = index_csharp(_write(tmp_path, "Home.cs", CSHARP_SOURCE), tmp_path)
        assert _node(nodes, "Home.MyApp.Controllers.IRepo")["is_interface"] is True

    @pytest.mark.skipif(not _CSHARP_TS_AVAILABLE, reason="requires the 'csharp' extra")
    def test_class_is_not_flagged_as_interface(self, tmp_path):
        nodes, _ = index_csharp(_write(tmp_path, "Home.cs", CSHARP_SOURCE), tmp_path)
        node = _node(nodes, "Home.MyApp.Controllers.HomeController")
        assert node.get("is_interface", False) is False

    @pytest.mark.skipif(not _CSHARP_TS_AVAILABLE, reason="requires the 'csharp' extra")
    def test_base_list_splits_extends_and_implements(self, tmp_path):
        _, edges = index_csharp(_write(tmp_path, "Home.cs", CSHARP_SOURCE), tmp_path)
        cls = "Home.MyApp.Controllers.HomeController"
        assert (cls, "ControllerBase") in _relations(edges, "extends")
        assert (cls, "IRepo") in _relations(edges, "implements")

    @pytest.mark.skipif(not _CSHARP_TS_AVAILABLE, reason="requires the 'csharp' extra")
    def test_constructor_typed_as_constructor(self, tmp_path):
        nodes, _ = index_csharp(_write(tmp_path, "Home.cs", CSHARP_SOURCE), tmp_path)
        node = _node(nodes, "Home.MyApp.Controllers.HomeController.HomeController")
        assert node["type"] == "constructor"

    def test_regex_fallback_extracts_types_and_members(self):
        nodes, _ = _index_csharp_regex(CSHARP_SOURCE, Path("Home.cs"), "Home")
        ids = _ids(nodes)
        assert "Home.MyApp.Controllers.HomeController" in ids
        assert "Home.MyApp.Controllers.HomeController.Index" in ids

    def test_regex_fallback_attributes(self):
        nodes, _ = _index_csharp_regex(CSHARP_SOURCE, Path("Home.cs"), "Home")
        node = _node(nodes, "Home.MyApp.Controllers.HomeController")
        assert node["attributes"] == ["[Authorize]"]

    def test_regex_fallback_async_flag(self):
        nodes, _ = _index_csharp_regex(CSHARP_SOURCE, Path("Home.cs"), "Home")
        assert _node(nodes, "Home.MyApp.Controllers.HomeController.Index")["is_async"] is True

    def test_regex_fallback_property(self):
        nodes, _ = _index_csharp_regex(CSHARP_SOURCE, Path("Home.cs"), "Home")
        assert _node(nodes, "Home.MyApp.Controllers.HomeController.Name")["type"] == "property"

    def test_regex_fallback_edges(self):
        _, edges = _index_csharp_regex(CSHARP_SOURCE, Path("Home.cs"), "Home")
        cls = "Home.MyApp.Controllers.HomeController"
        assert (cls, "ControllerBase") in _relations(edges, "extends")
        assert (cls, "IRepo") in _relations(edges, "implements")


# ---------------------------------------------------------------------------
# Ruby
# ---------------------------------------------------------------------------


class TestIndexRuby:
    @pytest.mark.skipif(not _RUBY_TS_AVAILABLE, reason="requires the 'ruby' extra")
    def test_module_and_class_nested(self, tmp_path):
        nodes, _ = index_ruby(_write(tmp_path, "user.rb", RUBY_SOURCE), tmp_path)
        ids = _ids(nodes)
        assert "user.Auth" in ids
        assert "user.Auth.UserService" in ids

    @pytest.mark.skipif(not _RUBY_TS_AVAILABLE, reason="requires the 'ruby' extra")
    def test_instance_method(self, tmp_path):
        nodes, _ = index_ruby(_write(tmp_path, "user.rb", RUBY_SOURCE), tmp_path)
        node = _node(nodes, "user.Auth.UserService.initialize")
        assert node["type"] == "method"
        assert node["is_class_method"] is False

    @pytest.mark.skipif(not _RUBY_TS_AVAILABLE, reason="requires the 'ruby' extra")
    def test_class_method_flagged(self, tmp_path):
        nodes, _ = index_ruby(_write(tmp_path, "user.rb", RUBY_SOURCE), tmp_path)
        assert _node(nodes, "user.Auth.UserService.create")["is_class_method"] is True

    @pytest.mark.skipif(not _RUBY_TS_AVAILABLE, reason="requires the 'ruby' extra")
    def test_method_missing_is_dynamic(self, tmp_path):
        nodes, _ = index_ruby(_write(tmp_path, "user.rb", RUBY_SOURCE), tmp_path)
        assert _node(nodes, "user.Auth.UserService.method_missing")["type"] == "dynamic"

    @pytest.mark.skipif(not _RUBY_TS_AVAILABLE, reason="requires the 'ruby' extra")
    def test_attr_accessor_creates_accessor_nodes(self, tmp_path):
        nodes, _ = index_ruby(_write(tmp_path, "user.rb", RUBY_SOURCE), tmp_path)
        name = _node(nodes, "user.Auth.UserService.name")
        assert name["type"] == "accessor"
        assert name["accessor_kind"] == "attr_accessor"

    @pytest.mark.skipif(not _RUBY_TS_AVAILABLE, reason="requires the 'ruby' extra")
    def test_attr_reader_kind_recorded(self, tmp_path):
        nodes, _ = index_ruby(_write(tmp_path, "user.rb", RUBY_SOURCE), tmp_path)
        assert _node(nodes, "user.Auth.UserService.id")["accessor_kind"] == "attr_reader"

    @pytest.mark.skipif(not _RUBY_TS_AVAILABLE, reason="requires the 'ruby' extra")
    def test_constant_and_proc(self, tmp_path):
        nodes, _ = index_ruby(_write(tmp_path, "user.rb", RUBY_SOURCE), tmp_path)
        assert _node(nodes, "user.Auth.CONFIG")["type"] == "constant"
        assert _node(nodes, "user.Auth.HANDLER")["type"] == "proc"

    @pytest.mark.skipif(not _RUBY_TS_AVAILABLE, reason="requires the 'ruby' extra")
    def test_mixin_edges(self, tmp_path):
        _, edges = index_ruby(_write(tmp_path, "user.rb", RUBY_SOURCE), tmp_path)
        mixins = _relations(edges, "mixin")
        cls = "user.Auth.UserService"
        assert (cls, "Comparable") in mixins
        assert (cls, "Forwardable") in mixins
        assert (cls, "Loggable") in mixins

    @pytest.mark.skipif(not _RUBY_TS_AVAILABLE, reason="requires the 'ruby' extra")
    def test_superclass_edge(self, tmp_path):
        _, edges = index_ruby(_write(tmp_path, "user.rb", RUBY_SOURCE), tmp_path)
        assert ("user.Auth.UserService", "Base") in _relations(edges, "extends")

    def test_regex_fallback_nesting(self):
        nodes, _ = _index_ruby_regex(RUBY_SOURCE, Path("user.rb"), "user")
        assert "user.Auth.UserService.initialize" in _ids(nodes)

    def test_regex_fallback_class_method_flag(self):
        nodes, _ = _index_ruby_regex(RUBY_SOURCE, Path("user.rb"), "user")
        assert _node(nodes, "user.Auth.UserService.create")["is_class_method"] is True

    def test_regex_fallback_method_missing(self):
        nodes, _ = _index_ruby_regex(RUBY_SOURCE, Path("user.rb"), "user")
        assert _node(nodes, "user.Auth.UserService.method_missing")["type"] == "dynamic"

    def test_regex_fallback_accessors(self):
        nodes, _ = _index_ruby_regex(RUBY_SOURCE, Path("user.rb"), "user")
        assert _node(nodes, "user.Auth.UserService.email")["accessor_kind"] == "attr_accessor"

    def test_regex_fallback_proc_vs_constant(self):
        nodes, _ = _index_ruby_regex(RUBY_SOURCE, Path("user.rb"), "user")
        assert _node(nodes, "user.Auth.HANDLER")["type"] == "proc"
        assert _node(nodes, "user.Auth.CONFIG")["type"] == "constant"

    def test_regex_fallback_mixin_edges(self):
        _, edges = _index_ruby_regex(RUBY_SOURCE, Path("user.rb"), "user")
        assert ("user.Auth.UserService", "Comparable") in _relations(edges, "mixin")


# ---------------------------------------------------------------------------
# Wiring: extensions, project indexing, parser summary
# ---------------------------------------------------------------------------


class TestNewLanguageWiring:
    @pytest.mark.parametrize("ext", [".java", ".rs", ".cs", ".rb"])
    def test_extension_registered(self, ext):
        from slurp.indexer import _INDEXED_EXTENSIONS
        assert ext in _INDEXED_EXTENSIONS

    def test_index_project_picks_up_all_four(self, tmp_path):
        _write(tmp_path, "A.java", JAVA_SOURCE)
        _write(tmp_path, "b.rs", RUST_SOURCE)
        _write(tmp_path, "C.cs", CSHARP_SOURCE)
        _write(tmp_path, "d.rb", RUBY_SOURCE)
        graph = index_project(tmp_path)
        files = {n["source_file"] for n in graph["nodes"] if n.get("source_file")}
        assert {"A.java", "b.rs", "C.cs", "d.rb"} <= files

    @pytest.mark.parametrize("ext,language", [
        (".java", "Java"), (".rs", "Rust"), (".cs", "C#"), (".rb", "Ruby"),
    ])
    def test_parser_summary_lists_language(self, ext, language):
        assert any(lang == language for lang, _, _ in parser_summary({ext}))

    @pytest.mark.parametrize("ext,flag", [
        (".java", "_JAVA_TS_AVAILABLE"), (".rs", "_RUST_TS_AVAILABLE"),
        (".cs", "_CSHARP_TS_AVAILABLE"), (".rb", "_RUBY_TS_AVAILABLE"),
    ])
    def test_parser_summary_reports_fallback(self, ext, flag, monkeypatch):
        monkeypatch.setattr(indexer_mod, flag, False)
        _, parser, is_fallback = parser_summary({ext})[0]
        assert parser == "regex fallback"
        assert is_fallback is True

    def test_go_is_not_marked_as_fallback(self):
        assert parser_summary({".go"}) == [("Go", "regex", False)]

    def test_cli_shows_the_new_languages(self, tmp_path):
        _write(tmp_path, "A.java", JAVA_SOURCE)
        _write(tmp_path, "b.rs", RUST_SOURCE)
        result = CliRunner().invoke(
            cli, ["index", str(tmp_path), "--output", str(tmp_path / "g.json")])
        assert result.exit_code == 0, result.output
        assert "Java" in result.output
        assert "Rust" in result.output


class TestNewLanguageFallbackSilence:
    """An absent grammar must degrade quietly, exactly like TypeScript's."""

    @pytest.mark.parametrize("flag,fn,name,source", [
        ("_JAVA_TS_AVAILABLE", "index_java", "A.java", JAVA_SOURCE),
        ("_RUST_TS_AVAILABLE", "index_rust", "b.rs", RUST_SOURCE),
        ("_CSHARP_TS_AVAILABLE", "index_csharp", "C.cs", CSHARP_SOURCE),
        ("_RUBY_TS_AVAILABLE", "index_ruby", "d.rb", RUBY_SOURCE),
    ])
    def test_missing_grammar_is_silent(self, flag, fn, name, source,
                                       tmp_path, monkeypatch, capsys):
        monkeypatch.setattr(indexer_mod, flag, False)
        path = _write(tmp_path, name, source)
        nodes, _ = getattr(indexer_mod, fn)(path, tmp_path)
        captured = capsys.readouterr()
        assert captured.err == ""
        assert captured.out == ""
        assert len(nodes) > 1  # regex still produced something


# ---------------------------------------------------------------------------
# PHP / Kotlin / Scala / Swift — sample sources
# ---------------------------------------------------------------------------

PHP_SOURCE = '''\
<?php
namespace App\\Controllers;
use App\\Traits\\Loggable;
#[Route('/home')]
class HomeController extends Base implements Jsonable {
    use Loggable;
    private string $name;
    public function __construct(string $n) { $this->name = $n; }
    public function __get($k) { return null; }
    protected function index(int $id): string { return "x"; }
}
function helper(): void {}
'''

KOTLIN_SOURCE = '''\
package com.example
data class User(val id: Int, val name: String)
sealed class Result {
}
object Singleton { fun ping() {} }
class Repo {
    companion object { fun create() = Repo() }
    suspend fun fetch(id: Int): User? = null
}
fun String.slugify(): String = this
'''

SCALA_SOURCE = '''\
package com.example
trait Storage { def get(k: String): Option[String] }
case class User(id: Int, name: String)
class Repo(db: String) extends Base with Storage {
  val cache = Map.empty[String, String]
  var counter = 0
  def find(id: Int): Option[User] = None
  implicit def toStr(u: User): String = u.name
}
object Repo { def apply() = new Repo("") }
'''

SWIFT_SOURCE = '''\
import Foundation
protocol Drawable { func draw() }
struct Point: Drawable {
    var x: Int
    func draw() {}
}
class ViewController: UIViewController, Drawable {
    @IBOutlet var label: UILabel!
    var area: Int { return 2 }
    func draw() {}
    func load() async throws {}
}
extension Point {
    func scaled() -> Point { return self }
}
enum State { case on }
'''


# ---------------------------------------------------------------------------
# PHP
# ---------------------------------------------------------------------------


class TestIndexPhp:
    @pytest.mark.skipif(not _PHP_TS_AVAILABLE, reason="requires the 'php' extra")
    def test_class_and_methods(self, tmp_path):
        nodes, _ = index_php(_write(tmp_path, "Home.php", PHP_SOURCE), tmp_path)
        ids = _ids(nodes)
        assert "Home.HomeController" in ids
        assert "Home.HomeController.index" in ids

    @pytest.mark.skipif(not _PHP_TS_AVAILABLE, reason="requires the 'php' extra")
    def test_namespace_extracted(self, tmp_path):
        nodes, _ = index_php(_write(tmp_path, "Home.php", PHP_SOURCE), tmp_path)
        assert any(n["type"] == "namespace" for n in nodes)

    @pytest.mark.skipif(not _PHP_TS_AVAILABLE, reason="requires the 'php' extra")
    def test_constructor_typed(self, tmp_path):
        nodes, _ = index_php(_write(tmp_path, "Home.php", PHP_SOURCE), tmp_path)
        assert _node(nodes, "Home.HomeController.__construct")["type"] == "constructor"

    @pytest.mark.skipif(not _PHP_TS_AVAILABLE, reason="requires the 'php' extra")
    def test_magic_method_typed(self, tmp_path):
        nodes, _ = index_php(_write(tmp_path, "Home.php", PHP_SOURCE), tmp_path)
        assert _node(nodes, "Home.HomeController.__get")["type"] == "magic"

    @pytest.mark.skipif(not _PHP_TS_AVAILABLE, reason="requires the 'php' extra")
    def test_attribute_recorded(self, tmp_path):
        nodes, _ = index_php(_write(tmp_path, "Home.php", PHP_SOURCE), tmp_path)
        assert "#[Route]" in _node(nodes, "Home.HomeController")["attributes"]

    @pytest.mark.skipif(not _PHP_TS_AVAILABLE, reason="requires the 'php' extra")
    def test_visibility_recorded(self, tmp_path):
        nodes, _ = index_php(_write(tmp_path, "Home.php", PHP_SOURCE), tmp_path)
        assert _node(nodes, "Home.HomeController.index")["visibility"] == "protected"

    @pytest.mark.skipif(not _PHP_TS_AVAILABLE, reason="requires the 'php' extra")
    def test_trait_use_is_a_mixin_edge(self, tmp_path):
        _, edges = index_php(_write(tmp_path, "Home.php", PHP_SOURCE), tmp_path)
        assert ("Home.HomeController", "Loggable") in _relations(edges, "mixin")

    @pytest.mark.skipif(not _PHP_TS_AVAILABLE, reason="requires the 'php' extra")
    def test_extends_and_implements(self, tmp_path):
        _, edges = index_php(_write(tmp_path, "Home.php", PHP_SOURCE), tmp_path)
        assert ("Home.HomeController", "Base") in _relations(edges, "extends")
        assert ("Home.HomeController", "Jsonable") in _relations(edges, "implements")

    @pytest.mark.skipif(not _PHP_TS_AVAILABLE, reason="requires the 'php' extra")
    def test_trait_declaration_typed(self, tmp_path):
        nodes, _ = index_php(_write(tmp_path, "T.php", "<?php\ntrait T { public function g() {} }\n"), tmp_path)
        assert _node(nodes, "T.T")["type"] == "trait"

    def test_regex_fallback_class_and_members(self):
        nodes, _ = _index_php_regex(PHP_SOURCE, Path("Home.php"), "Home")
        ids = _ids(nodes)
        assert "Home.App\\Controllers.HomeController" in ids or "Home.HomeController" in ids
        assert any(i.endswith(".index") for i in ids)

    def test_regex_fallback_magic_method(self):
        nodes, _ = _index_php_regex(PHP_SOURCE, Path("Home.php"), "Home")
        magic = [n for n in nodes if n["type"] == "magic"]
        assert any(n["label"] == "__get" for n in magic)

    def test_regex_fallback_constructor(self):
        nodes, _ = _index_php_regex(PHP_SOURCE, Path("Home.php"), "Home")
        assert any(n["type"] == "constructor" and n["label"] == "__construct" for n in nodes)

    def test_regex_fallback_mixin_edge(self):
        _, edges = _index_php_regex(PHP_SOURCE, Path("Home.php"), "Home")
        assert any(e["relation"] == "mixin" and e["target"] == "Loggable" for e in edges)

    def test_regex_fallback_visibility(self):
        nodes, _ = _index_php_regex(PHP_SOURCE, Path("Home.php"), "Home")
        index = next(n for n in nodes if n["label"] == "index")
        assert index["visibility"] == "protected"


# ---------------------------------------------------------------------------
# Kotlin
# ---------------------------------------------------------------------------


class TestIndexKotlin:
    def test_data_class_flagged(self, tmp_path):
        nodes, _ = index_kotlin(_write(tmp_path, "Repo.kt", KOTLIN_SOURCE), tmp_path)
        assert _node(nodes, "Repo.User")["is_data_class"] is True

    def test_sealed_class_flagged(self, tmp_path):
        nodes, _ = index_kotlin(_write(tmp_path, "Repo.kt", KOTLIN_SOURCE), tmp_path)
        assert _node(nodes, "Repo.Result")["is_sealed"] is True

    def test_object_typed_as_object(self, tmp_path):
        nodes, _ = index_kotlin(_write(tmp_path, "Repo.kt", KOTLIN_SOURCE), tmp_path)
        assert _node(nodes, "Repo.Singleton")["type"] == "object"

    def test_companion_nested_under_class(self, tmp_path):
        nodes, _ = index_kotlin(_write(tmp_path, "Repo.kt", KOTLIN_SOURCE), tmp_path)
        companion = _node(nodes, "Repo.Repo.Companion")
        assert companion["type"] == "object"
        assert companion["is_companion"] is True

    def test_suspend_function_flagged(self, tmp_path):
        nodes, _ = index_kotlin(_write(tmp_path, "Repo.kt", KOTLIN_SOURCE), tmp_path)
        assert _node(nodes, "Repo.Repo.fetch")["is_suspend"] is True

    def test_extension_function_records_receiver(self, tmp_path):
        nodes, _ = index_kotlin(_write(tmp_path, "Repo.kt", KOTLIN_SOURCE), tmp_path)
        assert _node(nodes, "Repo.slugify")["extends_type"] == "String"

    def test_package_extracted(self, tmp_path):
        nodes, _ = index_kotlin(_write(tmp_path, "Repo.kt", KOTLIN_SOURCE), tmp_path)
        assert any(n["type"] == "package" for n in nodes)

    def test_constructor_params_are_not_supertypes(self, tmp_path):
        """`data class User(val id: Int)` must not yield `User extends Int`."""
        _, edges = index_kotlin(_write(tmp_path, "Repo.kt", KOTLIN_SOURCE), tmp_path)
        assert ("Repo.User", "Int") not in _relations(edges, "extends")

    def test_regex_fallback_covers_everything(self):
        nodes, _ = _index_kotlin_regex(KOTLIN_SOURCE, Path("Repo.kt"), "Repo")
        ids = _ids(nodes)
        assert {"Repo.User", "Repo.Singleton", "Repo.Repo",
                "Repo.Repo.Companion", "Repo.slugify"} <= ids

    def test_regex_fallback_suspend(self):
        nodes, _ = _index_kotlin_regex(KOTLIN_SOURCE, Path("Repo.kt"), "Repo")
        assert _node(nodes, "Repo.Repo.fetch")["is_suspend"] is True


# ---------------------------------------------------------------------------
# Scala
# ---------------------------------------------------------------------------


class TestIndexScala:
    @pytest.mark.skipif(not _SCALA_TS_AVAILABLE, reason="requires the 'scala' extra")
    def test_case_class_flagged(self, tmp_path):
        nodes, _ = index_scala(_write(tmp_path, "Repo.scala", SCALA_SOURCE), tmp_path)
        assert _node(nodes, "Repo.User")["is_case"] is True

    @pytest.mark.skipif(not _SCALA_TS_AVAILABLE, reason="requires the 'scala' extra")
    def test_trait_typed(self, tmp_path):
        nodes, _ = index_scala(_write(tmp_path, "Repo.scala", SCALA_SOURCE), tmp_path)
        assert _node(nodes, "Repo.Storage")["type"] == "trait"

    @pytest.mark.skipif(not _SCALA_TS_AVAILABLE, reason="requires the 'scala' extra")
    def test_def_val_var_preserved_as_types(self, tmp_path):
        nodes, _ = index_scala(_write(tmp_path, "Repo.scala", SCALA_SOURCE), tmp_path)
        assert _node(nodes, "Repo.Repo.find")["type"] == "def"
        assert _node(nodes, "Repo.Repo.cache")["type"] == "val"
        assert _node(nodes, "Repo.Repo.counter")["type"] == "var"

    @pytest.mark.skipif(not _SCALA_TS_AVAILABLE, reason="requires the 'scala' extra")
    def test_implicit_flagged(self, tmp_path):
        nodes, _ = index_scala(_write(tmp_path, "Repo.scala", SCALA_SOURCE), tmp_path)
        assert _node(nodes, "Repo.Repo.toStr")["is_implicit"] is True

    @pytest.mark.skipif(not _SCALA_TS_AVAILABLE, reason="requires the 'scala' extra")
    def test_non_implicit_not_flagged(self, tmp_path):
        nodes, _ = index_scala(_write(tmp_path, "Repo.scala", SCALA_SOURCE), tmp_path)
        assert "is_implicit" not in _node(nodes, "Repo.Repo.find")

    @pytest.mark.skipif(not _SCALA_TS_AVAILABLE, reason="requires the 'scala' extra")
    def test_extends_and_with_edges(self, tmp_path):
        _, edges = index_scala(_write(tmp_path, "Repo.scala", SCALA_SOURCE), tmp_path)
        assert ("Repo.Repo", "Base") in _relations(edges, "extends")
        assert ("Repo.Repo", "Storage") in _relations(edges, "with")

    @pytest.mark.skipif(not _SCALA_TS_AVAILABLE, reason="requires the 'scala' extra")
    def test_companion_object_does_not_collide_with_class(self, tmp_path):
        nodes, _ = index_scala(_write(tmp_path, "Repo.scala", SCALA_SOURCE), tmp_path)
        ids = [n["id"] for n in nodes]
        assert len(ids) == len(set(ids))
        assert _node(nodes, "Repo.Companion")["is_companion"] is True

    @pytest.mark.skipif(not _SCALA_TS_AVAILABLE, reason="requires the 'scala' extra")
    def test_pattern_matching_is_not_a_node(self, tmp_path):
        source = "object A { def f(x: Int) = x match { case 1 => 1; case _ => 0 } }\n"
        nodes, _ = index_scala(_write(tmp_path, "A.scala", source), tmp_path)
        assert not any(n["label"] == "match" for n in nodes)

    def test_regex_fallback_case_class(self):
        nodes, _ = _index_scala_regex(SCALA_SOURCE, Path("Repo.scala"), "Repo")
        assert _node(nodes, "Repo.User")["is_case"] is True

    def test_regex_fallback_def_val_var(self):
        nodes, _ = _index_scala_regex(SCALA_SOURCE, Path("Repo.scala"), "Repo")
        assert _node(nodes, "Repo.Repo.cache")["type"] == "val"
        assert _node(nodes, "Repo.Repo.counter")["type"] == "var"

    def test_regex_fallback_implicit(self):
        nodes, _ = _index_scala_regex(SCALA_SOURCE, Path("Repo.scala"), "Repo")
        assert _node(nodes, "Repo.Repo.toStr")["is_implicit"] is True

    def test_regex_fallback_with_edge(self):
        _, edges = _index_scala_regex(SCALA_SOURCE, Path("Repo.scala"), "Repo")
        assert ("Repo.Repo", "Storage") in _relations(edges, "with")


# ---------------------------------------------------------------------------
# Swift
# ---------------------------------------------------------------------------


class TestIndexSwift:
    @pytest.mark.skipif(not _SWIFT_TS_AVAILABLE, reason="requires the 'swift' extra")
    def test_protocol_typed(self, tmp_path):
        nodes, _ = index_swift(_write(tmp_path, "View.swift", SWIFT_SOURCE), tmp_path)
        assert _node(nodes, "View.Drawable")["type"] == "protocol"

    @pytest.mark.skipif(not _SWIFT_TS_AVAILABLE, reason="requires the 'swift' extra")
    def test_struct_and_class_distinguished(self, tmp_path):
        nodes, _ = index_swift(_write(tmp_path, "View.swift", SWIFT_SOURCE), tmp_path)
        assert _node(nodes, "View.Point")["type"] == "struct"
        assert _node(nodes, "View.ViewController")["type"] == "class"

    @pytest.mark.skipif(not _SWIFT_TS_AVAILABLE, reason="requires the 'swift' extra")
    def test_enum_distinguished(self, tmp_path):
        nodes, _ = index_swift(_write(tmp_path, "View.swift", SWIFT_SOURCE), tmp_path)
        assert _node(nodes, "View.State")["type"] == "enum"

    @pytest.mark.skipif(not _SWIFT_TS_AVAILABLE, reason="requires the 'swift' extra")
    def test_conforms_to_edges(self, tmp_path):
        _, edges = index_swift(_write(tmp_path, "View.swift", SWIFT_SOURCE), tmp_path)
        conforms = _relations(edges, "conforms_to")
        assert ("View.Point", "Drawable") in conforms
        assert ("View.ViewController", "Drawable") in conforms

    @pytest.mark.skipif(not _SWIFT_TS_AVAILABLE, reason="requires the 'swift' extra")
    def test_extension_typed_and_linked(self, tmp_path):
        nodes, edges = index_swift(_write(tmp_path, "View.swift", SWIFT_SOURCE), tmp_path)
        assert any(n["type"] == "extension" for n in nodes)
        assert any(e["relation"] == "extends" and e["target"] == "Point" for e in edges)

    @pytest.mark.skipif(not _SWIFT_TS_AVAILABLE, reason="requires the 'swift' extra")
    def test_attribute_recorded(self, tmp_path):
        nodes, _ = index_swift(_write(tmp_path, "View.swift", SWIFT_SOURCE), tmp_path)
        assert "@IBOutlet" in _node(nodes, "View.ViewController.label")["attributes"]

    @pytest.mark.skipif(not _SWIFT_TS_AVAILABLE, reason="requires the 'swift' extra")
    def test_computed_property_flagged(self, tmp_path):
        nodes, _ = index_swift(_write(tmp_path, "View.swift", SWIFT_SOURCE), tmp_path)
        assert _node(nodes, "View.ViewController.area")["is_computed"] is True

    @pytest.mark.skipif(not _SWIFT_TS_AVAILABLE, reason="requires the 'swift' extra")
    def test_stored_property_not_computed(self, tmp_path):
        nodes, _ = index_swift(_write(tmp_path, "View.swift", SWIFT_SOURCE), tmp_path)
        assert "is_computed" not in _node(nodes, "View.Point.x")

    @pytest.mark.skipif(not _SWIFT_TS_AVAILABLE, reason="requires the 'swift' extra")
    def test_async_function_flagged(self, tmp_path):
        nodes, _ = index_swift(_write(tmp_path, "View.swift", SWIFT_SOURCE), tmp_path)
        assert _node(nodes, "View.ViewController.load")["is_async"] is True

    @pytest.mark.skipif(not _SWIFT_TS_AVAILABLE, reason="requires the 'swift' extra")
    def test_guard_and_defer_are_not_nodes(self, tmp_path):
        source = "class A {\n  func go() {\n    guard let x = y else { return }\n    defer { cleanup() }\n  }\n}\n"
        nodes, _ = index_swift(_write(tmp_path, "A.swift", source), tmp_path)
        labels = {n["label"] for n in nodes}
        assert "guard" not in labels
        assert "defer" not in labels

    def test_regex_fallback_types(self):
        nodes, _ = _index_swift_regex(SWIFT_SOURCE, Path("View.swift"), "View")
        assert _node(nodes, "View.Drawable")["type"] == "protocol"
        assert _node(nodes, "View.Point")["type"] == "struct"

    def test_regex_fallback_computed_property(self):
        nodes, _ = _index_swift_regex(SWIFT_SOURCE, Path("View.swift"), "View")
        assert _node(nodes, "View.ViewController.area")["is_computed"] is True

    def test_regex_fallback_async(self):
        nodes, _ = _index_swift_regex(SWIFT_SOURCE, Path("View.swift"), "View")
        assert _node(nodes, "View.ViewController.load")["is_async"] is True

    def test_regex_fallback_conforms_to(self):
        _, edges = _index_swift_regex(SWIFT_SOURCE, Path("View.swift"), "View")
        assert ("View.Point", "Drawable") in _relations(edges, "conforms_to")


# ---------------------------------------------------------------------------
# Broken-grammar guard + wiring for the second language batch
# ---------------------------------------------------------------------------


class TestBrokenTreeGuard:
    def test_clean_tree_is_not_broken(self):
        class _Root:
            has_error = False
        class _Tree:
            root_node = _Root()
        assert _tree_is_broken(_Tree()) is False

    def test_error_tree_is_broken(self):
        class _Root:
            has_error = True
        class _Tree:
            root_node = _Root()
        assert _tree_is_broken(_Tree()) is True

    def test_missing_root_is_not_broken(self):
        class _Tree:
            root_node = None
        assert _tree_is_broken(_Tree()) is False

    @pytest.mark.skipif(not _KOTLIN_TS_AVAILABLE, reason="requires the 'kotlin' extra")
    def test_kotlin_falls_back_and_warns(self, tmp_path, capsys):
        """tree-sitter-kotlin 1.1.0 mis-parses class-then-object; the guard
        must catch it rather than silently losing most of the file."""
        nodes, _ = index_kotlin(_write(tmp_path, "Repo.kt", KOTLIN_SOURCE), tmp_path)
        assert "ERROR nodes" in capsys.readouterr().err
        assert "Repo.Singleton" in _ids(nodes)


class TestSecondBatchWiring:
    @pytest.mark.parametrize("ext", [".php", ".kt", ".kts", ".scala", ".swift"])
    def test_extension_registered(self, ext):
        from slurp.indexer import _INDEXED_EXTENSIONS
        assert ext in _INDEXED_EXTENSIONS

    @pytest.mark.parametrize("ext,language", [
        (".php", "PHP"), (".kt", "Kotlin"), (".scala", "Scala"), (".swift", "Swift"),
    ])
    def test_parser_summary_lists_language(self, ext, language):
        assert any(lang == language for lang, _, _ in parser_summary({ext}))

    @pytest.mark.parametrize("ext,flag", [
        (".php", "_PHP_TS_AVAILABLE"), (".kt", "_KOTLIN_TS_AVAILABLE"),
        (".scala", "_SCALA_TS_AVAILABLE"), (".swift", "_SWIFT_TS_AVAILABLE"),
    ])
    def test_parser_summary_reports_fallback(self, ext, flag, monkeypatch):
        monkeypatch.setattr(indexer_mod, flag, False)
        _, parser, is_fallback = parser_summary({ext})[0]
        assert parser == "regex fallback"
        assert is_fallback is True

    def test_index_project_picks_up_all_four(self, tmp_path):
        _write(tmp_path, "a.php", PHP_SOURCE)
        _write(tmp_path, "b.kt", KOTLIN_SOURCE)
        _write(tmp_path, "c.scala", SCALA_SOURCE)
        _write(tmp_path, "d.swift", SWIFT_SOURCE)
        graph = index_project(tmp_path)
        files = {n["source_file"] for n in graph["nodes"] if n.get("source_file")}
        assert {"a.php", "b.kt", "c.scala", "d.swift"} <= files

    @pytest.mark.parametrize("flag,fn,name,source", [
        ("_PHP_TS_AVAILABLE", "index_php", "a.php", PHP_SOURCE),
        ("_KOTLIN_TS_AVAILABLE", "index_kotlin", "b.kt", KOTLIN_SOURCE),
        ("_SCALA_TS_AVAILABLE", "index_scala", "c.scala", SCALA_SOURCE),
        ("_SWIFT_TS_AVAILABLE", "index_swift", "d.swift", SWIFT_SOURCE),
    ])
    def test_missing_grammar_is_silent(self, flag, fn, name, source,
                                       tmp_path, monkeypatch, capsys):
        monkeypatch.setattr(indexer_mod, flag, False)
        nodes, _ = getattr(indexer_mod, fn)(_write(tmp_path, name, source), tmp_path)
        captured = capsys.readouterr()
        assert captured.err == ""
        assert captured.out == ""
        assert len(nodes) > 1


# ---------------------------------------------------------------------------
# format_parser_summary — line wrapping
# ---------------------------------------------------------------------------


class TestFormatParserSummary:
    @staticmethod
    def _summary(n: int) -> list[tuple[str, str, bool]]:
        names = ["Python", "TypeScript", "Java", "Rust", "C#",
                 "Ruby", "PHP", "Kotlin", "Scala", "Swift"]
        return [(names[i], "tree-sitter", False) for i in range(n)]

    def test_empty_summary_yields_no_lines(self):
        assert format_parser_summary([]) == []

    @pytest.mark.parametrize("n", [1, 2, 3, 4])
    def test_four_or_fewer_stay_on_one_line(self, n):
        assert len(format_parser_summary(self._summary(n))) == 1

    @pytest.mark.parametrize("n,expected", [(5, 2), (6, 2), (7, 3), (9, 3), (10, 4)])
    def test_more_than_four_wrap_at_three_per_line(self, n, expected):
        assert len(format_parser_summary(self._summary(n))) == expected

    def test_first_line_starts_with_the_prefix(self):
        lines = format_parser_summary(self._summary(10))
        assert lines[0].startswith("  Parsers: ")

    def test_continuation_lines_indent_eleven_spaces(self):
        lines = format_parser_summary(self._summary(10))
        for line in lines[1:]:
            assert line.startswith(" " * 11)
            assert not line.startswith(" " * 12)

    def test_continuation_aligns_under_the_first_language(self):
        lines = format_parser_summary(self._summary(10))
        first_language_col = lines[0].index("Python")
        for line in lines[1:]:
            assert len(line) - len(line.lstrip()) == first_language_col

    def test_no_line_holds_more_than_three_languages(self):
        for line in format_parser_summary(self._summary(10)):
            assert line.count("·") <= 2

    def test_every_language_appears_exactly_once(self):
        joined = " ".join(format_parser_summary(self._summary(10)))
        for lang in ("Python", "TypeScript", "Java", "Rust", "C#",
                     "Ruby", "PHP", "Kotlin", "Scala", "Swift"):
            assert joined.count(f"{lang} (") == 1

    def test_single_line_output_matches_expected_shape(self):
        summary = [("Python", "ast", False), ("Go", "regex", False)]
        assert format_parser_summary(summary) == ["  Parsers: Python (ast) · Go (regex)"]

    def test_fallback_is_wrapped_in_orange_markup(self):
        summary = [("Kotlin", "regex fallback", True)]
        assert "[orange1]Kotlin (regex fallback)[/]" in format_parser_summary(summary)[0]

    def test_non_fallback_has_no_markup(self):
        summary = [("Python", "ast", False)]
        assert "orange1" not in format_parser_summary(summary)[0]

    def test_fallback_markup_survives_wrapping(self):
        summary = self._summary(9) + [("Kotlin", "regex fallback", True)]
        joined = " ".join(format_parser_summary(summary))
        assert "[orange1]Kotlin (regex fallback)[/]" in joined

    def test_wrapped_output_has_no_overlong_line(self):
        """The whole point: no display line should blow past a terminal width."""
        for line in format_parser_summary(self._summary(10)):
            assert len(re.sub(r"\[/?[\w]*\]", "", line)) <= 100


class TestParserSummaryWrappingCLI:
    def test_cli_wraps_with_many_languages(self, tmp_path):
        _write(tmp_path, "a.py", "def f(): pass\n")
        _write(tmp_path, "b.ts", "export function g() {}\n")
        _write(tmp_path, "c.java", JAVA_SOURCE)
        _write(tmp_path, "d.rs", RUST_SOURCE)
        _write(tmp_path, "e.cs", CSHARP_SOURCE)
        _write(tmp_path, "f.rb", RUBY_SOURCE)
        result = CliRunner().invoke(
            cli, ["index", str(tmp_path), "--output", str(tmp_path / "g.json")])
        assert result.exit_code == 0, result.output
        parser_lines = [ln for ln in result.output.splitlines()
                        if "Parsers:" in ln or ln.startswith(" " * 11)]
        assert len(parser_lines) >= 2

    def test_cli_single_line_for_few_languages(self, tmp_path):
        _write(tmp_path, "a.py", "def f(): pass\n")
        result = CliRunner().invoke(
            cli, ["index", str(tmp_path), "--output", str(tmp_path / "g.json")])
        assert "  Parsers: Python (ast)" in result.output


# ---------------------------------------------------------------------------
# C / C++ / Lua / Elixir / PowerShell — sample sources
# ---------------------------------------------------------------------------

C_HEADER_SOURCE = '''\
#include <stdio.h>
#define SQUARE(x) ((x)*(x))
typedef struct { int x; } Point;
enum Color { RED, GREEN };
int helper(int a);
'''

C_IMPL_SOURCE = '''\
#include "point.h"
static int helper(int a) { return a; }
int main(void) { return 0; }
'''

CPP_SOURCE = '''\
#include <vector>
namespace app {
template<typename T>
class Repo {
public:
    Repo();
    T get(int id);
};
struct Point { int x; };
}
extern "C" { void c_api(void); }
'''

LUA_SOURCE = '''\
local M = {}
local function helper(x) return x end
function M.create(a) return a end
function M:method(b) return b end
function globalFn(c) return c end
'''

ELIXIR_SOURCE = '''\
defmodule App.Web.Router do
  use Phoenix.Router
  import Plug.Conn
  alias App.Repo
  defstruct [:id, :name]
  def index(conn), do: conn
  defp helper(x), do: x
  defmacro route(p), do: p
end
'''

POWERSHELL_SOURCE = '''\
#requires -Version 5.1
class Config {
    [string] GetPath() { return "x" }
}
[CmdletBinding()]
function Get-User {
    param([string]$Name)
    return $Name
}
function Set-Config { return 1 }
'''


class TestIndexC:
    @pytest.mark.skipif(not _C_TS_AVAILABLE, reason="requires the 'cpp' extra")
    def test_function_prototype_in_header(self, tmp_path):
        nodes, _ = index_c(_write(tmp_path, "point.h", C_HEADER_SOURCE), tmp_path)
        assert "point.helper" in _ids(nodes)

    @pytest.mark.skipif(not _C_TS_AVAILABLE, reason="requires the 'cpp' extra")
    def test_header_flagged(self, tmp_path):
        nodes, _ = index_c(_write(tmp_path, "point.h", C_HEADER_SOURCE), tmp_path)
        assert _node(nodes, "point.helper")["is_header"] is True

    @pytest.mark.skipif(not _C_TS_AVAILABLE, reason="requires the 'cpp' extra")
    def test_implementation_not_flagged_as_header(self, tmp_path):
        nodes, _ = index_c(_write(tmp_path, "point.c", C_IMPL_SOURCE), tmp_path)
        assert "is_header" not in _node(nodes, "point.main")

    @pytest.mark.skipif(not _C_TS_AVAILABLE, reason="requires the 'cpp' extra")
    def test_macro_with_params(self, tmp_path):
        nodes, _ = index_c(_write(tmp_path, "point.h", C_HEADER_SOURCE), tmp_path)
        assert _node(nodes, "point.SQUARE")["type"] == "macro"

    @pytest.mark.skipif(not _C_TS_AVAILABLE, reason="requires the 'cpp' extra")
    def test_typedef_and_enum(self, tmp_path):
        nodes, _ = index_c(_write(tmp_path, "point.h", C_HEADER_SOURCE), tmp_path)
        assert _node(nodes, "point.Point")["type"] == "typedef"
        assert _node(nodes, "point.Color")["type"] == "enum"

    @pytest.mark.skipif(not _C_TS_AVAILABLE, reason="requires the 'cpp' extra")
    def test_include_creates_import_edge(self, tmp_path):
        _, edges = index_c(_write(tmp_path, "point.h", C_HEADER_SOURCE), tmp_path)
        assert any(e["relation"] == "imports_from" for e in edges)

    def test_regex_fallback_extracts_symbols(self):
        nodes, _ = _index_c_regex(C_HEADER_SOURCE, Path("point.h"), "point")
        ids = _ids(nodes)
        assert "point.SQUARE" in ids
        assert "point.Color" in ids

    def test_regex_fallback_marks_header(self):
        nodes, _ = _index_c_regex(C_HEADER_SOURCE, Path("point.h"), "point")
        assert _node(nodes, "point.SQUARE")["is_header"] is True

    def test_regex_fallback_impl_not_header(self):
        nodes, _ = _index_c_regex(C_IMPL_SOURCE, Path("point.c"), "point")
        assert _node(nodes, "point.main")["is_header"] is False

    def test_regex_fallback_skips_control_flow(self):
        nodes, _ = _index_c_regex("int f(void) { if (x) { return 1; } }\n",
                                  Path("a.c"), "a")
        assert "a.if" not in _ids(nodes)


class TestIndexCpp:
    @pytest.mark.skipif(not _CPP_TS_AVAILABLE, reason="requires the 'cpp' extra")
    def test_namespace_nested_in_id(self, tmp_path):
        nodes, _ = index_cpp(_write(tmp_path, "repo.cpp", CPP_SOURCE), tmp_path)
        assert "repo.app.Repo" in _ids(nodes)

    @pytest.mark.skipif(not _CPP_TS_AVAILABLE, reason="requires the 'cpp' extra")
    def test_template_flagged_with_params(self, tmp_path):
        nodes, _ = index_cpp(_write(tmp_path, "repo.cpp", CPP_SOURCE), tmp_path)
        node = _node(nodes, "repo.app.Repo")
        assert node["is_template"] is True
        assert node["template_params"] == "<typename T>"

    @pytest.mark.skipif(not _CPP_TS_AVAILABLE, reason="requires the 'cpp' extra")
    def test_method_and_constructor(self, tmp_path):
        nodes, _ = index_cpp(_write(tmp_path, "repo.cpp", CPP_SOURCE), tmp_path)
        assert _node(nodes, "repo.app.Repo.get")["type"] == "method"
        assert _node(nodes, "repo.app.Repo.Repo")["type"] == "method"

    @pytest.mark.skipif(not _CPP_TS_AVAILABLE, reason="requires the 'cpp' extra")
    def test_extern_c_flagged(self, tmp_path):
        nodes, _ = index_cpp(_write(tmp_path, "repo.cpp", CPP_SOURCE), tmp_path)
        assert _node(nodes, "repo.c_api")["is_extern_c"] is True

    @pytest.mark.skipif(not _CPP_TS_AVAILABLE, reason="requires the 'cpp' extra")
    def test_non_extern_not_flagged(self, tmp_path):
        nodes, _ = index_cpp(_write(tmp_path, "repo.cpp", CPP_SOURCE), tmp_path)
        assert "is_extern_c" not in _node(nodes, "repo.app.Point")

    @pytest.mark.skipif(not _CPP_TS_AVAILABLE, reason="requires the 'cpp' extra")
    def test_hpp_is_a_header(self, tmp_path):
        nodes, _ = index_cpp(_write(tmp_path, "r.hpp", "struct S { int f(); };\n"), tmp_path)
        assert _node(nodes, "r.S")["is_header"] is True

    def test_regex_fallback_template(self):
        nodes, _ = _index_c_regex(CPP_SOURCE, Path("repo.cpp"), "repo")
        assert _node(nodes, "repo.app.Repo")["is_template"] is True

    def test_regex_fallback_namespace(self):
        nodes, _ = _index_c_regex(CPP_SOURCE, Path("repo.cpp"), "repo")
        assert any(n["type"] == "namespace" for n in nodes)

    def test_regex_fallback_extern_c(self):
        nodes, _ = _index_c_regex(CPP_SOURCE, Path("repo.cpp"), "repo")
        assert _node(nodes, "repo.app.c_api")["is_extern_c"] is True


class TestIndexLua:
    def test_local_function_flagged(self, tmp_path):
        nodes, _ = index_lua(_write(tmp_path, "mod.lua", LUA_SOURCE), tmp_path)
        assert _node(nodes, "mod.helper")["is_local"] is True

    def test_global_function_not_local(self, tmp_path):
        nodes, _ = index_lua(_write(tmp_path, "mod.lua", LUA_SOURCE), tmp_path)
        assert _node(nodes, "mod.globalFn")["is_local"] is False

    def test_table_indexed_as_module(self, tmp_path):
        nodes, _ = index_lua(_write(tmp_path, "mod.lua", LUA_SOURCE), tmp_path)
        assert _node(nodes, "mod.M")["type"] == "module"

    def test_table_function_nested_under_table(self, tmp_path):
        nodes, _ = index_lua(_write(tmp_path, "mod.lua", LUA_SOURCE), tmp_path)
        assert "mod.M.create" in _ids(nodes)

    def test_colon_method_nested_and_typed(self, tmp_path):
        nodes, _ = index_lua(_write(tmp_path, "mod.lua", LUA_SOURCE), tmp_path)
        assert _node(nodes, "mod.M.method")["type"] == "method"

    def test_contains_edge_table_to_method(self, tmp_path):
        _, edges = index_lua(_write(tmp_path, "mod.lua", LUA_SOURCE), tmp_path)
        assert ("mod.M", "mod.M.method") in _relations(edges, "contains")

    def test_colon_method_on_unknown_table_creates_it(self, tmp_path):
        nodes, _ = index_lua(_write(tmp_path, "c.lua",
                                    "function Klass:go() end\n"), tmp_path)
        assert "c.Klass" in _ids(nodes)
        assert "c.Klass.go" in _ids(nodes)

    def test_no_tree_sitter_warning(self, tmp_path, capsys):
        index_lua(_write(tmp_path, "mod.lua", LUA_SOURCE), tmp_path)
        captured = capsys.readouterr()
        assert captured.err == ""
        assert captured.out == ""


class TestIndexElixir:
    def test_nested_module_id(self, tmp_path):
        nodes, _ = index_elixir(_write(tmp_path, "router.ex", ELIXIR_SOURCE), tmp_path)
        assert "router.App.Web.Router" in _ids(nodes)

    def test_def_is_public(self, tmp_path):
        nodes, _ = index_elixir(_write(tmp_path, "router.ex", ELIXIR_SOURCE), tmp_path)
        assert _node(nodes, "router.App.Web.Router.index")["is_private"] is False

    def test_defp_is_private(self, tmp_path):
        nodes, _ = index_elixir(_write(tmp_path, "router.ex", ELIXIR_SOURCE), tmp_path)
        assert _node(nodes, "router.App.Web.Router.helper")["is_private"] is True

    def test_defmacro_typed_as_macro(self, tmp_path):
        nodes, _ = index_elixir(_write(tmp_path, "router.ex", ELIXIR_SOURCE), tmp_path)
        assert _node(nodes, "router.App.Web.Router.route")["type"] == "macro"

    def test_defstruct_records_fields(self, tmp_path):
        nodes, _ = index_elixir(_write(tmp_path, "router.ex", ELIXIR_SOURCE), tmp_path)
        node = _node(nodes, "router.App.Web.Router.__struct__")
        assert node["type"] == "struct"
        assert node["fields"] == ["id", "name"]

    @pytest.mark.parametrize("relation,target", [
        ("use", "Phoenix.Router"), ("import", "Plug.Conn"), ("alias", "App.Repo"),
    ])
    def test_directive_edges(self, relation, target, tmp_path):
        _, edges = index_elixir(_write(tmp_path, "router.ex", ELIXIR_SOURCE), tmp_path)
        assert ("router.App.Web.Router", target) in _relations(edges, relation)

    def test_pipelines_are_not_nodes(self, tmp_path):
        source = ("defmodule A do\n  def go(x) do\n    x |> String.trim() |> ok()\n"
                  "  end\nend\n")
        nodes, _ = index_elixir(_write(tmp_path, "a.ex", source), tmp_path)
        labels = {n["label"] for n in nodes}
        assert "trim" not in labels
        assert "ok" not in labels

    def test_no_tree_sitter_warning(self, tmp_path, capsys):
        index_elixir(_write(tmp_path, "router.ex", ELIXIR_SOURCE), tmp_path)
        assert capsys.readouterr().err == ""


class TestIndexPowerShell:
    def test_function_extracted(self, tmp_path):
        nodes, _ = index_powershell(_write(tmp_path, "Mod.ps1", POWERSHELL_SOURCE), tmp_path)
        assert "Mod.Get-User" in _ids(nodes)

    def test_verb_and_noun_split(self, tmp_path):
        nodes, _ = index_powershell(_write(tmp_path, "Mod.ps1", POWERSHELL_SOURCE), tmp_path)
        node = _node(nodes, "Mod.Get-User")
        assert node["verb"] == "Get"
        assert node["noun"] == "User"

    def test_second_verb_noun_pair(self, tmp_path):
        nodes, _ = index_powershell(_write(tmp_path, "Mod.ps1", POWERSHELL_SOURCE), tmp_path)
        assert _node(nodes, "Mod.Set-Config")["verb"] == "Set"

    def test_attribute_recorded(self, tmp_path):
        nodes, _ = index_powershell(_write(tmp_path, "Mod.ps1", POWERSHELL_SOURCE), tmp_path)
        assert "[CmdletBinding]" in _node(nodes, "Mod.Get-User")["attributes"]

    def test_has_params_flag(self, tmp_path):
        nodes, _ = index_powershell(_write(tmp_path, "Mod.ps1", POWERSHELL_SOURCE), tmp_path)
        assert _node(nodes, "Mod.Get-User")["has_params"] is True

    def test_function_without_params_not_flagged(self, tmp_path):
        nodes, _ = index_powershell(_write(tmp_path, "Mod.ps1", POWERSHELL_SOURCE), tmp_path)
        assert "has_params" not in _node(nodes, "Mod.Set-Config")

    def test_class_and_method(self, tmp_path):
        nodes, _ = index_powershell(_write(tmp_path, "Mod.ps1", POWERSHELL_SOURCE), tmp_path)
        assert _node(nodes, "Mod.Config")["type"] == "class"
        assert _node(nodes, "Mod.Config.GetPath")["type"] == "method"

    def test_requires_edge(self, tmp_path):
        _, edges = index_powershell(_write(tmp_path, "Mod.ps1", POWERSHELL_SOURCE), tmp_path)
        assert any(e["relation"] == "requires" for e in edges)

    def test_non_verb_noun_function_has_no_verb(self, tmp_path):
        nodes, _ = index_powershell(_write(tmp_path, "P.ps1", "function Helper { 1 }\n"), tmp_path)
        assert "verb" not in _node(nodes, "P.Helper")

    def test_no_tree_sitter_warning(self, tmp_path, capsys):
        index_powershell(_write(tmp_path, "Mod.ps1", POWERSHELL_SOURCE), tmp_path)
        assert capsys.readouterr().err == ""


class TestThirdBatchWiring:
    @pytest.mark.parametrize("ext", [
        ".c", ".h", ".cpp", ".cc", ".cxx", ".hpp", ".hh", ".hxx",
        ".lua", ".ex", ".exs", ".ps1", ".psm1",
    ])
    def test_extension_registered(self, ext):
        from slurp.indexer import _INDEXED_EXTENSIONS
        assert ext in _INDEXED_EXTENSIONS

    @pytest.mark.parametrize("ext,language", [
        (".c", "C"), (".cpp", "C++"), (".lua", "Lua"),
        (".ex", "Elixir"), (".ps1", "PowerShell"),
    ])
    def test_parser_summary_lists_language(self, ext, language):
        assert any(lang == language for lang, _, _ in parser_summary({ext}))

    @pytest.mark.parametrize("ext", [".lua", ".ex", ".ps1"])
    def test_regex_only_languages_are_not_fallbacks(self, ext):
        """Regex is the design for these, so they must never show as degraded."""
        _, parser, is_fallback = parser_summary({ext})[0]
        assert parser == "regex"
        assert is_fallback is False

    @pytest.mark.parametrize("ext,flag", [
        (".c", "_C_TS_AVAILABLE"), (".cpp", "_CPP_TS_AVAILABLE"),
    ])
    def test_c_family_reports_fallback(self, ext, flag, monkeypatch):
        monkeypatch.setattr(indexer_mod, flag, False)
        _, parser, is_fallback = parser_summary({ext})[0]
        assert parser == "regex fallback"
        assert is_fallback is True

    def test_index_project_picks_up_all_five(self, tmp_path):
        _write(tmp_path, "a.c", C_IMPL_SOURCE)
        _write(tmp_path, "b.cpp", CPP_SOURCE)
        _write(tmp_path, "c.lua", LUA_SOURCE)
        _write(tmp_path, "d.ex", ELIXIR_SOURCE)
        _write(tmp_path, "e.ps1", POWERSHELL_SOURCE)
        graph = index_project(tmp_path)
        files = {n["source_file"] for n in graph["nodes"] if n.get("source_file")}
        assert {"a.c", "b.cpp", "c.lua", "d.ex", "e.ps1"} <= files

    @pytest.mark.parametrize("flag,fn,name,source", [
        ("_C_TS_AVAILABLE", "index_c", "a.c", C_IMPL_SOURCE),
        ("_CPP_TS_AVAILABLE", "index_cpp", "b.cpp", CPP_SOURCE),
    ])
    def test_missing_grammar_is_silent(self, flag, fn, name, source,
                                       tmp_path, monkeypatch, capsys):
        monkeypatch.setattr(indexer_mod, flag, False)
        nodes, _ = getattr(indexer_mod, fn)(_write(tmp_path, name, source), tmp_path)
        captured = capsys.readouterr()
        assert captured.err == ""
        assert len(nodes) > 1


class TestPythonCallEdges:
    """`calls` edges extracted from Python source by _PythonCallVisitor."""

    def _calls(self, tmp_path: Path, source: str) -> set[tuple[str, str]]:
        """Index *source* as mod.py and return its `calls` edges as pairs."""
        f = tmp_path / "mod.py"
        f.write_text(source, encoding="utf-8")
        _, edges = index_python(f, tmp_path)
        return {
            (e["source"], e["target"])
            for e in edges
            if e["relation"] == "calls"
        }

    def _edges(self, tmp_path: Path, source: str) -> list[dict]:
        f = tmp_path / "mod.py"
        f.write_text(source, encoding="utf-8")
        _, edges = index_python(f, tmp_path)
        return edges

    def test_top_level_function_calls_another(self, tmp_path):
        calls = self._calls(tmp_path, "def helper():\n    pass\n\n\ndef main():\n    return helper()\n")
        assert ("mod.main", "mod.helper") in calls

    def test_self_method_call(self, tmp_path):
        source = (
            "class Service:\n"
            "    def run(self):\n"
            "        return self.step()\n\n"
            "    def step(self):\n"
            "        pass\n"
        )
        calls = self._calls(tmp_path, source)
        assert ("mod.Service.run", "mod.Service.step") in calls

    def test_cls_method_call(self, tmp_path):
        source = (
            "class Service:\n"
            "    @classmethod\n"
            "    def build(cls):\n"
            "        return cls.make()\n\n"
            "    @classmethod\n"
            "    def make(cls):\n"
            "        pass\n"
        )
        assert ("mod.Service.build", "mod.Service.make") in self._calls(tmp_path, source)

    def test_constructor_call(self, tmp_path):
        source = "class Gateway:\n    pass\n\n\ndef build():\n    return Gateway()\n"
        assert ("mod.build", "mod.Gateway") in self._calls(tmp_path, source)

    def test_method_calls_module_level_function(self, tmp_path):
        source = (
            "def validate(x):\n"
            "    return True\n\n\n"
            "class Gateway:\n"
            "    def charge(self, card):\n"
            "        return validate(card)\n"
        )
        assert ("mod.Gateway.charge", "mod.validate") in self._calls(tmp_path, source)

    def test_stdlib_call_resolves_to_nothing_at_project_level(self, tmp_path):
        """A stdlib call leaves a pending edge that project indexing drops."""
        source = "import os\n\n\ndef where():\n    return os.getcwd()\n"
        (tmp_path / "mod.py").write_text(source, encoding="utf-8")
        graph = index_project(tmp_path)
        assert [e for e in graph["links"] if e["relation"] == "calls"] == []

    def test_stdlib_call_produces_only_a_pending_edge(self, tmp_path):
        """index_python alone cannot know `os` is external — index_project does."""
        source = "import os\n\n\ndef where():\n    return os.getcwd()\n"
        f = tmp_path / "mod.py"
        f.write_text(source, encoding="utf-8")
        _, edges = index_python(f, tmp_path)
        calls = [e for e in edges if e["relation"] == "calls"]
        assert len(calls) == 1
        assert calls[0]["target"] == "mod.import_os"
        assert calls[0][indexer_mod._PENDING_SYMBOL] == "os.getcwd"

    def test_builtin_call_produces_no_edge(self, tmp_path):
        source = "def size(items):\n    return len(items)\n"
        assert self._calls(tmp_path, source) == set()

    def test_external_object_method_produces_no_edge(self, tmp_path):
        """A method on an object of unknown type must never resolve."""
        source = (
            "def process(client):\n"
            "    return client.fetch()\n"
        )
        assert self._calls(tmp_path, source) == set()

    def test_recursive_function_gets_self_edge(self, tmp_path):
        source = "def walk(n):\n    if n:\n        return walk(n - 1)\n    return 0\n"
        assert ("mod.walk", "mod.walk") in self._calls(tmp_path, source)

    def test_call_inside_comprehension_is_detected(self, tmp_path):
        source = (
            "def transform(x):\n"
            "    return x\n\n\n"
            "def run(items):\n"
            "    return [transform(i) for i in items]\n"
        )
        assert ("mod.run", "mod.transform") in self._calls(tmp_path, source)

    def test_module_without_calls_emits_no_call_edges(self, tmp_path):
        source = "def a():\n    pass\n\n\ndef b():\n    pass\n"
        assert self._calls(tmp_path, source) == set()

    def test_contains_edges_are_unaffected(self, tmp_path):
        source = (
            "def helper():\n"
            "    pass\n\n\n"
            "class Service:\n"
            "    def run(self):\n"
            "        return helper()\n"
        )
        edges = self._edges(tmp_path, source)
        contains = {(e["source"], e["target"]) for e in edges if e["relation"] == "contains"}
        assert contains == {
            ("mod", "mod.helper"),
            ("mod", "mod.Service"),
            ("mod.Service", "mod.Service.run"),
        }

    def test_imports_from_edges_are_unaffected(self, tmp_path):
        source = "import os\nfrom pathlib import Path\n\n\ndef f():\n    pass\n"
        edges = self._edges(tmp_path, source)
        imports = [e for e in edges if e["relation"] == "imports_from"]
        assert len(imports) == 2

    def test_call_edges_only_reference_existing_nodes(self, tmp_path):
        source = (
            "import json\n\n\n"
            "def helper():\n"
            "    pass\n\n\n"
            "class Service:\n"
            "    def run(self):\n"
            "        helper()\n"
            "        return json.dumps(self.data())\n\n"
            "    def data(self):\n"
            "        return {}\n"
        )
        f = tmp_path / "mod.py"
        f.write_text(source, encoding="utf-8")
        nodes, edges = index_python(f, tmp_path)
        ids = {n["id"] for n in nodes}
        for e in edges:
            if e["relation"] == "calls":
                assert e["source"] in ids
                assert e["target"] in ids

    def test_local_variable_type_resolves_method_call(self, tmp_path):
        source = (
            "class Gateway:\n"
            "    def charge(self):\n"
            "        pass\n\n\n"
            "def checkout():\n"
            "    gw = Gateway()\n"
            "    return gw.charge()\n"
        )
        calls = self._calls(tmp_path, source)
        assert ("mod.checkout", "mod.Gateway") in calls
        assert ("mod.checkout", "mod.Gateway.charge") in calls

    def test_variable_bound_to_function_result_is_not_a_type(self, tmp_path):
        """`x = helper()` must not make `x.charge()` resolve to a class method."""
        source = (
            "class Gateway:\n"
            "    def charge(self):\n"
            "        pass\n\n\n"
            "def helper():\n"
            "    pass\n\n\n"
            "def run():\n"
            "    x = helper()\n"
            "    return x.charge()\n"
        )
        calls = self._calls(tmp_path, source)
        assert ("mod.run", "mod.helper") in calls
        assert ("mod.run", "mod.Gateway.charge") not in calls

    def test_rebinding_clears_a_stale_local_type(self, tmp_path):
        source = (
            "class Gateway:\n"
            "    def charge(self):\n"
            "        pass\n\n\n"
            "def run(other):\n"
            "    gw = Gateway()\n"
            "    gw = other\n"
            "    return gw.charge()\n"
        )
        calls = self._calls(tmp_path, source)
        assert ("mod.run", "mod.Gateway") in calls
        assert ("mod.run", "mod.Gateway.charge") not in calls

    def test_inherited_method_resolves_to_defining_class(self, tmp_path):
        source = (
            "class Base:\n"
            "    def emit(self):\n"
            "        pass\n\n\n"
            "class Child(Base):\n"
            "    def run(self):\n"
            "        return self.emit()\n"
        )
        assert ("mod.Child.run", "mod.Base.emit") in self._calls(tmp_path, source)

    def test_override_wins_over_base(self, tmp_path):
        source = (
            "class Base:\n"
            "    def emit(self):\n"
            "        pass\n\n\n"
            "class Child(Base):\n"
            "    def emit(self):\n"
            "        pass\n\n"
            "    def run(self):\n"
            "        return self.emit()\n"
        )
        calls = self._calls(tmp_path, source)
        assert ("mod.Child.run", "mod.Child.emit") in calls
        assert ("mod.Child.run", "mod.Base.emit") not in calls

    def test_bare_name_does_not_resolve_to_a_class_attribute(self, tmp_path):
        """A method never shadows a module function for a bare-name call."""
        source = (
            "def process(x):\n"
            "    return x\n\n\n"
            "class Service:\n"
            "    def process(self, x):\n"
            "        pass\n\n"
            "    def run(self):\n"
            "        return process(1)\n"
        )
        calls = self._calls(tmp_path, source)
        assert ("mod.Service.run", "mod.process") in calls
        assert ("mod.Service.run", "mod.Service.process") not in calls

    def test_nested_function_call_resolves(self, tmp_path):
        source = (
            "def outer():\n"
            "    def inner():\n"
            "        pass\n"
            "    return inner()\n"
        )
        assert ("mod.outer", "mod.outer.inner") in self._calls(tmp_path, source)

    def test_async_function_calls_are_detected(self, tmp_path):
        source = (
            "def helper():\n"
            "    pass\n\n\n"
            "async def run():\n"
            "    return helper()\n"
        )
        assert ("mod.run", "mod.helper") in self._calls(tmp_path, source)

    def test_decorator_call_attributed_to_enclosing_scope(self, tmp_path):
        """A decorator runs where the function is defined, not inside it."""
        source = (
            "def wrap(*a):\n"
            "    return lambda f: f\n\n\n"
            "@wrap()\n"
            "def target():\n"
            "    pass\n"
        )
        calls = self._calls(tmp_path, source)
        assert ("mod", "mod.wrap") in calls
        assert ("mod.target", "mod.wrap") not in calls

    def test_duplicate_calls_emit_one_edge(self, tmp_path):
        source = (
            "def helper():\n"
            "    pass\n\n\n"
            "def run():\n"
            "    helper()\n"
            "    helper()\n"
            "    return helper()\n"
        )
        f = tmp_path / "mod.py"
        f.write_text(source, encoding="utf-8")
        _, edges = index_python(f, tmp_path)
        pairs = [
            (e["source"], e["target"]) for e in edges if e["relation"] == "calls"
        ]
        assert pairs.count(("mod.run", "mod.helper")) == 1

    def test_call_in_nested_argument_is_detected(self, tmp_path):
        source = (
            "def inner():\n"
            "    pass\n\n\n"
            "def outer(x):\n"
            "    pass\n\n\n"
            "def run():\n"
            "    return outer(inner())\n"
        )
        calls = self._calls(tmp_path, source)
        assert ("mod.run", "mod.outer") in calls
        assert ("mod.run", "mod.inner") in calls

    def test_syntax_error_still_returns_empty(self, tmp_path):
        f = tmp_path / "broken.py"
        f.write_text("def (:\n", encoding="utf-8")
        assert index_python(f, tmp_path) == ([], [])


TS_CALL_SAMPLE = """\
function hashToken(raw: string): string { return raw; }
function validateCard(number: string): boolean { return true; }

class PaymentGateway {
  charge(card: string, amount: number) {
    if (!validateCard(card)) return null;
    const token = hashToken(card);
    return this._submit(token, amount);
  }
  private _submit(token: string, amount: number) {}
}

function checkout(cart: any) {
  const gateway = new PaymentGateway();
  return gateway.charge(cart.card, cart.total);
}
"""


class TestTSCallEdges:
    """`calls` edges for TypeScript/JavaScript, both parser branches."""

    def _index(self, tmp_path: Path, source: str, *, tree_sitter: bool,
               monkeypatch, name: str = "payments.ts"):
        monkeypatch.setattr(indexer_mod, "_TREE_SITTER_AVAILABLE", tree_sitter)
        f = tmp_path / name
        f.write_text(source, encoding="utf-8")
        return indexer_mod.index_typescript(f, tmp_path)

    def _calls(self, tmp_path: Path, source: str, *, tree_sitter: bool,
               monkeypatch, name: str = "payments.ts") -> set[tuple[str, str]]:
        _, edges = self._index(
            tmp_path, source, tree_sitter=tree_sitter, monkeypatch=monkeypatch, name=name
        )
        return {
            (e["source"], e["target"]) for e in edges if e["relation"] == "calls"
        }

    # -- the reference sample, on both branches ---------------------------

    @pytest.mark.parametrize("tree_sitter", [True, False], ids=["treesitter", "regex"])
    def test_sample_produces_exactly_the_expected_edges(
        self, tmp_path, monkeypatch, tree_sitter
    ):
        if tree_sitter and not _TREE_SITTER_AVAILABLE:
            pytest.skip("requires the 'ts' extra")
        calls = self._calls(
            tmp_path, TS_CALL_SAMPLE, tree_sitter=tree_sitter, monkeypatch=monkeypatch
        )
        assert calls == {
            ("payments.PaymentGateway.charge", "payments.validateCard"),
            ("payments.PaymentGateway.charge", "payments.hashToken"),
            ("payments.PaymentGateway.charge", "payments.PaymentGateway._submit"),
            ("payments.checkout", "payments.PaymentGateway"),
            ("payments.checkout", "payments.PaymentGateway.charge"),
        }

    # -- per-behaviour, parametrised over both branches -------------------

    @pytest.mark.parametrize("tree_sitter", [True, False], ids=["treesitter", "regex"])
    def test_top_level_function_calls_another(self, tmp_path, monkeypatch, tree_sitter):
        if tree_sitter and not _TREE_SITTER_AVAILABLE:
            pytest.skip("requires the 'ts' extra")
        source = "function helper() { return 1; }\nfunction main() { return helper(); }\n"
        calls = self._calls(tmp_path, source, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        assert ("payments.main", "payments.helper") in calls

    # -- regex body detection (v1.5): both branches must agree -----------

    @pytest.mark.parametrize("tree_sitter", [True, False], ids=["treesitter", "regex"])
    def test_a_multiline_comment_does_not_shift_declarations(
        self, tmp_path, monkeypatch, tree_sitter
    ):
        # Blanking turned the comment's line breaks into spaces, so every
        # declaration below was looked up two lines too low: `draw` took the
        # body of `audit` and both of its calls (two false edges).
        if tree_sitter and not _TREE_SITTER_AVAILABLE:
            pytest.skip("requires the 'ts' extra")
        source = ("/*\n * Shared helpers.\n */\n"
                  "export function render() {\n  return 1;\n}\n"
                  "export function draw() {\n  return 2;\n}\n"
                  "export function audit() {\n  log();\n  return render();\n}\n"
                  "function log() {\n  return 3;\n}\n")
        calls = self._calls(tmp_path, source, tree_sitter=tree_sitter, monkeypatch=monkeypatch,
                            name="shift.ts")
        assert calls == {("shift.audit", "shift.log"), ("shift.audit", "shift.render")}

    @pytest.mark.parametrize("tree_sitter", [True, False], ids=["treesitter", "regex"])
    def test_a_multiline_template_does_not_shift_declarations(
        self, tmp_path, monkeypatch, tree_sitter
    ):
        if tree_sitter and not _TREE_SITTER_AVAILABLE:
            pytest.skip("requires the 'ts' extra")
        source = ("const banner = `one\ntwo\nthree`;\n"
                  "export function render() {\n  return 1;\n}\n"
                  "export function draw() {\n  return 2;\n}\n"
                  "export function audit() {\n  log();\n  return render();\n}\n"
                  "function log() {\n  return 3;\n}\n")
        calls = self._calls(tmp_path, source, tree_sitter=tree_sitter, monkeypatch=monkeypatch,
                            name="shift.ts")
        assert calls == {("shift.audit", "shift.log"), ("shift.audit", "shift.render")}

    @pytest.mark.parametrize("tree_sitter", [True, False], ids=["treesitter", "regex"])
    def test_destructured_parameters_are_not_the_body(self, tmp_path, monkeypatch, tree_sitter):
        # `function Page({ title })` is how a React component is written; the
        # regex took the parameter's `{` for the body and lost every call.
        if tree_sitter and not _TREE_SITTER_AVAILABLE:
            pytest.skip("requires the 'ts' extra")
        source = ("export function Page({ title, items }: Props) {\n"
                  "  return <main>{format(title)}</main>;\n}\n"
                  "export const Row = ({ id }: { id: string }) => (\n"
                  "  <li>{format(id)}</li>\n);\n"
                  "export const Cell = ({ v }) => format(v);\n"
                  "function format(x) { return String(x); }\n")
        calls = self._calls(tmp_path, source, tree_sitter=tree_sitter, monkeypatch=monkeypatch,
                            name="page.tsx")
        assert calls == {("page.Page", "page.format"), ("page.Row", "page.format"),
                         ("page.Cell", "page.format")}

    @pytest.mark.parametrize("tree_sitter", [True, False], ids=["treesitter", "regex"])
    def test_an_expression_body_without_semicolons_stops_at_its_line(
        self, tmp_path, monkeypatch, tree_sitter
    ):
        # No-semicolon style: the concise body of `a` must not run into `b`.
        if tree_sitter and not _TREE_SITTER_AVAILABLE:
            pytest.skip("requires the 'ts' extra")
        source = ("export const a = (x) => wrap(x)\n"
                  "export function b() {\n  return unwrap(1)\n}\n"
                  "function wrap(x) { return x }\nfunction unwrap(x) { return x }\n")
        calls = self._calls(tmp_path, source, tree_sitter=tree_sitter, monkeypatch=monkeypatch,
                            name="nosemi.ts")
        assert calls == {("nosemi.a", "nosemi.wrap"), ("nosemi.b", "nosemi.unwrap")}

    @pytest.mark.parametrize("tree_sitter", [True, False], ids=["treesitter", "regex"])
    def test_a_name_declared_twice_in_a_file_is_never_a_call_target(
        self, tmp_path, monkeypatch, tree_sitter
    ):
        # The regex branch emits nested arrow consts at file level, so two
        # `const helper` in two functions became one node, and `b` "called"
        # the copy inside `a` (PrismaStats: getGolesFavor). Ambiguity: silence.
        if tree_sitter and not _TREE_SITTER_AVAILABLE:
            pytest.skip("requires the 'ts' extra")
        source = ("export function a() {\n  const helper = (x) => x;\n  return helper(1);\n}\n"
                  "export function b() {\n  const helper = (y) => y * 2;\n  return helper(2);\n}\n")
        calls = self._calls(tmp_path, source, tree_sitter=tree_sitter, monkeypatch=monkeypatch,
                            name="twice.ts")
        # tree-sitter nests each copy (a.helper, b.helper); the regex had one merged
        # file-level node, so whichever copy it stands for, one edge was false.
        assert not {edge for edge in calls if edge[1] == "twice.helper"}

    @pytest.mark.parametrize("tree_sitter", [True, False], ids=["treesitter", "regex"])
    def test_this_method_call(self, tmp_path, monkeypatch, tree_sitter):
        if tree_sitter and not _TREE_SITTER_AVAILABLE:
            pytest.skip("requires the 'ts' extra")
        source = "class S {\n  run() { return this.step(); }\n  step() {}\n}\n"
        calls = self._calls(tmp_path, source, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        assert ("payments.S.run", "payments.S.step") in calls

    @pytest.mark.parametrize("tree_sitter", [True, False], ids=["treesitter", "regex"])
    def test_new_class_is_a_constructor_call(self, tmp_path, monkeypatch, tree_sitter):
        if tree_sitter and not _TREE_SITTER_AVAILABLE:
            pytest.skip("requires the 'ts' extra")
        source = "class Gw {}\nfunction build() { return new Gw(); }\n"
        calls = self._calls(tmp_path, source, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        assert ("payments.build", "payments.Gw") in calls

    @pytest.mark.parametrize("tree_sitter", [True, False], ids=["treesitter", "regex"])
    def test_external_api_produces_no_edge(self, tmp_path, monkeypatch, tree_sitter):
        if tree_sitter and not _TREE_SITTER_AVAILABLE:
            pytest.skip("requires the 'ts' extra")
        source = "function noisy() {\n  console.log('x');\n  return Math.random();\n}\n"
        calls = self._calls(tmp_path, source, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        assert calls == set()

    @pytest.mark.parametrize("tree_sitter", [True, False], ids=["treesitter", "regex"])
    def test_method_on_unknown_object_produces_no_edge(
        self, tmp_path, monkeypatch, tree_sitter
    ):
        if tree_sitter and not _TREE_SITTER_AVAILABLE:
            pytest.skip("requires the 'ts' extra")
        source = (
            "class Gw {\n  charge() {}\n}\n"
            "function report(repo: any) { return repo.charge(); }\n"
        )
        calls = self._calls(tmp_path, source, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        assert ("payments.report", "payments.Gw.charge") not in calls

    @pytest.mark.parametrize("tree_sitter", [True, False], ids=["treesitter", "regex"])
    def test_module_without_calls_emits_none(self, tmp_path, monkeypatch, tree_sitter):
        if tree_sitter and not _TREE_SITTER_AVAILABLE:
            pytest.skip("requires the 'ts' extra")
        source = "function a() {}\nfunction b() {}\n"
        calls = self._calls(tmp_path, source, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        assert calls == set()

    @pytest.mark.parametrize("tree_sitter", [True, False], ids=["treesitter", "regex"])
    def test_contains_edges_are_unaffected(self, tmp_path, monkeypatch, tree_sitter):
        if tree_sitter and not _TREE_SITTER_AVAILABLE:
            pytest.skip("requires the 'ts' extra")
        _, edges = self._index(
            tmp_path, TS_CALL_SAMPLE, tree_sitter=tree_sitter, monkeypatch=monkeypatch
        )
        contains = {(e["source"], e["target"]) for e in edges if e["relation"] == "contains"}
        assert contains == {
            ("payments", "payments.hashToken"),
            ("payments", "payments.validateCard"),
            ("payments", "payments.PaymentGateway"),
            ("payments.PaymentGateway", "payments.PaymentGateway.charge"),
            ("payments.PaymentGateway", "payments.PaymentGateway._submit"),
            ("payments", "payments.checkout"),
        }

    @pytest.mark.parametrize("tree_sitter", [True, False], ids=["treesitter", "regex"])
    def test_imports_from_edges_are_unaffected(self, tmp_path, monkeypatch, tree_sitter):
        if tree_sitter and not _TREE_SITTER_AVAILABLE:
            pytest.skip("requires the 'ts' extra")
        source = "import { createClient } from '@supabase/supabase-js';\nfunction f() {}\n"
        _, edges = self._index(
            tmp_path, source, tree_sitter=tree_sitter, monkeypatch=monkeypatch
        )
        assert sum(1 for e in edges if e["relation"] == "imports_from") == 1

    @pytest.mark.parametrize("tree_sitter", [True, False], ids=["treesitter", "regex"])
    def test_call_edges_only_reference_existing_nodes(
        self, tmp_path, monkeypatch, tree_sitter
    ):
        if tree_sitter and not _TREE_SITTER_AVAILABLE:
            pytest.skip("requires the 'ts' extra")
        nodes, edges = self._index(
            tmp_path, TS_CALL_SAMPLE, tree_sitter=tree_sitter, monkeypatch=monkeypatch
        )
        ids = {n["id"] for n in nodes}
        for e in edges:
            if e["relation"] == "calls":
                assert e["source"] in ids and e["target"] in ids

    @pytest.mark.parametrize("tree_sitter", [True, False], ids=["treesitter", "regex"])
    def test_string_and_comment_contents_do_not_produce_edges(
        self, tmp_path, monkeypatch, tree_sitter
    ):
        if tree_sitter and not _TREE_SITTER_AVAILABLE:
            pytest.skip("requires the 'ts' extra")
        source = (
            "function helper() {}\n"
            "function main() {\n"
            "  // helper()\n"
            "  const s = 'helper()';\n"
            "  return s;\n"
            "}\n"
        )
        calls = self._calls(tmp_path, source, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        assert ("payments.main", "payments.helper") not in calls

    @pytest.mark.parametrize("tree_sitter", [True, False], ids=["treesitter", "regex"])
    def test_duplicate_calls_emit_one_edge(self, tmp_path, monkeypatch, tree_sitter):
        if tree_sitter and not _TREE_SITTER_AVAILABLE:
            pytest.skip("requires the 'ts' extra")
        source = (
            "function helper() {}\n"
            "function main() { helper(); helper(); return helper(); }\n"
        )
        _, edges = self._index(
            tmp_path, source, tree_sitter=tree_sitter, monkeypatch=monkeypatch
        )
        pairs = [(e["source"], e["target"]) for e in edges if e["relation"] == "calls"]
        assert pairs.count(("payments.main", "payments.helper")) == 1

    @pytest.mark.parametrize("tree_sitter", [True, False], ids=["treesitter", "regex"])
    def test_local_variable_from_new_resolves_method(
        self, tmp_path, monkeypatch, tree_sitter
    ):
        if tree_sitter and not _TREE_SITTER_AVAILABLE:
            pytest.skip("requires the 'ts' extra")
        source = (
            "class Gw {\n  charge() {}\n}\n"
            "function run() {\n  const gw = new Gw();\n  return gw.charge();\n}\n"
        )
        calls = self._calls(tmp_path, source, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        assert ("payments.run", "payments.Gw.charge") in calls

    @pytest.mark.parametrize("tree_sitter", [True, False], ids=["treesitter", "regex"])
    def test_jsx_file_is_handled(self, tmp_path, monkeypatch, tree_sitter):
        if tree_sitter and not _TREE_SITTER_AVAILABLE:
            pytest.skip("requires the 'ts' extra")
        source = "function helper() {}\nfunction main() { return helper(); }\n"
        calls = self._calls(
            tmp_path, source, tree_sitter=tree_sitter, monkeypatch=monkeypatch, name="app.jsx"
        )
        assert ("app.main", "app.helper") in calls

    # -- tree-sitter only -------------------------------------------------

    @pytest.mark.skipif(not _TREE_SITTER_AVAILABLE, reason="requires the 'ts' extra")
    def test_inherited_method_resolves_to_base_class(self, tmp_path, monkeypatch):
        source = (
            "class Base {\n  log(m: string) {}\n}\n"
            "class Child extends Base {\n  run() { return this.log('x'); }\n}\n"
        )
        calls = self._calls(tmp_path, source, tree_sitter=True, monkeypatch=monkeypatch)
        assert ("payments.Child.run", "payments.Base.log") in calls

    @pytest.mark.skipif(not _TREE_SITTER_AVAILABLE, reason="requires the 'ts' extra")
    def test_arrow_const_body_is_its_own_caller(self, tmp_path, monkeypatch):
        source = "class Gw {}\nconst build = () => new Gw();\n"
        calls = self._calls(tmp_path, source, tree_sitter=True, monkeypatch=monkeypatch)
        assert ("payments.build", "payments.Gw") in calls

    @pytest.mark.skipif(not _TREE_SITTER_AVAILABLE, reason="requires the 'ts' extra")
    def test_abstract_signature_does_not_capture_next_body(self, tmp_path, monkeypatch):
        """An abstract member must not be credited with the following method's calls."""
        source = (
            "function helper() {}\n"
            "abstract class Base {\n  abstract load(id: string): unknown;\n}\n"
            "class Impl extends Base {\n  load(id: string) { return helper(); }\n}\n"
        )
        calls = self._calls(tmp_path, source, tree_sitter=True, monkeypatch=monkeypatch)
        assert ("payments.Impl.load", "payments.helper") in calls
        assert ("payments.Base.load", "payments.helper") not in calls


class TestCrossFileCallResolution:
    """`calls` edges resolved across modules by index_project."""

    def _project(self, tmp_path: Path, files: dict[str, str]) -> dict:
        for name, source in files.items():
            path = tmp_path / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(source, encoding="utf-8")
        return index_project(tmp_path)

    def _calls(self, graph: dict) -> set[tuple[str, str]]:
        return {
            (e["source"], e["target"])
            for e in graph["links"]
            if e["relation"] == "calls"
        }

    def test_cross_file_call_resolves(self, tmp_path):
        graph = self._project(tmp_path, {
            "helpers.py": "def helper():\n    return 1\n",
            "app.py": "from helpers import helper\n\n\ndef run():\n    return helper()\n",
        })
        assert ("app.run", "helpers.helper") in self._calls(graph)

    def test_import_alias_resolves(self, tmp_path):
        graph = self._project(tmp_path, {
            "helpers.py": "def helper():\n    return 1\n",
            "app.py": "from helpers import helper as h\n\n\ndef run():\n    return h()\n",
        })
        assert ("app.run", "helpers.helper") in self._calls(graph)

    def test_module_alias_attribute_call_resolves(self, tmp_path):
        graph = self._project(tmp_path, {
            "helpers.py": "def helper():\n    return 1\n",
            "app.py": "import helpers as hp\n\n\ndef run():\n    return hp.helper()\n",
        })
        assert ("app.run", "helpers.helper") in self._calls(graph)

    def test_class_import_resolves(self, tmp_path):
        graph = self._project(tmp_path, {
            "models.py": "class Gateway:\n    pass\n",
            "app.py": "from models import Gateway\n\n\ndef build():\n    return Gateway()\n",
        })
        assert ("app.build", "models.Gateway") in self._calls(graph)

    def test_lazy_import_inside_function_resolves(self, tmp_path):
        """The import node nests under the function, not the module."""
        graph = self._project(tmp_path, {
            "helpers.py": "def helper():\n    return 1\n",
            "app.py": "def run():\n    from helpers import helper\n    return helper()\n",
        })
        assert ("app.run", "helpers.helper") in self._calls(graph)

    def test_short_name_collision_does_not_resolve_wrongly(self, tmp_path):
        """Two modules define `run`; each import must land on its own module."""
        graph = self._project(tmp_path, {
            "alpha.py": "def run():\n    return 'a'\n",
            "beta.py": "def run():\n    return 'b'\n",
            "app.py": (
                "from alpha import run as run_a\n"
                "from beta import run as run_b\n\n\n"
                "def main():\n    return run_a() + run_b()\n"
            ),
        })
        calls = self._calls(graph)
        assert ("app.main", "alpha.run") in calls
        assert ("app.main", "beta.run") in calls

    def test_external_import_produces_no_edge(self, tmp_path):
        graph = self._project(tmp_path, {
            "app.py": "import os\n\n\ndef where():\n    return os.getcwd()\n",
        })
        assert self._calls(graph) == set()

    def test_stdlib_name_shadowing_a_project_class_is_not_resolved(self, tmp_path):
        """`from pathlib import Path` must not bind to a local class named Path."""
        graph = self._project(tmp_path, {
            "models.py": "class Path:\n    pass\n",
            "app.py": "from pathlib import Path\n\n\ndef run():\n    return Path('.')\n",
        })
        assert ("app.run", "models.Path") not in self._calls(graph)

    def test_unknown_symbol_does_not_raise_and_emits_nothing(self, tmp_path):
        graph = self._project(tmp_path, {
            "app.py": (
                "from nowhere import missing\n\n\n"
                "def run():\n    return missing()\n"
            ),
        })
        assert self._calls(graph) == set()

    def test_no_duplicate_when_direct_edge_already_exists(self, tmp_path):
        """A local definition wins; the import must not add a second edge."""
        graph = self._project(tmp_path, {
            "helpers.py": "def helper():\n    return 1\n",
            "app.py": (
                "from helpers import helper\n\n\n"
                "def helper():\n    return 2\n\n\n"
                "def run():\n    return helper()\n"
            ),
        })
        pairs = [
            (e["source"], e["target"])
            for e in graph["links"]
            if e["relation"] == "calls"
        ]
        assert pairs.count(("app.run", "app.helper")) == 1
        assert ("app.run", "helpers.helper") not in pairs

    def test_repeated_cross_file_call_emits_one_edge(self, tmp_path):
        graph = self._project(tmp_path, {
            "helpers.py": "def helper():\n    return 1\n",
            "app.py": (
                "from helpers import helper\n\n\n"
                "def run():\n    helper()\n    helper()\n    return helper()\n"
            ),
        })
        pairs = [
            (e["source"], e["target"])
            for e in graph["links"]
            if e["relation"] == "calls"
        ]
        assert pairs.count(("app.run", "helpers.helper")) == 1

    def test_imports_from_edges_are_unchanged(self, tmp_path):
        graph = self._project(tmp_path, {
            "helpers.py": "def helper():\n    return 1\n",
            "app.py": "from helpers import helper\n\n\ndef run():\n    return helper()\n",
        })
        imports = [e for e in graph["links"] if e["relation"] == "imports_from"]
        assert len(imports) == 1
        assert imports[0]["source"] == "app"
        assert imports[0]["target"] == "app.import_helpers_helper"

    def test_contains_edges_are_unchanged(self, tmp_path):
        graph = self._project(tmp_path, {
            "helpers.py": "def helper():\n    return 1\n",
            "app.py": "from helpers import helper\n\n\ndef run():\n    return helper()\n",
        })
        contains = {
            (e["source"], e["target"])
            for e in graph["links"]
            if e["relation"] == "contains"
        }
        assert ("helpers", "helpers.helper") in contains
        assert ("app", "app.run") in contains

    def test_no_calls_edge_points_at_an_import_node(self, tmp_path):
        """Every pending edge is either resolved or dropped."""
        graph = self._project(tmp_path, {
            "helpers.py": "def helper():\n    return 1\n",
            "app.py": (
                "import os\n"
                "from helpers import helper\n\n\n"
                "def run():\n    os.getcwd()\n    return helper()\n"
            ),
        })
        import_ids = {n["id"] for n in graph["nodes"] if n["type"] == "import"}
        for e in graph["links"]:
            if e["relation"] == "calls":
                assert e["target"] not in import_ids

    def test_private_pending_key_never_survives(self, tmp_path):
        graph = self._project(tmp_path, {
            "helpers.py": "def helper():\n    return 1\n",
            "app.py": "from helpers import helper\n\n\ndef run():\n    return helper()\n",
        })
        for e in graph["links"]:
            assert not any(k.startswith("_") for k in e)

    def test_all_call_endpoints_exist(self, tmp_path):
        graph = self._project(tmp_path, {
            "helpers.py": "def helper():\n    return 1\n",
            "app.py": (
                "import json\n"
                "from helpers import helper\n\n\n"
                "def run():\n    return json.dumps(helper())\n"
            ),
        })
        ids = {n["id"] for n in graph["nodes"]}
        for e in graph["links"]:
            assert e["source"] in ids and e["target"] in ids

    def test_cross_file_calls_increase_on_the_slurp_project(self):
        """The real measure: cross-file edges exist where none did before."""
        graph = index_project(_SLURP_PACKAGE)
        source_file = {n["id"]: n.get("source_file") for n in graph["nodes"]}
        cross = [
            e for e in graph["links"]
            if e["relation"] == "calls"
            and source_file.get(e["source"]) != source_file.get(e["target"])
        ]
        assert len(cross) > 50

    def test_select_subgraph_has_cross_module_callers(self):
        graph = index_project(_SLURP_PACKAGE)
        callers = {
            e["source"] for e in graph["links"]
            if e["relation"] == "calls" and e["target"] == "budget.build_context"
        }
        assert "cli._run_query" in callers  # the body of `slurp QUERY` since v1.3
        assert "mcp._tool_query" in callers  # the slurp_query handler since v1.3


class TestGlobalSymbolIndex:
    """_build_global_symbol_index / _resolve_imported_symbol."""

    def test_indexes_every_suffix(self):
        nodes = [{"id": "pkg.mod.func", "type": "function"}]
        index = indexer_mod._build_global_symbol_index(nodes)
        assert index["func"] == "pkg.mod.func"
        assert index["mod.func"] == "pkg.mod.func"
        assert index["pkg.mod.func"] == "pkg.mod.func"

    def test_ambiguous_short_name_is_dropped(self):
        nodes = [
            {"id": "a.run", "type": "function"},
            {"id": "b.run", "type": "function"},
        ]
        index = indexer_mod._build_global_symbol_index(nodes)
        assert "run" not in index
        assert index["a.run"] == "a.run"
        assert index["b.run"] == "b.run"

    def test_type_filter_disambiguates(self):
        """`audit` names both a module and a CLI command; modules alone are unique."""
        nodes = [
            {"id": "audit", "type": "module"},
            {"id": "cli.audit", "type": "function"},
        ]
        assert "audit" not in indexer_mod._build_global_symbol_index(nodes)
        assert indexer_mod._build_module_index(nodes)["audit"] == "audit"

    def test_resolve_requires_the_module_to_exist(self):
        nodes = [{"id": "models.Path", "type": "class"}]
        kinds = {n["id"]: n["type"] for n in nodes}
        index = indexer_mod._build_module_index(nodes)
        assert indexer_mod._resolve_imported_symbol("pathlib.Path", index, kinds) is None

    def test_resolve_finds_the_symbol_in_its_module(self):
        nodes = [
            {"id": "budget", "type": "module"},
            {"id": "budget.select_subgraph", "type": "function"},
        ]
        kinds = {n["id"]: n["type"] for n in nodes}
        index = indexer_mod._build_module_index(nodes)
        assert indexer_mod._resolve_imported_symbol(
            "slurp.budget.select_subgraph", index, kinds
        ) == "budget.select_subgraph"

    def test_bare_symbol_without_module_does_not_resolve(self):
        nodes = [{"id": "budget", "type": "module"}]
        kinds = {n["id"]: n["type"] for n in nodes}
        index = indexer_mod._build_module_index(nodes)
        assert indexer_mod._resolve_imported_symbol("helper", index, kinds) is None


class TestTSCrossFileCallResolution:
    """`calls` edges resolved across TypeScript modules by index_project."""

    def _project(self, tmp_path: Path, files: dict[str, str], *,
                 tree_sitter: bool, monkeypatch) -> dict:
        monkeypatch.setattr(indexer_mod, "_TREE_SITTER_AVAILABLE", tree_sitter)
        for name, source in files.items():
            path = tmp_path / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(source, encoding="utf-8")
        return index_project(tmp_path)

    def _calls(self, graph: dict) -> set[tuple[str, str]]:
        return {
            (e["source"], e["target"])
            for e in graph["links"] if e["relation"] == "calls"
        }

    BOTH = pytest.mark.parametrize(
        "tree_sitter", [True, False], ids=["treesitter", "regex"]
    )

    def _skip_if_needed(self, tree_sitter):
        if tree_sitter and not _TREE_SITTER_AVAILABLE:
            pytest.skip("requires the 'ts' extra")

    @BOTH
    def test_named_import_resolves(self, tmp_path, monkeypatch, tree_sitter):
        self._skip_if_needed(tree_sitter)
        graph = self._project(tmp_path, {
            "lib/admin.ts": "export function createAdminClient() { return {}; }\n",
            "actions.ts": (
                "import { createAdminClient } from './lib/admin';\n"
                "export function load() { return createAdminClient(); }\n"
            ),
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        assert ("actions.load", "lib.admin.createAdminClient") in self._calls(graph)

    @BOTH
    def test_multiple_named_imports_in_one_statement(self, tmp_path, monkeypatch,
                                                     tree_sitter):
        self._skip_if_needed(tree_sitter)
        graph = self._project(tmp_path, {
            "lib/admin.ts": (
                "export function createAdminClient() { return {}; }\n"
                "export function requireAdmin() { return true; }\n"
            ),
            "actions.ts": (
                "import { createAdminClient, requireAdmin } from './lib/admin';\n"
                "export function load() {\n"
                "  requireAdmin();\n"
                "  return createAdminClient();\n"
                "}\n"
            ),
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        calls = self._calls(graph)
        assert ("actions.load", "lib.admin.createAdminClient") in calls
        assert ("actions.load", "lib.admin.requireAdmin") in calls

    @BOTH
    def test_namespace_import_resolves(self, tmp_path, monkeypatch, tree_sitter):
        self._skip_if_needed(tree_sitter)
        graph = self._project(tmp_path, {
            "lib/database.ts": "export function createClient() { return {}; }\n",
            "actions.ts": (
                "import * as db from './lib/database';\n"
                "export function load() { return db.createClient(); }\n"
            ),
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        assert ("actions.load", "lib.database.createClient") in self._calls(graph)

    @BOTH
    def test_aliased_named_import_resolves_to_the_exported_name(
        self, tmp_path, monkeypatch, tree_sitter
    ):
        self._skip_if_needed(tree_sitter)
        graph = self._project(tmp_path, {
            "lib/admin.ts": "export function createAdminClient() { return {}; }\n",
            "actions.ts": (
                "import { createAdminClient as mk } from './lib/admin';\n"
                "export function load() { return mk(); }\n"
            ),
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        assert ("actions.load", "lib.admin.createAdminClient") in self._calls(graph)

    @BOTH
    def test_type_only_import_is_ignored(self, tmp_path, monkeypatch, tree_sitter):
        self._skip_if_needed(tree_sitter)
        graph = self._project(tmp_path, {
            "lib/types.ts": "export function User() { return {}; }\n",
            "actions.ts": (
                "import type { User } from './lib/types';\n"
                "export function load() { return User(); }\n"
            ),
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        assert ("actions.load", "lib.types.User") not in self._calls(graph)

    @BOTH
    def test_external_package_produces_no_edge(self, tmp_path, monkeypatch,
                                               tree_sitter):
        self._skip_if_needed(tree_sitter)
        graph = self._project(tmp_path, {
            "actions.ts": (
                "import { useState } from 'react';\n"
                "export function load() { return useState(); }\n"
            ),
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        assert self._calls(graph) == set()

    @BOTH
    def test_external_package_shadowing_a_local_name_is_not_resolved(
        self, tmp_path, monkeypatch, tree_sitter
    ):
        """A node_modules import must not bind to a same-named local file."""
        self._skip_if_needed(tree_sitter)
        graph = self._project(tmp_path, {
            "react.ts": "export function useState() { return null; }\n",
            "actions.ts": (
                "import { useState } from 'react';\n"
                "export function load() { return useState(); }\n"
            ),
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        assert ("actions.load", "react.useState") not in self._calls(graph)

    @BOTH
    def test_name_collision_resolves_per_module(self, tmp_path, monkeypatch,
                                                tree_sitter):
        self._skip_if_needed(tree_sitter)
        graph = self._project(tmp_path, {
            "lib/alpha.ts": "export function run() { return 'a'; }\n",
            "lib/beta.ts": "export function run() { return 'b'; }\n",
            "actions.ts": (
                "import { run as runA } from './lib/alpha';\n"
                "export function load() { return runA(); }\n"
            ),
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        calls = self._calls(graph)
        assert ("actions.load", "lib.alpha.run") in calls
        assert ("actions.load", "lib.beta.run") not in calls

    @BOTH
    def test_no_duplicate_edge(self, tmp_path, monkeypatch, tree_sitter):
        self._skip_if_needed(tree_sitter)
        graph = self._project(tmp_path, {
            "lib/admin.ts": "export function createAdminClient() { return {}; }\n",
            "actions.ts": (
                "import { createAdminClient } from './lib/admin';\n"
                "export function load() {\n"
                "  createAdminClient();\n"
                "  return createAdminClient();\n"
                "}\n"
            ),
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        pairs = [
            (e["source"], e["target"])
            for e in graph["links"] if e["relation"] == "calls"
        ]
        assert pairs.count(("actions.load", "lib.admin.createAdminClient")) == 1

    @BOTH
    def test_local_definition_wins_over_import(self, tmp_path, monkeypatch,
                                               tree_sitter):
        self._skip_if_needed(tree_sitter)
        graph = self._project(tmp_path, {
            "lib/admin.ts": "export function helper() { return 1; }\n",
            "actions.ts": (
                "import { helper } from './lib/admin';\n"
                "function helper() { return 2; }\n"
                "export function load() { return helper(); }\n"
            ),
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        calls = self._calls(graph)
        assert ("actions.load", "actions.helper") in calls
        assert ("actions.load", "lib.admin.helper") not in calls

    @BOTH
    def test_parent_relative_import_resolves(self, tmp_path, monkeypatch,
                                             tree_sitter):
        self._skip_if_needed(tree_sitter)
        graph = self._project(tmp_path, {
            "lib/admin.ts": "export function createAdminClient() { return {}; }\n",
            "app/actions.ts": (
                "import { createAdminClient } from '../lib/admin';\n"
                "export function load() { return createAdminClient(); }\n"
            ),
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        assert ("app.actions.load", "lib.admin.createAdminClient") in self._calls(graph)

    @BOTH
    def test_at_alias_import_resolves(self, tmp_path, monkeypatch, tree_sitter):
        """`@/lib/x` is the conventional project-root alias in Next.js apps."""
        self._skip_if_needed(tree_sitter)
        graph = self._project(tmp_path, {
            "lib/admin.ts": "export function createAdminClient() { return {}; }\n",
            "app/actions.ts": (
                "import { createAdminClient } from '@/lib/admin';\n"
                "export function load() { return createAdminClient(); }\n"
            ),
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        assert ("app.actions.load", "lib.admin.createAdminClient") in self._calls(graph)

    @BOTH
    def test_hyphenated_module_resolves(self, tmp_path, monkeypatch, tree_sitter):
        """`admin-actions.ts` becomes `admin_actions` in node ids."""
        self._skip_if_needed(tree_sitter)
        graph = self._project(tmp_path, {
            "lib/admin-actions.ts": "export function recalc() { return 1; }\n",
            "actions.ts": (
                "import { recalc } from './lib/admin-actions';\n"
                "export function load() { return recalc(); }\n"
            ),
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        assert ("actions.load", "lib.admin_actions.recalc") in self._calls(graph)

    @BOTH
    def test_no_calls_edge_points_at_an_import_node(self, tmp_path, monkeypatch,
                                                   tree_sitter):
        self._skip_if_needed(tree_sitter)
        graph = self._project(tmp_path, {
            "lib/admin.ts": "export function createAdminClient() { return {}; }\n",
            "actions.ts": (
                "import { useState } from 'react';\n"
                "import { createAdminClient } from './lib/admin';\n"
                "export function load() {\n"
                "  useState();\n"
                "  return createAdminClient();\n"
                "}\n"
            ),
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        import_ids = {n["id"] for n in graph["nodes"] if n["type"] == "import"}
        for e in graph["links"]:
            if e["relation"] == "calls":
                assert e["target"] not in import_ids

    @BOTH
    def test_private_keys_never_survive(self, tmp_path, monkeypatch, tree_sitter):
        self._skip_if_needed(tree_sitter)
        graph = self._project(tmp_path, {
            "lib/admin.ts": "export function createAdminClient() { return {}; }\n",
            "actions.ts": (
                "import { createAdminClient } from './lib/admin';\n"
                "export function load() { return createAdminClient(); }\n"
            ),
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        for e in graph["links"]:
            assert not any(k.startswith("_pending") for k in e)

    @BOTH
    def test_imports_from_edges_unchanged(self, tmp_path, monkeypatch, tree_sitter):
        self._skip_if_needed(tree_sitter)
        graph = self._project(tmp_path, {
            "lib/admin.ts": "export function createAdminClient() { return {}; }\n",
            "actions.ts": (
                "import { createAdminClient } from './lib/admin';\n"
                "export function load() { return createAdminClient(); }\n"
            ),
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        imports = [e for e in graph["links"] if e["relation"] == "imports_from"]
        assert len(imports) == 1
        assert imports[0]["source"] == "actions"

    @pytest.mark.skipif(not _TREE_SITTER_AVAILABLE, reason="requires the 'ts' extra")
    def test_import_node_records_symbol_metadata(self, tmp_path, monkeypatch):
        # The metadata lives on the per-file parse, where the resolvers read it;
        # the assembled graph drops it (see TestNoPrivateAttributesInOutput).
        self._project(tmp_path, {
            "lib/admin.ts": "export function createAdminClient() { return {}; }\n",
            "actions.ts": (
                "import { createAdminClient, requireAdmin } from './lib/admin';\n"
                "export function load() { return createAdminClient(); }\n"
            ),
        }, tree_sitter=True, monkeypatch=monkeypatch)
        nodes, _ = indexer_mod.index_typescript(tmp_path / "actions.ts", tmp_path)
        node = next(n for n in nodes if n["type"] == "import")
        assert node[indexer_mod._TS_IMPORTED_SYMBOLS] == [
            "createAdminClient", "requireAdmin"
        ]
        assert node[indexer_mod._TS_IMPORT_KIND] == "named"
        assert node[indexer_mod._TS_SOURCE_MODULE] == "lib.admin"


class TestTSComponentWrappers:
    """v1.5 (#87, W2): a component wrapped in React.memo / forwardRef is a node.

    Until v1.4 `const Button = React.forwardRef(...)` was no node at all (only
    arrow and function values are), so the most used components of a shadcn/ui
    project (Button, Input, Label) had nothing a usage could point at.
    """

    BOTH = pytest.mark.parametrize("tree_sitter", [True, False], ids=["treesitter", "regex"])

    def _index(self, tmp_path, source, *, tree_sitter, monkeypatch, name="button.tsx"):
        if tree_sitter and not _TREE_SITTER_AVAILABLE:
            pytest.skip("requires the 'ts' extra")
        monkeypatch.setattr(indexer_mod, "_TREE_SITTER_AVAILABLE", tree_sitter)
        f = tmp_path / name
        f.write_text(source, encoding="utf-8")
        nodes, edges = indexer_mod.index_typescript(f, tmp_path)
        return ({n["id"]: n for n in nodes},
                {(e["source"], e["target"], e["relation"]) for e in edges})

    @BOTH
    def test_react_forward_ref_is_a_component_node(self, tmp_path, monkeypatch, tree_sitter):
        source = ('import * as React from "react";\n'
                  'function cn(...xs) { return xs.join(" "); }\n'
                  "const Button = React.forwardRef<HTMLButtonElement, Props>(\n"
                  "  ({ className, ...props }, ref) => {\n"
                  "    return <button className={cn(className)} ref={ref} {...props} />;\n"
                  "  }\n);\n"
                  "export { Button };\n")
        nodes, edges = self._index(tmp_path, source, tree_sitter=tree_sitter,
                                   monkeypatch=monkeypatch)
        assert nodes["button.Button"]["type"] == "function"
        assert nodes["button.Button"]["source_location"] == "L3"
        assert ("button", "button.Button", "contains") in edges
        # The wrapped function is the component's body: its calls are Button's.
        assert ("button.Button", "button.cn", "calls") in edges

    @BOTH
    def test_named_memo_and_nested_wrappers_are_nodes(self, tmp_path, monkeypatch, tree_sitter):
        source = ('import { memo, forwardRef } from "react";\n'
                  "function track(x) { return x; }\n"
                  "export const Card = memo(function Card(props) {\n"
                  "  return track(props);\n});\n"
                  "export const Field = memo(forwardRef((props, ref) => {\n"
                  "  return track(ref);\n}));\n")
        nodes, edges = self._index(tmp_path, source, tree_sitter=tree_sitter,
                                   monkeypatch=monkeypatch, name="card.tsx")
        assert nodes["card.Card"]["type"] == "function"
        assert nodes["card.Field"]["type"] == "function"
        assert ("card.Card", "card.track", "calls") in edges
        assert ("card.Field", "card.track", "calls") in edges

    @BOTH
    def test_a_memo_that_is_not_reacts_makes_no_node(self, tmp_path, monkeypatch, tree_sitter):
        # hono ships its own memo; only React's is known to return the component.
        source = ('import { memo } from "./jsx";\n'
                  "export const Card = memo((props) => props.children);\n")
        nodes, _ = self._index(tmp_path, source, tree_sitter=tree_sitter,
                               monkeypatch=monkeypatch, name="card.tsx")
        assert "card.Card" not in nodes

    @BOTH
    def test_memo_of_an_identifier_is_a_node(self, tmp_path, monkeypatch, tree_sitter):
        source = ('import React from "react";\n'
                  "function ExcalidrawBase(props) { return null; }\n"
                  "export const Excalidraw = React.memo(ExcalidrawBase, areEqual);\n")
        nodes, _ = self._index(tmp_path, source, tree_sitter=tree_sitter,
                               monkeypatch=monkeypatch, name="index.tsx")
        assert nodes["index.Excalidraw"]["type"] == "function"


_JSX_PROJECT = {
    "components/badge.tsx": (
        "export function Badge() { return <span>b</span>; }\n"
        "export function Row() { return <li />; }\n"),
    "components/dialog.tsx": "export function Root() { return <div />; }\n",
    "components/chart.tsx": (
        "export default function Chart() { return <svg />; }\n"
        "export function Scatter() { return <svg />; }\n"),
    "components/button.tsx": (
        'import * as React from "react";\n'
        "export const Button = React.forwardRef((props, ref) => {\n"
        "  return <button ref={ref} {...props} />;\n});\n"),
    "components/excalidraw.tsx": (
        'import React from "react";\n'
        "function ExcalidrawBase(props) { return <canvas />; }\n"
        "export const Excalidraw = React.memo(ExcalidrawBase);\n"),
    "app/page.tsx": (
        'import { Badge, Row } from "../components/badge";\n'
        'import * as Dialog from "../components/dialog";\n'
        'import Chart from "../components/chart";\n'
        'import { Button } from "../components/button";\n'
        'import { Icon } from "@ui/icons";\n'
        'import { lazy } from "react";\n'
        'import dynamic from "next/dynamic";\n'
        'const LazyChart = lazy(() => import("../components/chart").then((m) => m.Scatter));\n'
        'const Later = dynamic(() => import("../components/chart"));\n'
        "function Local() { return <p />; }\n"
        "export function Page({ icon = Badge }) {\n"
        "  Row();\n"
        "  return (\n"
        "    <main>\n"
        "      <Local />\n"
        "      <Badge>hi</Badge>\n"
        "      <Row />\n"
        "      <Dialog.Root open />\n"
        "      <Chart />\n"
        "      <Button />\n"
        "      <Icon />\n"
        "      <LazyChart />\n"
        "      <Later />\n"
        "      <Unknown />\n"
        "      <div><span /></div>\n"
        "    </main>\n"
        "  );\n"
        "}\n"),
    "app/tree.tsx": "export function Tree() { return <ul><Tree /></ul>; }\n",
}


class TestTSRenderEdges:
    """v1.5 (#87): a JSX usage of a project component is a `renders` edge, on both
    branches, with the same certainty rule as calls (docs/design/jsx-v1.5.md)."""

    BOTH = pytest.mark.parametrize("tree_sitter", [True, False], ids=["treesitter", "regex"])

    def _graph(self, tmp_path, monkeypatch, tree_sitter, files=None):
        if tree_sitter and not _TREE_SITTER_AVAILABLE:
            pytest.skip("requires the 'ts' extra")
        monkeypatch.setattr(indexer_mod, "_TREE_SITTER_AVAILABLE", tree_sitter)
        for rel, text in (files or _JSX_PROJECT).items():
            path = tmp_path / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        return indexer_mod.index_project(tmp_path)

    @staticmethod
    def _edges(graph, relation):
        return {(e["source"], e["target"]) for e in graph["links"] if e["relation"] == relation}

    @BOTH
    def test_every_certain_usage_and_nothing_else(self, tmp_path, monkeypatch, tree_sitter):
        renders = self._edges(self._graph(tmp_path, monkeypatch, tree_sitter), "renders")
        assert renders == {
            ("app.page.Page", "app.page.Local"),                  # same file
            ("app.page.Page", "components.badge.Badge"),          # named import
            ("app.page.Page", "components.dialog.Root"),          # namespace member
            ("app.page.Page", "components.chart.Chart"),          # default, same name
            ("app.page.Page", "components.button.Button"),        # forwardRef node
            ("app.page.Page", "components.chart.Scatter"),        # lazy(...).then(m => m.X)
            ("components.excalidraw.Excalidraw",
             "components.excalidraw.ExcalidrawBase"),             # memo(Y)
        }
        # Not here: <Icon> (external package), <Unknown>, <div>, icon={Badge}
        # (a reference), <Tree> inside Tree (itself), <Later> (dynamic default whose
        # binding name, Later, names no symbol of chart).

    @BOTH
    def test_a_pair_keeps_its_calls_edge(self, tmp_path, monkeypatch, tree_sitter):
        # Page calls Row() and renders <Row />: one edge per pair, calls first.
        graph = self._graph(tmp_path, monkeypatch, tree_sitter)
        assert ("app.page.Page", "components.badge.Row") in self._edges(graph, "calls")
        assert ("app.page.Page", "components.badge.Row") not in self._edges(graph, "renders")
        pairs = [(e["source"], e["target"]) for e in graph["links"]]
        assert len(pairs) == len(set(pairs))

    @BOTH
    def test_a_nested_component_keeps_contains(self, tmp_path, monkeypatch, tree_sitter):
        graph = self._graph(tmp_path, monkeypatch, tree_sitter, files={
            "list.tsx": ("export function List() {\n"
                         "  function Item() { return <li />; }\n"
                         "  return <ul><Item /></ul>;\n}\n")})
        pairs = [(e["source"], e["target"]) for e in graph["links"]]
        assert len(pairs) == len(set(pairs))
        assert not self._edges(graph, "renders") & {("list.List", "list.List.Item")}

    @BOTH
    def test_no_renders_edge_points_at_an_import_or_keeps_a_private_key(
        self, tmp_path, monkeypatch, tree_sitter
    ):
        graph = self._graph(tmp_path, monkeypatch, tree_sitter)
        imports = {n["id"] for n in graph["nodes"] if n.get("type") == "import"}
        ids = {n["id"] for n in graph["nodes"]}
        for e in graph["links"]:
            assert not any(k.startswith("_") for k in e)
            if e["relation"] == "renders":
                assert e["target"] not in imports and e["target"] in ids and e["source"] in ids


_M = ("export interface DialogProps { a: number }\n"
      "export const Dialog = (p: DialogProps) => { return <div />; };\n"
      "export function helper() { return 1; }\n"
      "export function other() { return 2; }\n"
      "export default function Panel() { return <section />; }\n")
_PAGE_BODY = ("export function Page(p: DialogProps) {\n"
              "  helper();\n"
              "  return <Dialog a={1} />;\n"
              "}\n")
_FROM = '"../components/m"'
_VALUE = f"import {{ Dialog, helper }} from {_FROM};\n"
_BOTH_EDGES = {("calls", "components.m.helper"), ("renders", "components.m.Dialog")}


class TestTSTypeImportDoesNotHideTheValueImport:
    """#107 (v1.5.1, docs/design/import-type-v1.5.1.md): a type-only import and a value
    import of one module share an import node id. The type-only one keeps behaving as
    it did; it just no longer overwrites the value import, on both branches."""

    BOTH = pytest.mark.parametrize("tree_sitter", [True, False], ids=["treesitter", "regex"])

    def _graph(self, tmp_path, monkeypatch, tree_sitter, page, extra=None):
        if tree_sitter and not _TREE_SITTER_AVAILABLE:
            pytest.skip("requires the 'ts' extra")
        monkeypatch.setattr(indexer_mod, "_TREE_SITTER_AVAILABLE", tree_sitter)
        files = {"components/m.tsx": _M, "app/page.tsx": page, **(extra or {})}
        for rel, text in files.items():
            path = tmp_path / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        return indexer_mod.index_project(tmp_path)

    @staticmethod
    def _out(graph, source="app.page.Page"):
        """(relation, target) of every edge leaving *source* towards components.m."""
        return {(e["relation"], e["target"]) for e in graph["links"]
                if e["source"] == source and e["target"].startswith("components.m")}

    @staticmethod
    def _import_nodes(graph, file_id="app.page"):
        return [n for n in graph["nodes"]
                if n.get("type") == "import" and n["id"].startswith(f"{file_id}.import_")]

    # 1. import type before and after the value import ---------------------------

    @BOTH
    def test_import_type_before_the_value_import(self, tmp_path, monkeypatch, tree_sitter):
        page = f"import type {{ DialogProps }} from {_FROM};\n" + _VALUE + _PAGE_BODY
        graph = self._graph(tmp_path, monkeypatch, tree_sitter, page)
        assert self._out(graph) == _BOTH_EDGES
        # one import node, the value import's, where it stands in the file
        [node] = self._import_nodes(graph)
        assert (node["id"], node["source_location"]) == ("app.page.import_m", "L2")

    @BOTH
    def test_import_type_after_the_value_import(self, tmp_path, monkeypatch, tree_sitter):
        page = _VALUE + f"import type {{ DialogProps }} from {_FROM};\n" + _PAGE_BODY
        graph = self._graph(tmp_path, monkeypatch, tree_sitter, page)
        assert self._out(graph) == _BOTH_EDGES
        [node] = self._import_nodes(graph)
        assert node["source_location"] == "L1"

    # 2. the modifier inside the braces ------------------------------------------

    @BOTH
    @pytest.mark.parametrize("clause", ["type DialogProps, Dialog, helper",
                                        "Dialog, type DialogProps, helper"],
                             ids=["first", "middle"])
    def test_type_modifier_inside_the_braces(self, tmp_path, monkeypatch, tree_sitter,
                                             clause):
        page = f"import {{ {clause} }} from {_FROM};\n" + _PAGE_BODY
        graph = self._graph(tmp_path, monkeypatch, tree_sitter, page)
        assert self._out(graph) == _BOTH_EDGES

    # 3. import type X from: a default type import -------------------------------

    @BOTH
    @pytest.mark.parametrize("before", [True, False], ids=["before", "after"])
    def test_default_type_import_beside_the_value_import(self, tmp_path, monkeypatch,
                                                         tree_sitter, before):
        typed = f"import type Panel from {_FROM};\n"
        page = (typed + _VALUE if before else _VALUE + typed) + _PAGE_BODY
        graph = self._graph(tmp_path, monkeypatch, tree_sitter, page)
        assert self._out(graph) == _BOTH_EDGES

    @BOTH
    def test_default_type_import_alone_reaches_nothing(self, tmp_path, monkeypatch,
                                                       tree_sitter):
        page = (f"import type Panel from {_FROM};\n"
                "export function Page(p: Panel) { return 1; }\n")
        graph = self._graph(tmp_path, monkeypatch, tree_sitter, page)
        assert self._out(graph) == set()
        [node] = self._import_nodes(graph)
        assert node["id"] == "app.page.import_m"

    # 4. export type { X } from and export { Y } from the same module ------------

    @BOTH
    def test_re_exports_make_no_import_node_and_hide_nothing(self, tmp_path, monkeypatch,
                                                            tree_sitter):
        barrel = (f"export type {{ DialogProps }} from {_FROM};\n"
                  f"export {{ Dialog, helper }} from {_FROM};\n"
                  f"import {{ helper }} from {_FROM};\n"
                  "export function wrap() { return helper(); }\n")
        graph = self._graph(tmp_path, monkeypatch, tree_sitter, _VALUE + _PAGE_BODY,
                            extra={"app/barrel.ts": barrel})
        # the re-exports make no import node: the barrel's only one is its import
        [node] = self._import_nodes(graph, "app.barrel")
        assert node["source_location"] == "L3"
        assert self._out(graph, "app.barrel.wrap") == {("calls", "components.m.helper")}
        assert self._out(graph) == _BOTH_EDGES

    @BOTH
    def test_re_exports_beside_an_import_type_first(self, tmp_path, monkeypatch,
                                                   tree_sitter):
        barrel = (f"export type {{ DialogProps }} from {_FROM};\n"
                  f"export {{ Dialog }} from {_FROM};\n"
                  f"import type {{ DialogProps as P }} from {_FROM};\n"
                  f"import {{ helper }} from {_FROM};\n"
                  "export function wrap(p: P) { return helper(); }\n")
        graph = self._graph(tmp_path, monkeypatch, tree_sitter, _VALUE + _PAGE_BODY,
                            extra={"app/barrel.ts": barrel})
        assert self._out(graph, "app.barrel.wrap") == {("calls", "components.m.helper")}

    # 5. two value imports of the same module ------------------------------------

    @BOTH
    @pytest.mark.parametrize("order", [0, 1], ids=["dialog-first", "helper-first"])
    def test_two_named_value_imports(self, tmp_path, monkeypatch, tree_sitter, order):
        lines = [f"import {{ Dialog }} from {_FROM};\n", f"import {{ helper }} from {_FROM};\n"]
        page = "".join(lines if order == 0 else lines[::-1]) + _PAGE_BODY
        graph = self._graph(tmp_path, monkeypatch, tree_sitter, page)
        assert self._out(graph) == _BOTH_EDGES

    @BOTH
    def test_default_value_import_before_a_named_one(self, tmp_path, monkeypatch,
                                                     tree_sitter):
        page = (f"import Panel from {_FROM};\n" + _VALUE
                + "export function Page(p: any) {\n  helper();\n  Panel();\n"
                  "  return <Dialog a={1} />;\n}\n")
        graph = self._graph(tmp_path, monkeypatch, tree_sitter, page)
        assert self._out(graph) == _BOTH_EDGES | {("calls", "components.m.Panel")}

    @BOTH
    @pytest.mark.parametrize("use", ["Panel()", "<Panel />"], ids=["call", "jsx"])
    def test_default_value_import_after_a_named_one_never_reaches_the_named_symbol(
            self, tmp_path, monkeypatch, tree_sitter, use):
        # v1.5.1 (design §5): the default rule ("the import node's only symbol")
        # applies only to a node that records a default import. The node kept here
        # is the named import's, whose only symbol is `other`: until v1.5.0,
        # Panel() came out as `calls -> other`. Now it is silence.
        page = (f"import {{ other }} from {_FROM};\nimport Panel from {_FROM};\n"
                f"export function Page() {{ return {use}; }}\n")
        graph = self._graph(tmp_path, monkeypatch, tree_sitter, page)
        assert self._out(graph) == set()

    @BOTH
    def test_a_default_import_alone_still_resolves(self, tmp_path, monkeypatch, tree_sitter):
        page = (f"import Panel from {_FROM};\n"
                "export function Page() { Panel(); return <Panel />; }\n")
        graph = self._graph(tmp_path, monkeypatch, tree_sitter, page)
        assert self._out(graph) == {("calls", "components.m.Panel")}  # one edge per pair

    # 6. a type-only import alone behaves as it did --------------------------------

    @BOTH
    def test_a_type_only_import_alone_is_unchanged(self, tmp_path, monkeypatch, tree_sitter):
        page = (f"import type {{ DialogProps }} from {_FROM};\n"
                "export function Page(p: DialogProps) { return 1; }\n")
        graph = self._graph(tmp_path, monkeypatch, tree_sitter, page)
        assert [{k: n[k] for k in ("id", "label", "type", "source_location")}
                for n in self._import_nodes(graph)] == [
            {"id": "app.page.import_m", "label": "../components/m", "type": "import",
             "source_location": "L1"}]
        page_edges = {(e["source"], e["target"], e["relation"]) for e in graph["links"]
                      if e["source"].startswith("app.page")}
        assert page_edges == {("app.page", "app.page.import_m", "imports_from"),
                              ("app.page", "app.page.Page", "contains")}

    @BOTH
    def test_a_side_effect_import_before_the_value_import_hides_nothing(
            self, tmp_path, monkeypatch, tree_sitter):
        # the same rule: an import node with no symbols yields to one that has them
        page = f"import {_FROM};\n" + _VALUE + _PAGE_BODY
        graph = self._graph(tmp_path, monkeypatch, tree_sitter, page)
        assert self._out(graph) == _BOTH_EDGES

    @BOTH
    def test_both_branches_agree(self, tmp_path, monkeypatch, tree_sitter):
        page = (f"import type {{ DialogProps }} from {_FROM};\n"
                f"import type Panel from {_FROM};\n" + _VALUE + _PAGE_BODY)
        graph = self._graph(tmp_path, monkeypatch, tree_sitter, page)
        assert self._out(graph) == _BOTH_EDGES
        assert not any(k.startswith("_") for n in graph["nodes"] for k in n)


def _index_files(tmp_path, files: dict[str, str]) -> dict:
    for rel, text in files.items():
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return indexer_mod.index_project(tmp_path)


def _flow(graph: dict) -> set[tuple[str, str]]:
    """(source, target) of every calls and renders edge."""
    return {(e["source"], e["target"]) for e in graph["links"]
            if e["relation"] in ("calls", "renders")}


class TestTSNameDeclaredTwiceInOneScope:
    """v1.5.1: a name declared twice in one scope (one id) is ambiguous on both branches:
    no call or JSX usage points at it, and the calls in its bodies go to the enclosing
    definition. Until v1.5.0 tree-sitter merged every copy into the first one's node
    (hono: `const Child` ten times in one test file, each copy's calls on the first).
    Only real duplicates count: overload signatures have no body, and a getter and a
    setter are one accessor each."""

    BOTH = pytest.mark.parametrize("tree_sitter", [True, False], ids=["treesitter", "regex"])

    _HOOKS = ("export function useA() { return 1; }\nexport function useB() { return 2; }\n"
              "export function useC() { return 3; }\n")

    def _graph(self, tmp_path, monkeypatch, tree_sitter, source, name="m.tsx"):
        if tree_sitter and not _TREE_SITTER_AVAILABLE:
            pytest.skip("requires the 'ts' extra")
        monkeypatch.setattr(indexer_mod, "_TREE_SITTER_AVAILABLE", tree_sitter)
        return _index_files(tmp_path, {name: source, "h.ts": self._HOOKS})

    # -- real duplicates: silence ---------------------------------------------------

    _DUP = ("import { useA, useB, useC } from './h';\n"
            "describe('a', () => {\n  const Child = () => { return useA(); };\n});\n"
            "describe('b', () => {\n  const Child = () => {\n"
            "    const inner = () => useC();\n    return useB() + inner();\n  };\n});\n"
            "describe('c', () => {\n  const App = () => { return <Child />; };\n"
            "  const Other = () => Child();\n});\n")

    @BOTH
    def test_a_real_duplicate_is_neither_caller_nor_target(self, tmp_path, monkeypatch,
                                                         tree_sitter):
        flow = _flow(self._graph(tmp_path, monkeypatch, tree_sitter, self._DUP))
        touching = {p for p in flow if "m.Child" in (p[0], p[1])
                    or p[0].startswith("m.Child.") or p[1].startswith("m.Child.")}
        assert touching == set()
        # App and Other are declared once: they keep their own (unresolved) bodies
        assert not {p for p in flow if p[0] in ("m.App", "m.Other")}

    def test_on_tree_sitter_the_duplicate_bodies_calls_go_to_the_enclosing_scope(
            self, tmp_path, monkeypatch):
        # the copies sit in anonymous callbacks, whose calls belong to the module
        flow = _flow(self._graph(tmp_path, monkeypatch, True, self._DUP))
        assert {("m", "h.useA"), ("m", "h.useB"), ("m", "h.useC")} <= flow

    # (Two functions each declaring their own `helper`, the v1.5 regex case, is
    # TestTSCallEdges.test_a_name_declared_twice_in_a_file_is_never_a_call_target.)

    # -- not duplicates: every edge kept ------------------------------------------

    @BOTH
    @pytest.mark.parametrize("semi", [";", ""], ids=["semicolons", "no-semicolons"])
    def test_overload_signatures_are_not_declarations(self, tmp_path, monkeypatch,
                                                       tree_sitter, semi):
        source = (f"export function parse(x: string): string{semi}\n"
                  f"export function parse(x: number): number{semi}\n"
                  "export function parse(x: any): any {\n"
                  f"  return impl(x){semi}\n}}\n"
                  f"function impl(x: any) {{ return x{semi} }}\n"
                  f"export function use() {{ return parse(1){semi} }}\n")
        flow = _flow(self._graph(tmp_path, monkeypatch, tree_sitter, source, name="m.ts"))
        assert flow == {("m.parse", "m.impl"), ("m.use", "m.parse")}

    @BOTH
    def test_method_overload_signatures_are_not_declarations(self, tmp_path, monkeypatch,
                                                              tree_sitter):
        source = ("export class P {\n  parse(x: string): string;\n  parse(x: number): number;\n"
                  "  parse(x: any): any { return impl(x); }\n"
                  "  use() { return this.parse(1); }\n}\n"
                  "function impl(x: any) { return x; }\n")
        flow = _flow(self._graph(tmp_path, monkeypatch, tree_sitter, source, name="m.ts"))
        assert flow == {("m.P.parse", "m.impl"), ("m.P.use", "m.P.parse")}

    @BOTH
    def test_a_getter_and_its_setter_are_one_member(self, tmp_path, monkeypatch, tree_sitter):
        source = ("export class Box {\n  get size() { return measure(); }\n"
                  "  set size(v: number) { store(v); }\n}\n"
                  "function measure() { return 1; }\nfunction store(v: number) { return v; }\n")
        flow = _flow(self._graph(tmp_path, monkeypatch, tree_sitter, source, name="m.ts"))
        assert flow == {("m.Box.size", "m.measure"), ("m.Box.size", "m.store")}

    @BOTH
    def test_same_method_name_in_two_classes(self, tmp_path, monkeypatch, tree_sitter):
        source = ("class A { run() { return helperA(); } }\n"
                  "class B { run() { return helperB(); }\n  go() { return this.run(); } }\n"
                  "function helperA() { return 1; }\nfunction helperB() { return 2; }\n")
        flow = _flow(self._graph(tmp_path, monkeypatch, tree_sitter, source, name="m.ts"))
        assert flow == {("m.A.run", "m.helperA"), ("m.B.run", "m.helperB"),
                        ("m.B.go", "m.B.run")}

    @BOTH
    def test_an_abstract_signature_is_still_a_target(self, tmp_path, monkeypatch, tree_sitter):
        source = "export abstract class S {\n  abstract f(): void;\n  g() { return this.f(); }\n}\n"
        flow = _flow(self._graph(tmp_path, monkeypatch, tree_sitter, source, name="m.ts"))
        assert flow == {("m.S.g", "m.S.f")}

    @BOTH
    def test_no_private_key_reaches_the_graph(self, tmp_path, monkeypatch, tree_sitter):
        graph = self._graph(tmp_path, monkeypatch, tree_sitter, self._DUP)
        assert not any(k.startswith("_") for n in graph["nodes"] for k in n)


class TestPythonSameNameKeepsItsEdges:
    """v1.5.1: the rule for names declared twice is TypeScript's. Python's ways of
    declaring a name twice on purpose keep every edge."""

    def test_overload(self, tmp_path):
        flow = _flow(_index_files(tmp_path, {"m.py": (
            "from typing import overload\n\n"
            "@overload\ndef parse(x: int) -> int: ...\n"
            "@overload\ndef parse(x: str) -> str: ...\n"
            "def parse(x):\n    return impl(x)\n\n"
            "def impl(x):\n    return x\n\n"
            "def use():\n    return parse(1)\n")}))
        assert flow == {("m.parse", "m.impl"), ("m.use", "m.parse")}

    def test_property_and_its_setter(self, tmp_path):
        flow = _flow(_index_files(tmp_path, {"m.py": (
            "class Box:\n    @property\n    def size(self):\n        return measure()\n\n"
            "    @size.setter\n    def size(self, v):\n        store(v)\n\n"
            "def measure():\n    return 1\n\ndef store(v):\n    return v\n")}))
        assert flow == {("m.Box.size", "m.measure"), ("m.Box.size", "m.store")}

    def test_type_checking_branches(self, tmp_path):
        flow = _flow(_index_files(tmp_path, {"m.py": (
            "from typing import TYPE_CHECKING\n\n"
            "if TYPE_CHECKING:\n    def helper() -> int: ...\n"
            "else:\n    def helper():\n        return compute()\n\n"
            "def compute():\n    return 1\n\ndef use():\n    return helper()\n")}))
        assert flow == {("m.helper", "m.compute"), ("m.use", "m.helper")}

    def test_same_method_name_in_two_classes(self, tmp_path):
        flow = _flow(_index_files(tmp_path, {"m.py": (
            "class A:\n    def run(self):\n        return helper_a()\n\n"
            "class B:\n    def run(self):\n        return helper_b()\n\n"
            "    def go(self):\n        return self.run()\n\n"
            "def helper_a():\n    return 1\n\ndef helper_b():\n    return 2\n")}))
        assert flow == {("m.A.run", "m.helper_a"), ("m.B.run", "m.helper_b"),
                        ("m.B.go", "m.B.run")}


class TestTSModulePathResolution:
    """_ts_resolve_module_path — specifier to dotted module id."""

    @pytest.mark.parametrize(("spec", "importer", "expected"), [
        ("./admin", "actions.ts", "admin"),
        ("./lib/admin", "actions.ts", "lib.admin"),
        ("../lib/admin", "app/actions.ts", "lib.admin"),
        ("@/lib/admin", "app/deep/actions.ts", "lib.admin"),
        ("./admin-actions", "actions.ts", "admin_actions"),
        ("./admin.ts", "actions.ts", "admin"),
        ("react", "actions.ts", None),
        ("next/navigation", "actions.ts", None),
        ("@supabase/supabase-js", "actions.ts", None),
    ])
    def test_resolution(self, spec, importer, expected):
        assert indexer_mod._ts_resolve_module_path(spec, Path(importer)) == expected


GO_CALL_SAMPLE = """\
package payments

func hashToken(raw string) string { return raw }
func validateCard(number string) bool { return true }

type PaymentGateway struct{}

func (p *PaymentGateway) Charge(card string, amount float64) *string {
    if !validateCard(card) { return nil }
    token := hashToken(card)
    result := p.submit(token, amount)
    return &result
}

func (p *PaymentGateway) submit(token string, amount float64) string {
    return token
}

func Checkout(cart map[string]interface{}) *string {
    gw := &PaymentGateway{}
    return gw.Charge(cart["card"].(string), 100.0)
}
"""


class TestGoCallEdges:
    """`calls` edges extracted from Go source."""

    def _index(self, tmp_path: Path, source: str, name: str = "payments.go"):
        f = tmp_path / name
        f.write_text(source, encoding="utf-8")
        return index_go(f, tmp_path)

    def _calls(self, tmp_path: Path, source: str, name: str = "payments.go"):
        _, edges = self._index(tmp_path, source, name)
        return {(e["source"], e["target"]) for e in edges if e["relation"] == "calls"}

    def test_sample_produces_the_expected_edges(self, tmp_path):
        calls = self._calls(tmp_path, GO_CALL_SAMPLE)
        assert ("payments.PaymentGateway.Charge", "payments.validateCard") in calls
        assert ("payments.PaymentGateway.Charge", "payments.hashToken") in calls
        assert (
            "payments.PaymentGateway.Charge",
            "payments.PaymentGateway.submit",
        ) in calls
        assert ("payments.Checkout", "payments.PaymentGateway.Charge") in calls

    def test_same_package_function_call(self, tmp_path):
        source = (
            "package app\n\n"
            "func helper() int { return 1 }\n\n"
            "func Run() int { return helper() }\n"
        )
        assert ("payments.Run", "payments.helper") in self._calls(tmp_path, source)

    def test_receiver_method_call(self, tmp_path):
        source = (
            "package app\n\n"
            "type Service struct{}\n\n"
            "func (s *Service) Run() { s.step() }\n\n"
            "func (s *Service) step() {}\n"
        )
        calls = self._calls(tmp_path, source)
        assert ("payments.Service.Run", "payments.Service.step") in calls

    def test_value_receiver_method_call(self, tmp_path):
        """A value receiver resolves the same as a pointer receiver."""
        source = (
            "package app\n\n"
            "type Service struct{}\n\n"
            "func (s Service) Run() { s.step() }\n\n"
            "func (s Service) step() {}\n"
        )
        assert ("payments.Service.Run", "payments.Service.step") in self._calls(
            tmp_path, source
        )

    def test_struct_literal_is_a_constructor_call(self, tmp_path):
        source = (
            "package app\n\n"
            "type Gateway struct{}\n\n"
            "func Build() *Gateway { return &Gateway{} }\n"
        )
        assert ("payments.Build", "payments.Gateway") in self._calls(tmp_path, source)

    def test_struct_literal_without_ampersand(self, tmp_path):
        source = (
            "package app\n\n"
            "type Gateway struct{}\n\n"
            "func Build() Gateway { return Gateway{} }\n"
        )
        assert ("payments.Build", "payments.Gateway") in self._calls(tmp_path, source)

    def test_local_variable_type_resolves_method_call(self, tmp_path):
        source = (
            "package app\n\n"
            "type Gateway struct{}\n\n"
            "func (g *Gateway) Charge() {}\n\n"
            "func Run() {\n"
            "    gw := &Gateway{}\n"
            "    gw.Charge()\n"
            "}\n"
        )
        assert ("payments.Run", "payments.Gateway.Charge") in self._calls(
            tmp_path, source
        )

    def test_var_declaration_resolves_method_call(self, tmp_path):
        source = (
            "package app\n\n"
            "type Gateway struct{}\n\n"
            "func (g *Gateway) Charge() {}\n\n"
            "func Run() {\n"
            "    var gw Gateway\n"
            "    gw.Charge()\n"
            "}\n"
        )
        assert ("payments.Run", "payments.Gateway.Charge") in self._calls(
            tmp_path, source
        )

    def test_external_package_call_produces_no_edge(self, tmp_path):
        source = (
            "package app\n\n"
            'import "fmt"\n\n'
            'func Log() { fmt.Println("hi") }\n'
        )
        assert self._calls(tmp_path, source) == set()

    def test_builtin_call_produces_no_edge(self, tmp_path):
        source = (
            "package app\n\n"
            "func Size(items []string) int { return len(items) }\n"
        )
        assert self._calls(tmp_path, source) == set()

    def test_control_flow_keywords_are_not_calls(self, tmp_path):
        source = (
            "package app\n\n"
            "func Loop(items []int) int {\n"
            "    total := 0\n"
            "    for _, v := range items {\n"
            "        if v > 0 { total += v }\n"
            "    }\n"
            "    switch total {\n"
            "    case 0:\n"
            "        return 0\n"
            "    }\n"
            "    return total\n"
            "}\n"
        )
        assert self._calls(tmp_path, source) == set()

    def test_recursive_function_gets_self_edge(self, tmp_path):
        source = (
            "package app\n\n"
            "func fib(n int) int {\n"
            "    if n < 2 { return n }\n"
            "    return fib(n-1) + fib(n-2)\n"
            "}\n"
        )
        assert ("payments.fib", "payments.fib") in self._calls(tmp_path, source)

    def test_module_without_calls_emits_none(self, tmp_path):
        source = "package app\n\nfunc a() {}\n\nfunc b() {}\n"
        assert self._calls(tmp_path, source) == set()

    def test_comments_and_strings_do_not_produce_edges(self, tmp_path):
        source = (
            "package app\n\n"
            "func helper() {}\n\n"
            "func Run() {\n"
            "    // helper()\n"
            '    s := "helper()"\n'
            "    _ = s\n"
            "}\n"
        )
        assert ("payments.Run", "payments.helper") not in self._calls(tmp_path, source)

    def test_raw_string_literal_does_not_produce_edges(self, tmp_path):
        source = (
            "package app\n\n"
            "func helper() {}\n\n"
            "func Run() {\n"
            "    s := `helper()`\n"
            "    _ = s\n"
            "}\n"
        )
        assert ("payments.Run", "payments.helper") not in self._calls(tmp_path, source)

    def test_interface_in_signature_does_not_truncate_the_body(self, tmp_path):
        """`map[string]interface{}` in the params must not be read as the body."""
        source = (
            "package app\n\n"
            "func helper() {}\n\n"
            "func Run(cart map[string]interface{}) { helper() }\n"
        )
        assert ("payments.Run", "payments.helper") in self._calls(tmp_path, source)

    def test_duplicate_calls_emit_one_edge(self, tmp_path):
        source = (
            "package app\n\n"
            "func helper() {}\n\n"
            "func Run() {\n    helper()\n    helper()\n    helper()\n}\n"
        )
        _, edges = self._index(tmp_path, source)
        pairs = [
            (e["source"], e["target"]) for e in edges if e["relation"] == "calls"
        ]
        assert pairs.count(("payments.Run", "payments.helper")) == 1

    def test_methods_nest_under_their_receiver(self, tmp_path):
        nodes, edges = self._index(tmp_path, GO_CALL_SAMPLE)
        ids = {n["id"] for n in nodes}
        assert "payments.PaymentGateway.Charge" in ids
        assert "payments.PaymentGateway.submit" in ids
        contains = {
            (e["source"], e["target"]) for e in edges if e["relation"] == "contains"
        }
        assert ("payments.PaymentGateway", "payments.PaymentGateway.Charge") in contains

    def test_contains_edges_are_unaffected_for_plain_functions(self, tmp_path):
        _, edges = self._index(tmp_path, GO_CALL_SAMPLE)
        contains = {
            (e["source"], e["target"]) for e in edges if e["relation"] == "contains"
        }
        assert ("payments", "payments.hashToken") in contains
        assert ("payments", "payments.validateCard") in contains
        assert ("payments", "payments.Checkout") in contains
        assert ("payments", "payments.PaymentGateway") in contains

    def test_imports_from_edges_are_unaffected(self, tmp_path):
        source = (
            "package app\n\n"
            'import (\n    "fmt"\n    "os"\n)\n\n'
            "func Run() {}\n"
        )
        _, edges = self._index(tmp_path, source)
        imports = [e for e in edges if e["relation"] == "imports_from"]
        assert len(imports) == 2

    def test_call_edges_only_reference_existing_nodes(self, tmp_path):
        nodes, edges = self._index(tmp_path, GO_CALL_SAMPLE)
        ids = {n["id"] for n in nodes}
        for e in edges:
            if e["relation"] == "calls":
                assert e["source"] in ids and e["target"] in ids


JAVA_CALL_SAMPLE = """\
package com.example.payments;

@Service
public class PaymentGateway extends BaseGateway implements Chargeable {
    @Autowired
    private TokenService tokenService;

    public String charge(String card, double amount) {
        if (!validateCard(card)) return null;
        String token = tokenService.hash(card);
        return submit(token, amount);
    }

    private String submit(String token, double amount) {
        return token;
    }

    private boolean validateCard(String number) {
        return true;
    }
}

public class Checkout {
    public String process(Map<String, Object> cart) {
        PaymentGateway gw = new PaymentGateway();
        return gw.charge((String)cart.get("card"), 100.0);
    }
}
"""


class TestJavaCallEdges:
    """`calls` edges for Java, across both parser branches."""

    BOTH = pytest.mark.parametrize(
        "tree_sitter", [True, False], ids=["treesitter", "regex"]
    )

    def _skip(self, tree_sitter):
        if tree_sitter and not _JAVA_TS_AVAILABLE:
            pytest.skip("requires the 'java' extra")

    def _index(self, tmp_path: Path, source: str, *, tree_sitter: bool, monkeypatch,
               name: str = "Payments.java"):
        monkeypatch.setattr(indexer_mod, "_JAVA_TS_AVAILABLE", tree_sitter)
        f = tmp_path / name
        f.write_text(source, encoding="utf-8")
        return indexer_mod.index_java(f, tmp_path)

    def _calls(self, tmp_path: Path, source: str, *, tree_sitter: bool, monkeypatch,
               name: str = "Payments.java") -> set[tuple[str, str]]:
        _, edges = self._index(tmp_path, source, tree_sitter=tree_sitter,
                               monkeypatch=monkeypatch, name=name)
        return {(e["source"], e["target"]) for e in edges if e["relation"] == "calls"}

    @BOTH
    def test_a_javadoc_block_does_not_shift_declarations(self, tmp_path, monkeypatch,
                                                         tree_sitter):
        # The same blanking defect as TypeScript's: a three-line Javadoc moved
        # every method below it two lines, and `draw` took `audit`'s calls.
        self._skip(tree_sitter)
        source = ("package demo;\n\npublic class Shop {\n"
                  "    /**\n     * Renders the page.\n     */\n"
                  "    public int render() {\n        return 1;\n    }\n\n"
                  "    public int draw() {\n        return 2;\n    }\n\n"
                  "    public int audit() {\n        log();\n        return render();\n    }\n\n"
                  "    private int log() {\n        return 3;\n    }\n}\n")
        calls = self._calls(tmp_path, source, tree_sitter=tree_sitter,
                            monkeypatch=monkeypatch, name="Shop.java")
        assert calls == {("Shop.Shop.audit", "Shop.Shop.log"),
                         ("Shop.Shop.audit", "Shop.Shop.render")}

    # -- the reference sample --------------------------------------------

    @BOTH
    def test_sample_produces_exactly_the_expected_edges(self, tmp_path, monkeypatch,
                                                        tree_sitter):
        self._skip(tree_sitter)
        calls = self._calls(tmp_path, JAVA_CALL_SAMPLE, tree_sitter=tree_sitter,
                            monkeypatch=monkeypatch)
        assert calls == {
            ("Payments.PaymentGateway.charge", "Payments.PaymentGateway.validateCard"),
            ("Payments.PaymentGateway.charge", "Payments.PaymentGateway.submit"),
            ("Payments.Checkout.process", "Payments.PaymentGateway"),
            ("Payments.Checkout.process", "Payments.PaymentGateway.charge"),
        }

    @BOTH
    def test_field_of_external_type_produces_no_edge(self, tmp_path, monkeypatch,
                                                     tree_sitter):
        """TokenService is not declared here, so tokenService.hash() cannot resolve."""
        self._skip(tree_sitter)
        calls = self._calls(tmp_path, JAVA_CALL_SAMPLE, tree_sitter=tree_sitter,
                            monkeypatch=monkeypatch)
        assert not any(target.endswith(".hash") for _, target in calls)

    # -- per behaviour ----------------------------------------------------

    @BOTH
    def test_unqualified_call_to_own_method(self, tmp_path, monkeypatch, tree_sitter):
        self._skip(tree_sitter)
        source = ("public class A {\n"
                  "    void run() { helper(); }\n"
                  "    void helper() {}\n}\n")
        calls = self._calls(tmp_path, source, tree_sitter=tree_sitter,
                            monkeypatch=monkeypatch)
        assert ("Payments.A.run", "Payments.A.helper") in calls

    @BOTH
    def test_explicit_this_call(self, tmp_path, monkeypatch, tree_sitter):
        self._skip(tree_sitter)
        source = ("public class A {\n"
                  "    void run() { this.helper(); }\n"
                  "    void helper() {}\n}\n")
        calls = self._calls(tmp_path, source, tree_sitter=tree_sitter,
                            monkeypatch=monkeypatch)
        assert ("Payments.A.run", "Payments.A.helper") in calls

    @BOTH
    def test_new_class_is_a_constructor_edge(self, tmp_path, monkeypatch, tree_sitter):
        self._skip(tree_sitter)
        source = ("public class Gw {}\n"
                  "public class B {\n    void build() { new Gw(); }\n}\n")
        calls = self._calls(tmp_path, source, tree_sitter=tree_sitter,
                            monkeypatch=monkeypatch)
        assert ("Payments.B.build", "Payments.Gw") in calls

    @BOTH
    def test_local_variable_method_resolves(self, tmp_path, monkeypatch, tree_sitter):
        self._skip(tree_sitter)
        source = ("public class Gw {\n    void charge() {}\n}\n"
                  "public class B {\n"
                  "    void run() {\n        Gw gw = new Gw();\n        gw.charge();\n    }\n}\n")
        calls = self._calls(tmp_path, source, tree_sitter=tree_sitter,
                            monkeypatch=monkeypatch)
        assert ("Payments.B.run", "Payments.Gw.charge") in calls

    @BOTH
    def test_static_method_of_own_class_resolves(self, tmp_path, monkeypatch,
                                                 tree_sitter):
        self._skip(tree_sitter)
        source = ("public class Util {\n    static int helper() { return 1; }\n}\n"
                  "public class B {\n    void run() { Util.helper(); }\n}\n")
        calls = self._calls(tmp_path, source, tree_sitter=tree_sitter,
                            monkeypatch=monkeypatch)
        assert ("Payments.B.run", "Payments.Util.helper") in calls

    @BOTH
    def test_external_static_method_produces_no_edge(self, tmp_path, monkeypatch,
                                                     tree_sitter):
        self._skip(tree_sitter)
        source = ("public class B {\n"
                  "    void run() { String s = String.format(\"%d\", 1); }\n}\n")
        calls = self._calls(tmp_path, source, tree_sitter=tree_sitter,
                            monkeypatch=monkeypatch)
        assert calls == set()

    @BOTH
    def test_jdk_api_produces_no_edge(self, tmp_path, monkeypatch, tree_sitter):
        self._skip(tree_sitter)
        source = ("public class B {\n"
                  "    void run() { System.out.println(\"noise\"); }\n}\n")
        calls = self._calls(tmp_path, source, tree_sitter=tree_sitter,
                            monkeypatch=monkeypatch)
        assert calls == set()

    @BOTH
    def test_super_call_resolves_to_the_parent_class(self, tmp_path, monkeypatch,
                                                     tree_sitter):
        self._skip(tree_sitter)
        source = ("public class Base {\n    protected void log(String m) {}\n}\n"
                  "public class Child extends Base {\n"
                  "    void run() { super.log(\"x\"); }\n}\n")
        calls = self._calls(tmp_path, source, tree_sitter=tree_sitter,
                            monkeypatch=monkeypatch)
        assert ("Payments.Child.run", "Payments.Base.log") in calls

    @BOTH
    def test_recursive_method_gets_a_self_edge(self, tmp_path, monkeypatch,
                                               tree_sitter):
        self._skip(tree_sitter)
        source = ("public class A {\n"
                  "    int walk(int n) { return n > 0 ? walk(n - 1) : 0; }\n}\n")
        calls = self._calls(tmp_path, source, tree_sitter=tree_sitter,
                            monkeypatch=monkeypatch)
        assert ("Payments.A.walk", "Payments.A.walk") in calls

    @BOTH
    def test_class_without_calls_emits_none(self, tmp_path, monkeypatch, tree_sitter):
        self._skip(tree_sitter)
        source = "public class A {\n    void a() {}\n    void b() {}\n}\n"
        calls = self._calls(tmp_path, source, tree_sitter=tree_sitter,
                            monkeypatch=monkeypatch)
        assert calls == set()

    @BOTH
    def test_comments_and_strings_do_not_produce_edges(self, tmp_path, monkeypatch,
                                                       tree_sitter):
        self._skip(tree_sitter)
        source = ("public class A {\n"
                  "    void run() {\n"
                  "        // helper();\n"
                  "        String s = \"helper()\";\n"
                  "    }\n"
                  "    void helper() {}\n}\n")
        calls = self._calls(tmp_path, source, tree_sitter=tree_sitter,
                            monkeypatch=monkeypatch)
        assert ("Payments.A.run", "Payments.A.helper") not in calls

    @BOTH
    def test_duplicate_calls_emit_one_edge(self, tmp_path, monkeypatch, tree_sitter):
        self._skip(tree_sitter)
        source = ("public class A {\n"
                  "    void run() { helper(); helper(); helper(); }\n"
                  "    void helper() {}\n}\n")
        _, edges = self._index(tmp_path, source, tree_sitter=tree_sitter,
                               monkeypatch=monkeypatch)
        pairs = [(e["source"], e["target"]) for e in edges if e["relation"] == "calls"]
        assert pairs.count(("Payments.A.run", "Payments.A.helper")) == 1

    @BOTH
    def test_contains_edges_are_unaffected(self, tmp_path, monkeypatch, tree_sitter):
        self._skip(tree_sitter)
        _, edges = self._index(tmp_path, JAVA_CALL_SAMPLE, tree_sitter=tree_sitter,
                               monkeypatch=monkeypatch)
        contains = {(e["source"], e["target"]) for e in edges
                    if e["relation"] == "contains"}
        assert ("Payments", "Payments.PaymentGateway") in contains
        assert ("Payments.PaymentGateway", "Payments.PaymentGateway.charge") in contains
        assert ("Payments", "Payments.Checkout") in contains

    @BOTH
    def test_extends_and_implements_edges_are_unaffected(self, tmp_path, monkeypatch,
                                                         tree_sitter):
        self._skip(tree_sitter)
        _, edges = self._index(tmp_path, JAVA_CALL_SAMPLE, tree_sitter=tree_sitter,
                               monkeypatch=monkeypatch)
        relations = {e["relation"] for e in edges}
        assert "extends" in relations
        assert "implements" in relations

    @BOTH
    def test_call_edges_only_reference_existing_nodes(self, tmp_path, monkeypatch,
                                                      tree_sitter):
        self._skip(tree_sitter)
        nodes, edges = self._index(tmp_path, JAVA_CALL_SAMPLE, tree_sitter=tree_sitter,
                                   monkeypatch=monkeypatch)
        ids = {n["id"] for n in nodes}
        for e in edges:
            if e["relation"] == "calls":
                assert e["source"] in ids and e["target"] in ids

    # -- tree-sitter only -------------------------------------------------

    @pytest.mark.skipif(not _JAVA_TS_AVAILABLE, reason="requires the 'java' extra")
    def test_injected_field_of_local_type_resolves(self, tmp_path, monkeypatch):
        """A @Autowired field whose type is declared in the same file resolves."""
        source = ("public class TokenService {\n    public String hash(String s) { return s; }\n}\n"
                  "@Service\npublic class Gateway {\n"
                  "    @Autowired\n    private TokenService tokenService;\n"
                  "    public String charge(String c) { return tokenService.hash(c); }\n}\n")
        calls = self._calls(tmp_path, source, tree_sitter=True, monkeypatch=monkeypatch)
        assert ("Payments.Gateway.charge", "Payments.TokenService.hash") in calls

    @pytest.mark.skipif(not _JAVA_TS_AVAILABLE, reason="requires the 'java' extra")
    def test_local_variable_shadows_a_class_name(self, tmp_path, monkeypatch):
        source = ("public class Gw {\n    void run() {}\n}\n"
                  "public class Holder {\n    void run() {}\n}\n"
                  "public class B {\n"
                  "    void go() {\n        Holder Gw = new Holder();\n        Gw.run();\n    }\n}\n")
        calls = self._calls(tmp_path, source, tree_sitter=True, monkeypatch=monkeypatch)
        assert ("Payments.B.go", "Payments.Holder.run") in calls
        assert ("Payments.B.go", "Payments.Gw.run") not in calls


RUST_CALL_SAMPLE = """\
mod payments;

fn hash_token(raw: &str) -> String { raw.to_string() }
fn validate_card(number: &str) -> bool { true }

pub struct PaymentGateway {
    pub token_service: TokenService,
}

impl PaymentGateway {
    pub fn charge(&self, card: &str, amount: f64) -> Option<String> {
        if !validate_card(card) { return None; }
        let token = hash_token(card);
        let result = self.submit(&token, amount);
        Some(result)
    }

    fn submit(&self, token: &str, amount: f64) -> String {
        token.to_string()
    }
}

pub fn checkout(cart: &HashMap<String, f64>) -> Option<String> {
    let gw = PaymentGateway { token_service: TokenService::new() };
    gw.charge("card", 100.0)
}
"""


class TestRustCallEdges:
    """`calls` edges for Rust, across both parser branches."""

    BOTH = pytest.mark.parametrize(
        "tree_sitter", [True, False], ids=["treesitter", "regex"]
    )

    def _skip(self, tree_sitter):
        if tree_sitter and not _RUST_TS_AVAILABLE:
            pytest.skip("requires the 'rust' extra")

    def _index(self, tmp_path: Path, source: str, *, tree_sitter: bool, monkeypatch):
        monkeypatch.setattr(indexer_mod, "_RUST_TS_AVAILABLE", tree_sitter)
        f = tmp_path / "payments.rs"
        f.write_text(source, encoding="utf-8")
        return index_rust(f, tmp_path)

    def _calls(self, tmp_path: Path, source: str, *, tree_sitter: bool,
               monkeypatch) -> set[tuple[str, str]]:
        _, edges = self._index(tmp_path, source, tree_sitter=tree_sitter,
                               monkeypatch=monkeypatch)
        return {(e["source"], e["target"]) for e in edges if e["relation"] == "calls"}

    # -- the reference sample ---------------------------------------------

    @BOTH
    def test_sample_produces_exactly_the_expected_edges(self, tmp_path, monkeypatch,
                                                        tree_sitter):
        self._skip(tree_sitter)
        calls = self._calls(tmp_path, RUST_CALL_SAMPLE, tree_sitter=tree_sitter,
                            monkeypatch=monkeypatch)
        assert calls == {
            ("payments.PaymentGateway.charge", "payments.validate_card"),
            ("payments.PaymentGateway.charge", "payments.hash_token"),
            ("payments.PaymentGateway.charge", "payments.PaymentGateway.submit"),
            ("payments.checkout", "payments.PaymentGateway.charge"),
        }

    @BOTH
    def test_field_of_external_type_produces_no_edge(self, tmp_path, monkeypatch,
                                                     tree_sitter):
        """TokenService is not declared here, so self.token_service.hash() dies."""
        self._skip(tree_sitter)
        calls = self._calls(tmp_path, RUST_CALL_SAMPLE, tree_sitter=tree_sitter,
                            monkeypatch=monkeypatch)
        assert not any(target.endswith(".hash") for _, target in calls)

    @BOTH
    def test_struct_literal_is_not_a_call(self, tmp_path, monkeypatch, tree_sitter):
        """`PaymentGateway { .. }` types the binding; it is not a constructor."""
        self._skip(tree_sitter)
        calls = self._calls(tmp_path, RUST_CALL_SAMPLE, tree_sitter=tree_sitter,
                            monkeypatch=monkeypatch)
        assert ("payments.checkout", "payments.PaymentGateway") not in calls

    # -- per behaviour ----------------------------------------------------

    @BOTH
    def test_call_to_function_in_the_same_module(self, tmp_path, monkeypatch,
                                                 tree_sitter):
        self._skip(tree_sitter)
        source = "fn helper() -> u32 { 1 }\nfn run() -> u32 { helper() }\n"
        calls = self._calls(tmp_path, source, tree_sitter=tree_sitter,
                            monkeypatch=monkeypatch)
        assert ("payments.run", "payments.helper") in calls

    @BOTH
    def test_self_method_in_impl_block(self, tmp_path, monkeypatch, tree_sitter):
        self._skip(tree_sitter)
        source = ("struct S;\nimpl S {\n"
                  "    fn run(&self) -> u32 { self.tick() }\n"
                  "    fn tick(&self) -> u32 { 1 }\n}\n")
        calls = self._calls(tmp_path, source, tree_sitter=tree_sitter,
                            monkeypatch=monkeypatch)
        assert ("payments.S.run", "payments.S.tick") in calls

    @BOTH
    def test_self_type_associated_function(self, tmp_path, monkeypatch, tree_sitter):
        self._skip(tree_sitter)
        source = ("struct S;\nimpl S {\n"
                  "    fn run(&self) -> u32 { Self::helper(1) }\n"
                  "    fn helper(n: u32) -> u32 { n }\n}\n")
        calls = self._calls(tmp_path, source, tree_sitter=tree_sitter,
                            monkeypatch=monkeypatch)
        assert ("payments.S.run", "payments.S.helper") in calls

    @BOTH
    def test_struct_name_associated_function(self, tmp_path, monkeypatch, tree_sitter):
        self._skip(tree_sitter)
        source = ("struct S { n: u32 }\nimpl S {\n"
                  "    fn new() -> Self { S { n: 0 } }\n}\n"
                  "fn build() -> S { S::new() }\n")
        calls = self._calls(tmp_path, source, tree_sitter=tree_sitter,
                            monkeypatch=monkeypatch)
        assert ("payments.build", "payments.S.new") in calls

    @BOTH
    def test_macro_produces_no_edge(self, tmp_path, monkeypatch, tree_sitter):
        self._skip(tree_sitter)
        source = ("fn println(x: u32) -> u32 { x }\n"
                  "fn run() { println!(\"{}\", 1); vec![1]; format!(\"{}\", 2); }\n")
        calls = self._calls(tmp_path, source, tree_sitter=tree_sitter,
                            monkeypatch=monkeypatch)
        assert calls == set()

    @BOTH
    def test_call_inside_a_macro_argument_is_not_an_edge(self, tmp_path, monkeypatch,
                                                         tree_sitter):
        """A macro's tokens are opaque to tree-sitter; both branches skip them."""
        self._skip(tree_sitter)
        source = ("fn helper() -> u32 { 1 }\n"
                  "fn run() { assert_eq!(helper(), 1); }\n")
        calls = self._calls(tmp_path, source, tree_sitter=tree_sitter,
                            monkeypatch=monkeypatch)
        assert calls == set()

    @BOTH
    def test_external_trait_method_produces_no_edge(self, tmp_path, monkeypatch,
                                                    tree_sitter):
        self._skip(tree_sitter)
        source = ("fn run() -> String {\n"
                  "    let s = \"x\".to_string();\n"
                  "    s.clone().into()\n}\n")
        calls = self._calls(tmp_path, source, tree_sitter=tree_sitter,
                            monkeypatch=monkeypatch)
        assert calls == set()

    @BOTH
    def test_std_path_call_produces_no_edge(self, tmp_path, monkeypatch, tree_sitter):
        self._skip(tree_sitter)
        source = "fn run() { std::mem::drop(1); String::new(); }\n"
        calls = self._calls(tmp_path, source, tree_sitter=tree_sitter,
                            monkeypatch=monkeypatch)
        assert calls == set()

    @BOTH
    def test_own_trait_impl_resolves(self, tmp_path, monkeypatch, tree_sitter):
        """A default method on a trait implemented in this file is reachable."""
        self._skip(tree_sitter)
        source = ("pub trait Auditable {\n"
                  "    fn audit(&self) -> u32 { 0 }\n}\n"
                  "pub struct Gateway;\n"
                  "impl Auditable for Gateway {}\n"
                  "impl Gateway {\n"
                  "    fn charge(&self) -> u32 { self.audit() }\n}\n")
        calls = self._calls(tmp_path, source, tree_sitter=tree_sitter,
                            monkeypatch=monkeypatch)
        assert ("payments.Gateway.charge", "payments.Auditable.audit") in calls

    @BOTH
    def test_local_typed_by_struct_literal(self, tmp_path, monkeypatch, tree_sitter):
        self._skip(tree_sitter)
        source = ("struct S { n: u32 }\nimpl S {\n    fn tick(&self) -> u32 { 1 }\n}\n"
                  "fn run() -> u32 {\n    let s = S { n: 1 };\n    s.tick()\n}\n")
        calls = self._calls(tmp_path, source, tree_sitter=tree_sitter,
                            monkeypatch=monkeypatch)
        assert ("payments.run", "payments.S.tick") in calls

    @BOTH
    def test_local_with_explicit_type_annotation(self, tmp_path, monkeypatch,
                                                 tree_sitter):
        self._skip(tree_sitter)
        source = ("struct S;\nimpl S {\n    fn tick(&self) -> u32 { 1 }\n"
                  "    fn new() -> Self { S }\n}\n"
                  "fn run() -> u32 {\n    let s: S = S::new();\n    s.tick()\n}\n")
        calls = self._calls(tmp_path, source, tree_sitter=tree_sitter,
                            monkeypatch=monkeypatch)
        assert ("payments.run", "payments.S.tick") in calls

    @BOTH
    def test_parameter_type_resolves(self, tmp_path, monkeypatch, tree_sitter):
        """Rust declares parameter types, so nothing has to be inferred."""
        self._skip(tree_sitter)
        source = ("struct S;\nimpl S {\n    fn tick(&self) -> u32 { 1 }\n}\n"
                  "fn drive(s: &S) -> u32 { s.tick() }\n")
        calls = self._calls(tmp_path, source, tree_sitter=tree_sitter,
                            monkeypatch=monkeypatch)
        assert ("payments.drive", "payments.S.tick") in calls

    @BOTH
    def test_field_of_local_type_resolves(self, tmp_path, monkeypatch, tree_sitter):
        self._skip(tree_sitter)
        source = ("pub struct Tokens;\n"
                  "impl Tokens {\n    pub fn hash(&self) -> u32 { 1 }\n}\n"
                  "pub struct Gw { pub tokens: Tokens }\n"
                  "impl Gw {\n    fn charge(&self) -> u32 { self.tokens.hash() }\n}\n")
        calls = self._calls(tmp_path, source, tree_sitter=tree_sitter,
                            monkeypatch=monkeypatch)
        assert ("payments.Gw.charge", "payments.Tokens.hash") in calls

    @BOTH
    def test_recursive_function_gets_a_self_edge(self, tmp_path, monkeypatch,
                                                 tree_sitter):
        self._skip(tree_sitter)
        source = "fn walk(n: u32) -> u32 { if n > 0 { walk(n - 1) } else { 0 } }\n"
        calls = self._calls(tmp_path, source, tree_sitter=tree_sitter,
                            monkeypatch=monkeypatch)
        assert ("payments.walk", "payments.walk") in calls

    @BOTH
    def test_duplicate_calls_emit_one_edge(self, tmp_path, monkeypatch, tree_sitter):
        self._skip(tree_sitter)
        source = ("fn helper() -> u32 { 1 }\n"
                  "fn run() -> u32 { helper() + helper() + helper() }\n")
        _, edges = self._index(tmp_path, source, tree_sitter=tree_sitter,
                               monkeypatch=monkeypatch)
        pairs = [(e["source"], e["target"]) for e in edges if e["relation"] == "calls"]
        assert pairs.count(("payments.run", "payments.helper")) == 1

    @BOTH
    def test_comments_and_strings_do_not_produce_edges(self, tmp_path, monkeypatch,
                                                       tree_sitter):
        self._skip(tree_sitter)
        source = ("fn helper() -> u32 { 1 }\n"
                  "fn run() -> u32 {\n"
                  "    // helper();\n"
                  "    /* helper(); */\n"
                  "    let s = \"helper()\";\n"
                  "    0\n}\n")
        calls = self._calls(tmp_path, source, tree_sitter=tree_sitter,
                            monkeypatch=monkeypatch)
        assert calls == set()

    @BOTH
    def test_lifetime_is_not_read_as_a_char_literal(self, tmp_path, monkeypatch,
                                                    tree_sitter):
        """`&'a str` must not open a string that swallows the rest of the file."""
        self._skip(tree_sitter)
        source = ("fn helper<'a>(x: &'a str) -> &'a str { x }\n"
                  "fn run<'a>(x: &'a str) -> &'a str { helper(x) }\n")
        calls = self._calls(tmp_path, source, tree_sitter=tree_sitter,
                            monkeypatch=monkeypatch)
        assert ("payments.run", "payments.helper") in calls

    @BOTH
    def test_module_scopes_do_not_leak(self, tmp_path, monkeypatch, tree_sitter):
        """A call in `mod tests` resolves to its own module's function."""
        self._skip(tree_sitter)
        source = ("fn helper() -> u32 { 1 }\n"
                  "mod tests {\n"
                  "    fn helper() -> u32 { 2 }\n"
                  "    fn run() -> u32 { helper() }\n}\n")
        calls = self._calls(tmp_path, source, tree_sitter=tree_sitter,
                            monkeypatch=monkeypatch)
        assert ("payments.tests.run", "payments.tests.helper") in calls
        assert ("payments.tests.run", "payments.helper") not in calls

    @BOTH
    def test_bare_call_never_resolves_to_a_method(self, tmp_path, monkeypatch,
                                                  tree_sitter):
        """Rust has no implicit receiver: a bare `tick()` is not `self.tick()`."""
        self._skip(tree_sitter)
        source = ("struct S;\nimpl S {\n"
                  "    fn run(&self) -> u32 { tick() }\n"
                  "    fn tick(&self) -> u32 { 1 }\n}\n")
        calls = self._calls(tmp_path, source, tree_sitter=tree_sitter,
                            monkeypatch=monkeypatch)
        assert ("payments.S.run", "payments.S.tick") not in calls

    @BOTH
    def test_trait_signature_without_body_owns_no_calls(self, tmp_path, monkeypatch,
                                                        tree_sitter):
        self._skip(tree_sitter)
        source = ("fn helper() -> u32 { 1 }\n"
                  "pub trait T {\n    fn get(&self) -> u32;\n}\n"
                  "fn run() -> u32 { helper() }\n")
        calls = self._calls(tmp_path, source, tree_sitter=tree_sitter,
                            monkeypatch=monkeypatch)
        assert calls == {("payments.run", "payments.helper")}

    @BOTH
    def test_generic_impl_attaches_to_the_struct(self, tmp_path, monkeypatch,
                                                 tree_sitter):
        """`impl<'a> W<'a>` must not create a `W<'a>` id no edge can reach."""
        self._skip(tree_sitter)
        source = ("struct W<'a> { s: &'a str }\n"
                  "impl<'a> W<'a> {\n"
                  "    fn run(&self) -> u32 { self.tick() }\n"
                  "    fn tick(&self) -> u32 { 1 }\n}\n")
        nodes, _ = self._index(tmp_path, source, tree_sitter=tree_sitter,
                               monkeypatch=monkeypatch)
        calls = self._calls(tmp_path, source, tree_sitter=tree_sitter,
                            monkeypatch=monkeypatch)
        assert "payments.W.tick" in _ids(nodes)
        assert ("payments.W.run", "payments.W.tick") in calls

    @BOTH
    def test_call_edges_only_reference_existing_nodes(self, tmp_path, monkeypatch,
                                                      tree_sitter):
        self._skip(tree_sitter)
        nodes, edges = self._index(tmp_path, RUST_CALL_SAMPLE,
                                   tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        ids = _ids(nodes)
        for e in edges:
            if e["relation"] == "calls":
                assert e["source"] in ids and e["target"] in ids

    @BOTH
    def test_existing_edges_are_unaffected(self, tmp_path, monkeypatch, tree_sitter):
        self._skip(tree_sitter)
        source = ("pub trait Storage { fn get(&self) -> u32; }\n"
                  "pub struct Db;\n"
                  "impl Storage for Db {\n    fn get(&self) -> u32 { 1 }\n}\n")
        nodes, edges = self._index(tmp_path, source, tree_sitter=tree_sitter,
                                   monkeypatch=monkeypatch)
        assert ("payments.Db", "Storage") in _relations(edges, "implements")
        assert ("payments.Db", "payments.Db.get") in _relations(edges, "contains")
        assert "payments.Storage" in _ids(nodes)


class TestJavaCrossFileCallResolution:
    """`calls` edges resolved across Java files by index_project."""

    BOTH = pytest.mark.parametrize(
        "tree_sitter", [True, False], ids=["treesitter", "regex"]
    )

    def _skip(self, tree_sitter):
        if tree_sitter and not _JAVA_TS_AVAILABLE:
            pytest.skip("requires the 'java' extra")

    def _project(self, tmp_path: Path, files: dict[str, str], *,
                 tree_sitter: bool, monkeypatch) -> dict:
        monkeypatch.setattr(indexer_mod, "_JAVA_TS_AVAILABLE", tree_sitter)
        for name, source in files.items():
            path = tmp_path / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(source, encoding="utf-8")
        return index_project(tmp_path)

    def _calls(self, graph: dict) -> set[tuple[str, str]]:
        return {(e["source"], e["target"])
                for e in graph["links"] if e["relation"] == "calls"}

    @staticmethod
    def _cls(pkg: str, name: str, body: str) -> str:
        return f"package {pkg};\n\npublic class {name} {{\n{body}\n}}\n"

    # -- simple import ----------------------------------------------------

    @BOTH
    def test_simple_import_resolves_across_files(self, tmp_path, monkeypatch,
                                                 tree_sitter):
        self._skip(tree_sitter)
        graph = self._project(tmp_path, {
            "util/Hasher.java": self._cls(
                "com.util", "Hasher", "    public String hash(String r) { return r; }"),
            "app/Gateway.java": (
                "package com.app;\n\nimport com.util.Hasher;\n\n"
                "public class Gateway {\n"
                "    private Hasher hasher;\n"
                "    public String charge(String c) { return hasher.hash(c); }\n}\n"),
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        assert ("app.Gateway.Gateway.charge", "util.Hasher.Hasher.hash") \
            in self._calls(graph)

    @BOTH
    def test_local_variable_of_imported_type_resolves(self, tmp_path, monkeypatch,
                                                      tree_sitter):
        self._skip(tree_sitter)
        graph = self._project(tmp_path, {
            "util/Hasher.java": self._cls(
                "com.util", "Hasher", "    public String hash(String r) { return r; }"),
            "app/Gateway.java": (
                "package com.app;\n\nimport com.util.Hasher;\n\n"
                "public class Gateway {\n"
                "    public String charge(String c) {\n"
                "        Hasher h = new Hasher();\n        return h.hash(c);\n    }\n}\n"),
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        calls = self._calls(graph)
        assert ("app.Gateway.Gateway.charge", "util.Hasher.Hasher.hash") in calls
        assert ("app.Gateway.Gateway.charge", "util.Hasher.Hasher") in calls

    @BOTH
    def test_static_method_on_imported_class_resolves(self, tmp_path, monkeypatch,
                                                      tree_sitter):
        self._skip(tree_sitter)
        graph = self._project(tmp_path, {
            "util/Hasher.java": self._cls(
                "com.util", "Hasher", "    public static String salt() { return \"s\"; }"),
            "app/Gateway.java": (
                "package com.app;\n\nimport com.util.Hasher;\n\n"
                "public class Gateway {\n"
                "    public String charge() { return Hasher.salt(); }\n}\n"),
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        assert ("app.Gateway.Gateway.charge", "util.Hasher.Hasher.salt") \
            in self._calls(graph)

    # -- static import ----------------------------------------------------

    @BOTH
    def test_static_import_resolves_to_the_member(self, tmp_path, monkeypatch,
                                                  tree_sitter):
        self._skip(tree_sitter)
        graph = self._project(tmp_path, {
            "util/Utils.java": self._cls(
                "com.util", "Utils",
                "    public static String format(String s) { return s; }"),
            "app/Gateway.java": (
                "package com.app;\n\nimport static com.util.Utils.format;\n\n"
                "public class Gateway {\n"
                "    public String charge(String c) { return format(c); }\n}\n"),
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        assert ("app.Gateway.Gateway.charge", "util.Utils.Utils.format") \
            in self._calls(graph)

    @BOTH
    def test_static_import_of_an_unknown_member_produces_no_edge(
            self, tmp_path, monkeypatch, tree_sitter):
        self._skip(tree_sitter)
        graph = self._project(tmp_path, {
            "util/Utils.java": self._cls(
                "com.util", "Utils",
                "    public static String format(String s) { return s; }"),
            "app/Gateway.java": (
                "package com.app;\n\nimport static com.util.Utils.missing;\n\n"
                "public class Gateway {\n"
                "    public String charge(String c) { return missing(c); }\n}\n"),
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        assert self._calls(graph) == set()

    # -- wildcards --------------------------------------------------------

    @BOTH
    def test_wildcard_with_a_single_candidate_resolves(self, tmp_path, monkeypatch,
                                                       tree_sitter):
        self._skip(tree_sitter)
        graph = self._project(tmp_path, {
            "util/Only.java": self._cls(
                "com.util", "Only", "    public String pick() { return \"g\"; }"),
            "app/Gateway.java": (
                "package com.app;\n\nimport com.util.*;\n\n"
                "public class Gateway {\n"
                "    private Only only;\n"
                "    public String charge() { return only.pick(); }\n}\n"),
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        assert ("app.Gateway.Gateway.charge", "util.Only.Only.pick") \
            in self._calls(graph)

    @BOTH
    def test_wildcard_with_two_candidates_is_ambiguous(self, tmp_path, monkeypatch,
                                                       tree_sitter):
        """`Repo` reachable through two wildcards resolves to neither."""
        self._skip(tree_sitter)
        graph = self._project(tmp_path, {
            "alpha/Repo.java": self._cls(
                "com.alpha", "Repo", "    public String find() { return \"a\"; }"),
            "beta/Repo.java": self._cls(
                "com.beta", "Repo", "    public String find() { return \"b\"; }"),
            "app/Gateway.java": (
                "package com.app;\n\nimport com.alpha.*;\nimport com.beta.*;\n\n"
                "public class Gateway {\n"
                "    private Repo repo;\n"
                "    public String charge() { return repo.find(); }\n}\n"),
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        assert self._calls(graph) == set()

    @BOTH
    def test_two_wildcards_keep_separate_import_nodes(self, tmp_path, monkeypatch,
                                                      tree_sitter):
        """A wildcard's id is its whole path; `import_*` would collide."""
        self._skip(tree_sitter)
        graph = self._project(tmp_path, {
            "app/Gateway.java": (
                "package com.app;\n\nimport com.alpha.*;\nimport com.beta.*;\n\n"
                "public class Gateway {\n    public void charge() {}\n}\n"),
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        labels = {n["label"] for n in graph["nodes"] if n["type"] == "import"}
        assert labels == {"com.alpha.*", "com.beta.*"}

    # -- what must stay silent --------------------------------------------

    @BOTH
    def test_jdk_wildcard_import_produces_no_edge(self, tmp_path, monkeypatch,
                                                  tree_sitter):
        self._skip(tree_sitter)
        graph = self._project(tmp_path, {
            "app/Gateway.java": (
                "package com.app;\n\nimport java.util.*;\nimport java.util.List;\n\n"
                "public class Gateway {\n"
                "    public void charge() {\n"
                "        List<String> items = new ArrayList<>();\n"
                "        items.add(\"x\");\n    }\n}\n"),
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        assert self._calls(graph) == set()

    @BOTH
    def test_colliding_simple_names_resolve_only_by_qualified_name(
            self, tmp_path, monkeypatch, tree_sitter):
        self._skip(tree_sitter)
        graph = self._project(tmp_path, {
            "alpha/Repo.java": self._cls(
                "com.alpha", "Repo", "    public String find() { return \"a\"; }"),
            "beta/Repo.java": self._cls(
                "com.beta", "Repo", "    public String find() { return \"b\"; }"),
            "app/Gateway.java": (
                "package com.app;\n\nimport com.alpha.Repo;\n\n"
                "public class Gateway {\n"
                "    private Repo repo;\n"
                "    public String charge() { return repo.find(); }\n}\n"),
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        calls = self._calls(graph)
        assert ("app.Gateway.Gateway.charge", "alpha.Repo.Repo.find") in calls
        assert ("app.Gateway.Gateway.charge", "beta.Repo.Repo.find") not in calls

    @BOTH
    def test_uncalled_import_produces_no_edge(self, tmp_path, monkeypatch,
                                              tree_sitter):
        self._skip(tree_sitter)
        graph = self._project(tmp_path, {
            "util/Hasher.java": self._cls(
                "com.util", "Hasher", "    public String hash(String r) { return r; }"),
            "app/Gateway.java": (
                "package com.app;\n\nimport com.util.Hasher;\n\n"
                "public class Gateway {\n    public void charge() {}\n}\n"),
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        assert self._calls(graph) == set()

    @BOTH
    def test_unknown_method_on_an_imported_class_produces_no_edge(
            self, tmp_path, monkeypatch, tree_sitter):
        self._skip(tree_sitter)
        graph = self._project(tmp_path, {
            "util/Hasher.java": self._cls(
                "com.util", "Hasher", "    public String hash(String r) { return r; }"),
            "app/Gateway.java": (
                "package com.app;\n\nimport com.util.Hasher;\n\n"
                "public class Gateway {\n"
                "    private Hasher hasher;\n"
                "    public String charge() { return hasher.missing(); }\n}\n"),
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        assert self._calls(graph) == set()

    # -- graph hygiene ----------------------------------------------------

    @BOTH
    def test_edge_is_not_duplicated(self, tmp_path, monkeypatch, tree_sitter):
        self._skip(tree_sitter)
        graph = self._project(tmp_path, {
            "util/Hasher.java": self._cls(
                "com.util", "Hasher", "    public String hash(String r) { return r; }"),
            "app/Gateway.java": (
                "package com.app;\n\nimport com.util.Hasher;\n\n"
                "public class Gateway {\n"
                "    private Hasher hasher;\n"
                "    public String charge(String c) {\n"
                "        hasher.hash(c);\n        hasher.hash(c);\n"
                "        return hasher.hash(c);\n    }\n}\n"),
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        pairs = [(e["source"], e["target"])
                 for e in graph["links"] if e["relation"] == "calls"]
        assert pairs.count(
            ("app.Gateway.Gateway.charge", "util.Hasher.Hasher.hash")) == 1

    @BOTH
    def test_no_call_edge_points_at_an_import_node(self, tmp_path, monkeypatch,
                                                   tree_sitter):
        self._skip(tree_sitter)
        graph = self._project(tmp_path, {
            "util/Hasher.java": self._cls(
                "com.util", "Hasher", "    public String hash(String r) { return r; }"),
            "app/Gateway.java": (
                "package com.app;\n\nimport com.util.Hasher;\nimport java.util.List;\n"
                "import static com.util.Missing.gone;\n\n"
                "public class Gateway {\n"
                "    private Hasher hasher;\n"
                "    public String charge(String c) { return hasher.hash(gone(c)); }\n}\n"),
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        imports = {n["id"] for n in graph["nodes"] if n["type"] == "import"}
        for e in graph["links"]:
            if e["relation"] == "calls":
                assert e["target"] not in imports

    @BOTH
    def test_no_private_keys_survive(self, tmp_path, monkeypatch, tree_sitter):
        self._skip(tree_sitter)
        graph = self._project(tmp_path, {
            "util/Hasher.java": self._cls(
                "com.util", "Hasher", "    public String hash(String r) { return r; }"),
            "app/Gateway.java": (
                "package com.app;\n\nimport com.util.Hasher;\n\n"
                "public class Gateway {\n"
                "    private Hasher hasher;\n"
                "    public String charge(String c) { return hasher.hash(c); }\n}\n"),
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        for e in graph["links"]:
            assert not any(k.startswith("_") for k in e)

    @BOTH
    def test_intra_file_calls_still_resolve(self, tmp_path, monkeypatch,
                                            tree_sitter):
        self._skip(tree_sitter)
        graph = self._project(tmp_path, {
            "util/Hasher.java": self._cls(
                "com.util", "Hasher", "    public String hash(String r) { return r; }"),
            "app/Gateway.java": (
                "package com.app;\n\nimport com.util.Hasher;\n\n"
                "public class Gateway {\n"
                "    private Hasher hasher;\n"
                "    public String charge(String c) { return check(hasher.hash(c)); }\n"
                "    private String check(String s) { return s; }\n}\n"),
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        calls = self._calls(graph)
        assert ("app.Gateway.Gateway.charge", "app.Gateway.Gateway.check") in calls
        assert ("app.Gateway.Gateway.charge", "util.Hasher.Hasher.hash") in calls

    @BOTH
    def test_python_and_typescript_resolution_is_unaffected(
            self, tmp_path, monkeypatch, tree_sitter):
        """The Java pass runs between the other two and must not eat their edges."""
        self._skip(tree_sitter)
        graph = self._project(tmp_path, {
            "util/Hasher.java": self._cls(
                "com.util", "Hasher", "    public String hash(String r) { return r; }"),
            "app/Gateway.java": (
                "package com.app;\n\nimport com.util.Hasher;\n\n"
                "public class Gateway {\n"
                "    private Hasher hasher;\n"
                "    public String charge(String c) { return hasher.hash(c); }\n}\n"),
            "helpers.py": "def helper():\n    return 1\n",
            "main.py": "from helpers import helper\n\n\ndef run():\n    return helper()\n",
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        calls = self._calls(graph)
        assert ("main.run", "helpers.helper") in calls
        assert ("app.Gateway.Gateway.charge", "util.Hasher.Hasher.hash") in calls


class TestRustCrossFileCallResolution:
    """`calls` edges resolved across Rust modules by index_project."""

    BOTH = pytest.mark.parametrize(
        "tree_sitter", [True, False], ids=["treesitter", "regex"]
    )

    def _skip(self, tree_sitter):
        if tree_sitter and not _RUST_TS_AVAILABLE:
            pytest.skip("requires the 'rust' extra")

    def _project(self, tmp_path: Path, files: dict[str, str], *,
                 tree_sitter: bool, monkeypatch) -> dict:
        monkeypatch.setattr(indexer_mod, "_RUST_TS_AVAILABLE", tree_sitter)
        for name, source in files.items():
            path = tmp_path / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(source, encoding="utf-8")
        return index_project(tmp_path)

    def _calls(self, graph: dict) -> set[tuple[str, str]]:
        return {(e["source"], e["target"])
                for e in graph["links"] if e["relation"] == "calls"}

    # -- crate-rooted paths -----------------------------------------------

    @BOTH
    def test_crate_path_resolves_across_files(self, tmp_path, monkeypatch,
                                              tree_sitter):
        self._skip(tree_sitter)
        graph = self._project(tmp_path, {
            "src/lib.rs": "pub mod util;\npub mod app;\n",
            "src/util.rs": "pub fn hash_token(raw: &str) -> String { raw.to_string() }\n",
            "src/app.rs": ("use crate::util::hash_token;\n\n"
                           "pub fn run(c: &str) -> String { hash_token(c) }\n"),
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        assert ("src.app.run", "src.util.hash_token") in self._calls(graph)

    @BOTH
    def test_brace_group_resolves_every_symbol(self, tmp_path, monkeypatch,
                                               tree_sitter):
        self._skip(tree_sitter)
        graph = self._project(tmp_path, {
            "src/lib.rs": "pub mod util;\npub mod app;\n",
            "src/util.rs": ("pub fn alpha() -> u64 { 1 }\n"
                            "pub fn beta() -> u64 { 2 }\n"),
            "src/app.rs": ("use crate::util::{alpha, beta};\n\n"
                           "pub fn run() -> u64 { alpha() + beta() }\n"),
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        calls = self._calls(graph)
        assert ("src.app.run", "src.util.alpha") in calls
        assert ("src.app.run", "src.util.beta") in calls

    @BOTH
    def test_nested_brace_group_resolves(self, tmp_path, monkeypatch, tree_sitter):
        self._skip(tree_sitter)
        graph = self._project(tmp_path, {
            "src/lib.rs": "pub mod a;\npub mod b;\npub mod app;\n",
            "src/a.rs": "pub fn one() -> u64 { 1 }\n",
            "src/b.rs": "pub fn two() -> u64 { 2 }\n",
            "src/app.rs": ("use crate::{a::one, b::two};\n\n"
                           "pub fn run() -> u64 { one() + two() }\n"),
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        calls = self._calls(graph)
        assert ("src.app.run", "src.a.one") in calls
        assert ("src.app.run", "src.b.two") in calls

    @BOTH
    def test_imported_type_method_resolves(self, tmp_path, monkeypatch,
                                           tree_sitter):
        self._skip(tree_sitter)
        graph = self._project(tmp_path, {
            "src/lib.rs": "pub mod types;\npub mod app;\n",
            "src/types.rs": ("pub struct Engine { pub n: u64 }\n"
                             "impl Engine {\n    pub fn run(&self) -> u64 { self.n }\n}\n"),
            "src/app.rs": ("use crate::types::Engine;\n\n"
                           "pub fn drive(e: Engine) -> u64 { e.run() }\n"),
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        assert ("src.app.drive", "src.types.Engine.run") in self._calls(graph)

    @BOTH
    def test_imported_type_associated_function_resolves(self, tmp_path, monkeypatch,
                                                        tree_sitter):
        self._skip(tree_sitter)
        graph = self._project(tmp_path, {
            "src/lib.rs": "pub mod types;\npub mod app;\n",
            "src/types.rs": ("pub struct Engine { pub n: u64 }\n"
                             "impl Engine {\n    pub fn new() -> Self { Engine { n: 0 } }\n}\n"),
            "src/app.rs": ("use crate::types::Engine;\n\n"
                           "pub fn build() -> u64 { Engine::new(); 0 }\n"),
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        assert ("src.app.build", "src.types.Engine.new") in self._calls(graph)

    # -- relative paths ---------------------------------------------------

    @BOTH
    def test_super_resolves_to_the_parent_module(self, tmp_path, monkeypatch,
                                                 tree_sitter):
        self._skip(tree_sitter)
        graph = self._project(tmp_path, {
            "src/lib.rs": "pub mod payments;\n",
            "src/payments/mod.rs": ("pub mod gateway;\n\n"
                                    "pub fn checkout(n: u64) -> u64 { n }\n"),
            "src/payments/gateway.rs": ("use super::checkout;\n\n"
                                        "pub fn charge() -> u64 { checkout(1) }\n"),
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        assert ("src.payments.gateway.charge", "src.payments.mod.checkout") \
            in self._calls(graph)

    @BOTH
    def test_self_path_resolves_to_the_current_module(self, tmp_path, monkeypatch,
                                                      tree_sitter):
        self._skip(tree_sitter)
        graph = self._project(tmp_path, {
            "src/lib.rs": "pub mod payments;\n",
            "src/payments/mod.rs": ("pub mod helper;\n\n"
                                    "use self::helper::assist;\n\n"
                                    "pub fn run() -> u64 { assist() }\n"),
            "src/payments/helper.rs": "pub fn assist() -> u64 { 1 }\n",
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        assert ("src.payments.mod.run", "src.payments.helper.assist") \
            in self._calls(graph)

    # -- globs ------------------------------------------------------------

    @BOTH
    def test_glob_with_a_single_candidate_resolves(self, tmp_path, monkeypatch,
                                                   tree_sitter):
        self._skip(tree_sitter)
        graph = self._project(tmp_path, {
            "src/lib.rs": "pub mod util;\npub mod app;\n",
            "src/util.rs": "pub fn only_one() -> u64 { 1 }\n",
            "src/app.rs": ("use crate::util::*;\n\n"
                           "pub fn run() -> u64 { only_one() }\n"),
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        assert ("src.app.run", "src.util.only_one") in self._calls(graph)

    @BOTH
    def test_glob_with_two_candidates_is_ambiguous(self, tmp_path, monkeypatch,
                                                   tree_sitter):
        """`shared` reachable through two globs resolves to neither."""
        self._skip(tree_sitter)
        graph = self._project(tmp_path, {
            "src/lib.rs": "pub mod alpha;\npub mod beta;\npub mod app;\n",
            "src/alpha.rs": "pub fn shared() -> u64 { 1 }\n",
            "src/beta.rs": "pub fn shared() -> u64 { 2 }\n",
            "src/app.rs": ("use crate::alpha::*;\nuse crate::beta::*;\n\n"
                           "pub fn run() -> u64 { shared() }\n"),
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        assert self._calls(graph) == set()

    # -- what must stay silent --------------------------------------------

    @BOTH
    def test_external_crate_import_produces_no_edge(self, tmp_path, monkeypatch,
                                                    tree_sitter):
        self._skip(tree_sitter)
        graph = self._project(tmp_path, {
            "src/lib.rs": "pub mod app;\n",
            "src/app.rs": ("use std::collections::HashMap;\n\n"
                           "pub fn run() {\n"
                           "    let mut m: HashMap<String, u64> = HashMap::new();\n"
                           "    m.insert(\"k\".to_string(), 1);\n}\n"),
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        assert self._calls(graph) == set()

    @BOTH
    def test_bare_path_is_not_treated_as_a_local_module(self, tmp_path, monkeypatch,
                                                        tree_sitter):
        """From the 2018 edition `use util::x` names an external crate."""
        self._skip(tree_sitter)
        graph = self._project(tmp_path, {
            "src/lib.rs": "pub mod util;\npub mod app;\n",
            "src/util.rs": "pub fn helper() -> u64 { 1 }\n",
            "src/app.rs": ("use util::helper;\n\n"
                           "pub fn run() -> u64 { helper() }\n"),
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        assert self._calls(graph) == set()

    @BOTH
    def test_colliding_names_resolve_only_by_full_path(self, tmp_path, monkeypatch,
                                                       tree_sitter):
        self._skip(tree_sitter)
        graph = self._project(tmp_path, {
            "src/lib.rs": "pub mod alpha;\npub mod beta;\npub mod app;\n",
            "src/alpha.rs": "pub fn shared() -> u64 { 1 }\n",
            "src/beta.rs": "pub fn shared() -> u64 { 2 }\n",
            "src/app.rs": ("use crate::alpha::shared;\n\n"
                           "pub fn run() -> u64 { shared() }\n"),
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        calls = self._calls(graph)
        assert ("src.app.run", "src.alpha.shared") in calls
        assert ("src.app.run", "src.beta.shared") not in calls

    @BOTH
    def test_uncalled_import_produces_no_edge(self, tmp_path, monkeypatch,
                                              tree_sitter):
        self._skip(tree_sitter)
        graph = self._project(tmp_path, {
            "src/lib.rs": "pub mod util;\npub mod app;\n",
            "src/util.rs": "pub fn helper() -> u64 { 1 }\n",
            "src/app.rs": "use crate::util::helper;\n\npub fn run() -> u64 { 0 }\n",
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        assert self._calls(graph) == set()

    @BOTH
    def test_unknown_symbol_in_a_project_module_produces_no_edge(
            self, tmp_path, monkeypatch, tree_sitter):
        self._skip(tree_sitter)
        graph = self._project(tmp_path, {
            "src/lib.rs": "pub mod util;\npub mod app;\n",
            "src/util.rs": "pub fn helper() -> u64 { 1 }\n",
            "src/app.rs": ("use crate::util::missing;\n\n"
                           "pub fn run() -> u64 { missing() }\n"),
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        assert self._calls(graph) == set()

    # -- graph hygiene ----------------------------------------------------

    @BOTH
    def test_edge_is_not_duplicated(self, tmp_path, monkeypatch, tree_sitter):
        self._skip(tree_sitter)
        graph = self._project(tmp_path, {
            "src/lib.rs": "pub mod util;\npub mod app;\n",
            "src/util.rs": "pub fn helper() -> u64 { 1 }\n",
            "src/app.rs": ("use crate::util::helper;\n\n"
                           "pub fn run() -> u64 { helper() + helper() + helper() }\n"),
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        pairs = [(e["source"], e["target"])
                 for e in graph["links"] if e["relation"] == "calls"]
        assert pairs.count(("src.app.run", "src.util.helper")) == 1

    @BOTH
    def test_no_call_edge_points_at_an_import_node(self, tmp_path, monkeypatch,
                                                   tree_sitter):
        self._skip(tree_sitter)
        graph = self._project(tmp_path, {
            "src/lib.rs": "pub mod util;\npub mod app;\n",
            "src/util.rs": "pub fn helper() -> u64 { 1 }\n",
            "src/app.rs": ("use crate::util::helper;\nuse std::fmt::Debug;\n"
                           "use crate::util::gone;\n\n"
                           "pub fn run() -> u64 { helper() + gone() }\n"),
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        imports = {n["id"] for n in graph["nodes"] if n["type"] == "import"}
        for e in graph["links"]:
            if e["relation"] == "calls":
                assert e["target"] not in imports

    @BOTH
    def test_no_private_keys_survive_on_edges(self, tmp_path, monkeypatch,
                                              tree_sitter):
        self._skip(tree_sitter)
        graph = self._project(tmp_path, {
            "src/lib.rs": "pub mod util;\npub mod app;\n",
            "src/util.rs": "pub fn helper() -> u64 { 1 }\n",
            "src/app.rs": ("use crate::util::helper;\n\n"
                           "pub fn run() -> u64 { helper() }\n"),
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        for e in graph["links"]:
            assert not any(k.startswith("_") for k in e)

    @BOTH
    def test_intra_file_calls_still_resolve(self, tmp_path, monkeypatch,
                                            tree_sitter):
        self._skip(tree_sitter)
        graph = self._project(tmp_path, {
            "src/lib.rs": "pub mod util;\npub mod app;\n",
            "src/util.rs": "pub fn helper() -> u64 { 1 }\n",
            "src/app.rs": ("use crate::util::helper;\n\n"
                           "fn local() -> u64 { 2 }\n"
                           "pub fn run() -> u64 { helper() + local() }\n"),
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        calls = self._calls(graph)
        assert ("src.app.run", "src.util.helper") in calls
        assert ("src.app.run", "src.app.local") in calls

    @BOTH
    def test_other_languages_are_unaffected(self, tmp_path, monkeypatch,
                                            tree_sitter):
        """The Rust pass sits between Java and TypeScript and must not eat theirs."""
        self._skip(tree_sitter)
        graph = self._project(tmp_path, {
            "src/lib.rs": "pub mod util;\npub mod app;\n",
            "src/util.rs": "pub fn helper() -> u64 { 1 }\n",
            "src/app.rs": ("use crate::util::helper;\n\n"
                           "pub fn run() -> u64 { helper() }\n"),
            "helpers.py": "def helper():\n    return 1\n",
            "main.py": "from helpers import helper\n\n\ndef run():\n    return helper()\n",
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        calls = self._calls(graph)
        assert ("main.run", "helpers.helper") in calls
        assert ("src.app.run", "src.util.helper") in calls

    @BOTH
    def test_function_local_use_resolves(self, tmp_path, monkeypatch, tree_sitter):
        """A `use` inside a body is still an import of the file."""
        self._skip(tree_sitter)
        graph = self._project(tmp_path, {
            "src/lib.rs": "pub mod util;\npub mod app;\n",
            "src/util.rs": "pub fn helper() -> u64 { 1 }\n",
            "src/app.rs": ("pub fn run() -> u64 {\n"
                           "    use crate::util::helper;\n    helper()\n}\n"),
        }, tree_sitter=tree_sitter, monkeypatch=monkeypatch)
        assert ("src.app.run", "src.util.helper") in self._calls(graph)


class TestGoCrossFileCallResolution:
    """`calls` edges resolved across Go packages by index_project."""

    def _project(self, tmp_path: Path, files: dict[str, str]) -> dict:
        for name, source in files.items():
            path = tmp_path / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(source, encoding="utf-8")
        return index_project(tmp_path)

    def _calls(self, graph: dict) -> set[tuple[str, str]]:
        return {(e["source"], e["target"])
                for e in graph["links"] if e["relation"] == "calls"}

    AUTH = "package auth\n\nfunc Login(card string) bool { return true }\n"

    # -- aliases ----------------------------------------------------------

    def test_automatic_alias_resolves(self, tmp_path):
        """`import \"x/auth\"` binds the name `auth`."""
        graph = self._project(tmp_path, {
            "auth/auth.go": self.AUTH,
            "pay/pay.go": ('package pay\n\nimport "github.com/p/auth"\n\n'
                           'func Charge(c string) bool { return auth.Login(c) }\n'),
        })
        assert ("pay.pay.Charge", "auth.auth.Login") in self._calls(graph)

    def test_explicit_alias_resolves(self, tmp_path):
        graph = self._project(tmp_path, {
            "auth/auth.go": self.AUTH,
            "pay/pay.go": ('package pay\n\nimport a "github.com/p/auth"\n\n'
                           'func Charge(c string) bool { return a.Login(c) }\n'),
        })
        assert ("pay.pay.Charge", "auth.auth.Login") in self._calls(graph)

    def test_package_name_differing_from_the_directory_resolves(self, tmp_path):
        """A repo named `toml-test` may declare `package tomltest`."""
        graph = self._project(tmp_path, {
            "toml-test/runner.go": ("package tomltest\n\n"
                                    "func NewRunner() int { return 1 }\n"),
            "cmd/app/main.go": ('package main\n\n'
                                'import tomltest "github.com/p/toml-test/v2"\n\n'
                                'func Run() int { return tomltest.NewRunner() }\n'),
        })
        assert ("cmd.app.main.Run", "toml_test.runner.NewRunner") in self._calls(graph)

    # -- dot and side-effect imports --------------------------------------

    def test_dot_import_with_a_single_candidate_resolves(self, tmp_path):
        graph = self._project(tmp_path, {
            "legacy/legacy.go": "package legacy\n\nfunc OnlyHere() int { return 1 }\n",
            "pay/pay.go": ('package pay\n\nimport . "github.com/p/legacy"\n\n'
                           'func Charge() int { return OnlyHere() }\n'),
        })
        assert ("pay.pay.Charge", "legacy.legacy.OnlyHere") in self._calls(graph)

    def test_dot_import_with_two_candidates_is_ambiguous(self, tmp_path):
        graph = self._project(tmp_path, {
            "alpha/alpha.go": "package alpha\n\nfunc Same() int { return 1 }\n",
            "beta/beta.go": "package beta\n\nfunc Same() int { return 2 }\n",
            "pay/pay.go": ('package pay\n\nimport (\n\t. "github.com/p/alpha"\n'
                           '\t. "github.com/p/beta"\n)\n\n'
                           'func Charge() int { return Same() }\n'),
        })
        assert self._calls(graph) == set()

    def test_dot_import_does_not_reach_an_unexported_name(self, tmp_path):
        """Only exported names cross a package boundary in Go."""
        graph = self._project(tmp_path, {
            "legacy/legacy.go": "package legacy\n\nfunc helper() int { return 1 }\n",
            "pay/pay.go": ('package pay\n\nimport . "github.com/p/legacy"\n\n'
                           'func Charge() int { return helper() }\n'),
        })
        assert self._calls(graph) == set()

    def test_side_effect_import_produces_no_edge(self, tmp_path):
        graph = self._project(tmp_path, {
            "auth/auth.go": self.AUTH,
            "pay/pay.go": ('package pay\n\nimport _ "github.com/p/auth"\n\n'
                           'func Charge(c string) bool { return auth.Login(c) }\n'),
        })
        assert self._calls(graph) == set()

    def test_side_effect_import_keeps_its_own_node(self, tmp_path):
        """A blank import must not collide with a real one for the same path."""
        graph = self._project(tmp_path, {
            "auth/auth.go": self.AUTH,
            "pay/pay.go": ('package pay\n\nimport (\n\ta "github.com/p/auth"\n'
                           '\t_ "github.com/p/other"\n)\n\n'
                           'func Charge(c string) bool { return a.Login(c) }\n'),
        })
        labels = sorted(n["label"] for n in graph["nodes"] if n["type"] == "import")
        assert labels == ["github.com/p/auth", "github.com/p/other"]
        assert ("pay.pay.Charge", "auth.auth.Login") in self._calls(graph)

    # -- what must stay silent --------------------------------------------

    def test_stdlib_call_produces_no_edge(self, tmp_path):
        graph = self._project(tmp_path, {
            "pay/pay.go": ('package pay\n\nimport (\n\t"fmt"\n\t"net/http"\n)\n\n'
                           'func Charge() {\n\tfmt.Println("x")\n'
                           '\thttp.Get("y")\n}\n'),
        })
        assert self._calls(graph) == set()

    def test_stdlib_named_like_a_project_package_produces_no_edge(self, tmp_path):
        """A local `json` package must not answer for `encoding/json`."""
        graph = self._project(tmp_path, {
            "json/json.go": "package json\n\nfunc Marshal(v int) int { return v }\n",
            "pay/pay.go": ('package pay\n\nimport "encoding/json"\n\n'
                           'func Charge() int { return json.Marshal(1) }\n'),
        })
        assert self._calls(graph) == set()

    def test_unexported_symbol_across_packages_produces_no_edge(self, tmp_path):
        graph = self._project(tmp_path, {
            "auth/auth.go": "package auth\n\nfunc login() bool { return true }\n",
            "pay/pay.go": ('package pay\n\nimport "github.com/p/auth"\n\n'
                           'func Charge() bool { return auth.login() }\n'),
        })
        assert self._calls(graph) == set()

    def test_unknown_symbol_in_a_project_package_produces_no_edge(self, tmp_path):
        graph = self._project(tmp_path, {
            "auth/auth.go": self.AUTH,
            "pay/pay.go": ('package pay\n\nimport "github.com/p/auth"\n\n'
                           'func Charge() bool { return auth.Missing() }\n'),
        })
        assert self._calls(graph) == set()

    def test_main_package_is_not_importable(self, tmp_path):
        graph = self._project(tmp_path, {
            "cmd/tool/main.go": ("package main\n\nfunc Helper() int { return 1 }\n"),
            "pay/pay.go": ('package pay\n\nimport "github.com/p/cmd/tool"\n\n'
                           'func Charge() int { return tool.Helper() }\n'),
        })
        assert self._calls(graph) == set()

    def test_uncalled_import_produces_no_edge(self, tmp_path):
        graph = self._project(tmp_path, {
            "auth/auth.go": self.AUTH,
            "pay/pay.go": ('package pay\n\nimport "github.com/p/auth"\n\n'
                           'func Charge() int { return 0 }\n'),
        })
        assert self._calls(graph) == set()

    # -- collisions -------------------------------------------------------

    def test_colliding_package_suffix_resolves_only_by_longer_path(self, tmp_path):
        graph = self._project(tmp_path, {
            "internal/auth/auth.go": "package auth\n\nfunc Shared() int { return 1 }\n",
            "vendorish/auth/auth.go": "package auth\n\nfunc Shared() int { return 2 }\n",
            "app/app.go": ('package app\n\nimport "github.com/p/internal/auth"\n\n'
                           'func Run() int { return auth.Shared() }\n'),
        })
        calls = self._calls(graph)
        assert ("app.app.Run", "internal.auth.auth.Shared") in calls
        assert ("app.app.Run", "vendorish.auth.auth.Shared") not in calls

    def test_same_symbol_in_two_packages_resolves_to_the_imported_one(self, tmp_path):
        graph = self._project(tmp_path, {
            "auth/auth.go": self.AUTH,
            "util/util.go": "package util\n\nfunc Login(x string) bool { return false }\n",
            "pay/pay.go": ('package pay\n\nimport "github.com/p/util"\n\n'
                           'func Charge(c string) bool { return util.Login(c) }\n'),
        })
        calls = self._calls(graph)
        assert ("pay.pay.Charge", "util.util.Login") in calls
        assert ("pay.pay.Charge", "auth.auth.Login") not in calls

    # -- packages span files ----------------------------------------------

    def test_package_spread_over_two_files_resolves_from_both(self, tmp_path):
        """A Go package is a directory, not a file."""
        graph = self._project(tmp_path, {
            "multi/one.go": "package multi\n\nfunc First() int { return 1 }\n",
            "multi/two.go": "package multi\n\nfunc Second() int { return 2 }\n",
            "app/app.go": ('package app\n\nimport "github.com/p/multi"\n\n'
                           'func Run() int { return multi.First() + multi.Second() }\n'),
        })
        calls = self._calls(graph)
        assert ("app.app.Run", "multi.one.First") in calls
        assert ("app.app.Run", "multi.two.Second") in calls

    # -- graph hygiene ----------------------------------------------------

    def test_edge_is_not_duplicated(self, tmp_path):
        graph = self._project(tmp_path, {
            "auth/auth.go": self.AUTH,
            "pay/pay.go": ('package pay\n\nimport "github.com/p/auth"\n\n'
                           'func Charge(c string) bool {\n'
                           '\tauth.Login(c)\n\tauth.Login(c)\n'
                           '\treturn auth.Login(c)\n}\n'),
        })
        pairs = [(e["source"], e["target"])
                 for e in graph["links"] if e["relation"] == "calls"]
        assert pairs.count(("pay.pay.Charge", "auth.auth.Login")) == 1

    def test_no_call_edge_points_at_an_import_node(self, tmp_path):
        graph = self._project(tmp_path, {
            "auth/auth.go": self.AUTH,
            "pay/pay.go": ('package pay\n\nimport (\n\t"fmt"\n'
                           '\t"github.com/p/auth"\n\t"github.com/p/absent"\n)\n\n'
                           'func Charge(c string) bool {\n\tfmt.Println(c)\n'
                           '\tabsent.Gone()\n\treturn auth.Login(c)\n}\n'),
        })
        imports = {n["id"] for n in graph["nodes"] if n["type"] == "import"}
        for e in graph["links"]:
            if e["relation"] == "calls":
                assert e["target"] not in imports

    def test_no_private_keys_survive_on_edges(self, tmp_path):
        graph = self._project(tmp_path, {
            "auth/auth.go": self.AUTH,
            "pay/pay.go": ('package pay\n\nimport "github.com/p/auth"\n\n'
                           'func Charge(c string) bool { return auth.Login(c) }\n'),
        })
        for e in graph["links"]:
            assert not any(k.startswith("_") for k in e)

    def test_intra_file_calls_still_resolve(self, tmp_path):
        graph = self._project(tmp_path, {
            "auth/auth.go": self.AUTH,
            "pay/pay.go": ('package pay\n\nimport "github.com/p/auth"\n\n'
                           'type Gateway struct{ n int }\n\n'
                           'func (g *Gateway) Charge(c string) bool {\n'
                           '\tif !auth.Login(c) {\n\t\treturn false\n\t}\n'
                           '\treturn g.finish()\n}\n\n'
                           'func (g *Gateway) finish() bool { return true }\n'),
        })
        calls = self._calls(graph)
        assert ("pay.pay.Gateway.Charge", "auth.auth.Login") in calls
        assert ("pay.pay.Gateway.Charge", "pay.pay.Gateway.finish") in calls

    def test_a_local_variable_shadowing_a_package_name_wins(self, tmp_path):
        """A receiver that is a local value is not the imported package."""
        graph = self._project(tmp_path, {
            "auth/auth.go": self.AUTH,
            "pay/pay.go": ('package pay\n\nimport "github.com/p/auth"\n\n'
                           'type Thing struct{ n int }\n\n'
                           'func (t *Thing) Login(c string) bool { return true }\n\n'
                           'func Charge(c string) bool {\n'
                           '\tauth := &Thing{}\n\treturn auth.Login(c)\n}\n'),
        })
        calls = self._calls(graph)
        assert ("pay.pay.Charge", "pay.pay.Thing.Login") in calls
        assert ("pay.pay.Charge", "auth.auth.Login") not in calls

    def test_other_languages_are_unaffected(self, tmp_path):
        """The Go pass sits before TypeScript's sweeper and must not eat its edges."""
        graph = self._project(tmp_path, {
            "auth/auth.go": self.AUTH,
            "pay/pay.go": ('package pay\n\nimport "github.com/p/auth"\n\n'
                           'func Charge(c string) bool { return auth.Login(c) }\n'),
            "helpers.py": "def helper():\n    return 1\n",
            "main.py": "from helpers import helper\n\n\ndef run():\n    return helper()\n",
        })
        calls = self._calls(graph)
        assert ("main.run", "helpers.helper") in calls
        assert ("pay.pay.Charge", "auth.auth.Login") in calls


class TestReturnTypeResolution:
    """A variable typed by what a function returns, then called on."""

    def _calls(self, tmp_path: Path, name: str, source: str,
               indexer) -> set[tuple[str, str]]:
        path = tmp_path / name
        path.write_text(source, encoding="utf-8")
        _, edges = indexer(path, tmp_path)
        return {(e["source"], e["target"]) for e in edges if e["relation"] == "calls"}

    def _nodes(self, tmp_path: Path, name: str, source: str, indexer) -> dict:
        path = tmp_path / name
        path.write_text(source, encoding="utf-8")
        nodes, _ = indexer(path, tmp_path)
        return {n["id"]: n for n in nodes}

    # -- Go ---------------------------------------------------------------

    def test_go_constructor_types_the_variable(self, tmp_path):
        calls = self._calls(tmp_path, "a.go", (
            "package srv\n"
            "type Server struct{ n int }\n"
            "func NewServer() *Server { return &Server{} }\n"
            "func (s *Server) Start() int { return 1 }\n"
            "func run() int { srv := NewServer(); return srv.Start() }\n"
        ), index_go)
        assert ("a.run", "a.Server.Start") in calls

    def test_go_tuple_return_takes_the_non_error_type(self, tmp_path):
        """`(*Server, error)` is destructured at the assignment, so it binds."""
        calls = self._calls(tmp_path, "a.go", (
            "package srv\n"
            "type Server struct{ n int }\n"
            "func Build() (*Server, error) { return nil, nil }\n"
            "func (s *Server) Start() int { return 1 }\n"
            "func run() int { srv, err := Build(); _ = err; return srv.Start() }\n"
        ), index_go)
        assert ("a.run", "a.Server.Start") in calls

    def test_go_return_type_recorded_on_the_node(self, tmp_path):
        nodes = self._nodes(tmp_path, "a.go", (
            "package srv\n"
            "type Server struct{ n int }\n"
            "func NewServer() *Server { return &Server{} }\n"
        ), index_go)
        assert nodes["a.NewServer"]["return_type"] == "Server"

    def test_go_error_only_return_binds_nothing(self, tmp_path):
        calls = self._calls(tmp_path, "a.go", (
            "package srv\n"
            "type Server struct{ n int }\n"
            "func check() error { return nil }\n"
            "func (s *Server) Start() int { return 1 }\n"
            "func run() { e := check(); e.Start() }\n"
        ), index_go)
        # The call to check() is still an edge; what must not appear is a
        # method resolved through a return type that names no project struct.
        assert ("a.run", "a.check") in calls
        assert ("a.run", "a.Server.Start") not in calls

    # -- Rust -------------------------------------------------------------

    def test_rust_self_return_resolves_to_the_impl_type(self, tmp_path):
        calls = self._calls(tmp_path, "a.rs", (
            "pub struct Engine { pub n: u64 }\n"
            "impl Engine {\n"
            "    pub fn new() -> Self { Engine { n: 0 } }\n"
            "    pub fn run(&self) -> u64 { self.n }\n}\n"
            "pub fn drive() -> u64 { let e = Engine::new(); e.run() }\n"
        ), index_rust)
        assert ("a.drive", "a.Engine.run") in calls

    def test_rust_free_function_returning_a_struct_resolves(self, tmp_path):
        calls = self._calls(tmp_path, "a.rs", (
            "pub struct Engine { pub n: u64 }\n"
            "impl Engine {\n    pub fn run(&self) -> u64 { self.n }\n}\n"
            "pub fn plain() -> Engine { Engine { n: 1 } }\n"
            "pub fn drive() -> u64 { let e = plain(); e.run() }\n"
        ), index_rust)
        assert ("a.drive", "a.Engine.run") in calls

    def test_rust_option_return_records_the_inner_type_but_binds_nothing(self, tmp_path):
        """`Option<Engine>` is an Option: `e.run()` on it does not compile.

        The inner name is kept as metadata, because that is what the value
        ultimately carries, but binding through it would invent an edge the
        compiler rejects — the one case where Go and Rust genuinely differ.
        """
        source = (
            "pub struct Engine { pub n: u64 }\n"
            "impl Engine {\n"
            "    pub fn maybe() -> Option<Engine> { None }\n"
            "    pub fn run(&self) -> u64 { self.n }\n}\n"
            "pub fn drive() -> u64 { let e = Engine::maybe(); 0 }\n"
        )
        nodes = self._nodes(tmp_path, "a.rs", source, index_rust)
        assert nodes["a.Engine.maybe"]["return_type"] == "Engine"
        calls = self._calls(tmp_path, "a.rs", source, index_rust)
        assert ("a.drive", "a.Engine.run") not in calls

    # -- Java -------------------------------------------------------------

    @pytest.mark.skipif(not _JAVA_TS_AVAILABLE, reason="requires the 'java' extra")
    def test_java_declared_type_resolves(self, tmp_path):
        calls = self._calls(tmp_path, "A.java", (
            "public class Server { public int start() { return 1; } }\n"
            "public class Factory {\n"
            "    public Server newServer() { return new Server(); }\n"
            "    public int go() { Server s = newServer(); return s.start(); }\n}\n"
        ), index_java)
        assert ("A.Factory.go", "A.Server.start") in calls

    @pytest.mark.skipif(not _JAVA_TS_AVAILABLE, reason="requires the 'java' extra")
    def test_java_var_inference_resolves(self, tmp_path):
        calls = self._calls(tmp_path, "A.java", (
            "public class Server { public int start() { return 1; } }\n"
            "public class Factory {\n"
            "    public Server newServer() { return new Server(); }\n"
            "    public int go() { var s = newServer(); return s.start(); }\n}\n"
        ), index_java)
        assert ("A.Factory.go", "A.Server.start") in calls

    @pytest.mark.skipif(not _JAVA_TS_AVAILABLE, reason="requires the 'java' extra")
    def test_java_var_from_an_external_call_binds_nothing(self, tmp_path):
        calls = self._calls(tmp_path, "A.java", (
            "public class Server { public int start() { return 1; } }\n"
            "public class Factory {\n"
            "    public int go() { var s = External.make(); return s.start(); }\n}\n"
        ), index_java)
        assert not any(target.endswith(".start") for _, target in calls)

    # -- TypeScript -------------------------------------------------------

    @pytest.mark.skipif(not _TREE_SITTER_AVAILABLE, reason="requires the 'ts' extra")
    def test_typescript_annotated_return_resolves(self, tmp_path):
        calls = self._calls(tmp_path, "a.ts", (
            "export class Client { query(): number { return 1; } }\n"
            "export function createClient(): Client { return new Client(); }\n"
            "export function run(): number { const c = createClient(); return c.query(); }\n"
        ), index_typescript)
        assert ("a.run", "a.Client.query") in calls

    @pytest.mark.skipif(not _TREE_SITTER_AVAILABLE, reason="requires the 'ts' extra")
    def test_typescript_promise_is_unwrapped(self, tmp_path):
        calls = self._calls(tmp_path, "a.ts", (
            "export class Client { query(): number { return 1; } }\n"
            "export async function createClient(): Promise<Client> { return new Client(); }\n"
            "export async function run(): Promise<number> {\n"
            "  const c = await createClient();\n  return c.query();\n}\n"
        ), index_typescript)
        assert ("a.run", "a.Client.query") in calls

    @pytest.mark.skipif(not _TREE_SITTER_AVAILABLE, reason="requires the 'ts' extra")
    def test_typescript_unannotated_return_binds_nothing(self, tmp_path):
        """TypeScript infers the type; a static index must not redo inference."""
        calls = self._calls(tmp_path, "a.ts", (
            "export class Client { query(): number { return 1; } }\n"
            "export function createClient() { return new Client(); }\n"
            "export function run(): number { const c = createClient(); return c.query(); }\n"
        ), index_typescript)
        assert ("a.run", "a.Client.query") not in calls

    # -- what must stay silent --------------------------------------------

    def test_external_return_type_binds_nothing(self, tmp_path):
        calls = self._calls(tmp_path, "a.go", (
            "package srv\n"
            'import "database/sql"\n'
            "func Open() *sql.DB { return nil }\n"
            "func run() { db := Open(); db.Query() }\n"
        ), index_go)
        assert ("a.run", "a.Open") in calls
        assert not any(target.endswith(".Query") for _, target in calls)

    def test_go_reassigned_variable_binds_nothing(self, tmp_path):
        """Two bindings that disagree leave the variable untyped."""
        calls = self._calls(tmp_path, "a.go", (
            "package srv\n"
            "type Server struct{ n int }\n"
            "type Other struct{ n int }\n"
            "func NewServer() *Server { return &Server{} }\n"
            "func NewOther() *Other { return &Other{} }\n"
            "func (s *Server) Start() int { return 1 }\n"
            "func (o *Other) Start() int { return 2 }\n"
            "func run() int {\n"
            "\tsrv := NewServer()\n"
            "\tsrv = NewOther()\n"
            "\treturn srv.Start()\n}\n"
        ), index_go)
        assert ("a.run", "a.Server.Start") not in calls
        assert ("a.run", "a.Other.Start") not in calls

    def test_existing_edges_are_unaffected(self, tmp_path):
        calls = self._calls(tmp_path, "a.go", (
            "package srv\n"
            "type Server struct{ n int }\n"
            "func NewServer() *Server { return &Server{} }\n"
            "func (s *Server) Start() int { return 1 }\n"
            "func run() int { srv := NewServer(); return srv.Start() }\n"
        ), index_go)
        assert ("a.run", "a.NewServer") in calls
        assert ("a.NewServer", "a.Server") in calls


# ---------------------------------------------------------------------------
# Skip rules apply below the project root, never to the folders above it
# ---------------------------------------------------------------------------

class TestSkipRulesAreRootRelative:
    @pytest.mark.parametrize("parent", ["build", "vendor", "dist", "coverage"])
    def test_project_inside_a_skip_named_folder_is_indexed(self, tmp_path, parent):
        root = tmp_path / parent / "myproj"
        (root / "src").mkdir(parents=True)
        (root / "src" / "app.py").write_text("def handler():\n    return 1\n")
        ids = {n["id"] for n in index_project(root)["nodes"]}
        assert "src.app.handler" in ids

    def test_skip_dirs_inside_the_project_are_still_skipped(self, tmp_path):
        root = tmp_path / "build" / "myproj"
        (root / "vendor" / "lib").mkdir(parents=True)
        (root / "vendor" / "lib" / "third.py").write_text("def third():\n    pass\n")
        (root / "app.py").write_text("def mine():\n    pass\n")
        files = {str(p.relative_to(root)) for p in iter_source_files(root)}
        assert files == {"app.py"}

    def test_cli_indexes_a_project_under_build(self, tmp_path):
        root = tmp_path / "build" / "myproj"
        root.mkdir(parents=True)
        (root / "a.py").write_text("def f():\n    return 1\n")
        out = tmp_path / "g.json"
        res = CliRunner().invoke(cli, ["index", str(root), "-o", str(out),
                                       "--ignore-file", "/dev/null"])
        assert res.exit_code == 0, res.output
        assert len(json.loads(out.read_text())["nodes"]) == 2

    def test_zero_nodes_explains_skipped_directories(self, tmp_path):
        root = tmp_path / "proj"
        (root / "vendor" / "pkg").mkdir(parents=True)
        (root / "vendor" / "pkg" / "lib.py").write_text("def lib():\n    pass\n")
        (root / "dist").mkdir()
        (root / "dist" / "bundle.js").write_text("function b() {}\n")
        res = CliRunner().invoke(cli, ["index", str(root), "-o", str(tmp_path / "g.json"),
                                       "--ignore-file", "/dev/null"])
        assert res.exit_code == 0, res.output
        assert "0 nodes" in res.stderr
        assert "vendor" in res.stderr and "dist" in res.stderr
        assert "slurp index" in res.stderr  # says how to index them anyway

    def test_zero_nodes_without_sources_says_so(self, tmp_path):
        root = tmp_path / "empty"
        root.mkdir()
        (root / "notes.txt").write_text("nothing to index\n")
        res = CliRunner().invoke(cli, ["index", str(root), "-o", str(tmp_path / "g.json"),
                                       "--ignore-file", "/dev/null"])
        assert res.exit_code == 0, res.output
        assert "no source files" in res.stderr.lower()


# ---------------------------------------------------------------------------
# Vendored and minified code is not the project's own code
# ---------------------------------------------------------------------------

class TestVendoredAndMinifiedAreSkipped:
    def test_underscore_vendor_directory_is_skipped(self, tmp_path):
        (tmp_path / "pkg" / "_vendor").mkdir(parents=True)
        (tmp_path / "pkg" / "_vendor" / "third.py").write_text("def third():\n    pass\n")
        (tmp_path / "pkg" / "mine.py").write_text("def mine():\n    pass\n")
        files = {p.relative_to(tmp_path).as_posix() for p in iter_source_files(tmp_path)}
        assert files == {"pkg/mine.py"}

    def test_minified_bundles_are_skipped_but_plain_js_is_not(self, tmp_path):
        (tmp_path / "web").mkdir()
        (tmp_path / "web" / "app.js").write_text("function app() { return 1 }\n")
        (tmp_path / "web" / "lib.min.js").write_text("function a(){return 1}\n")
        (tmp_path / "web" / "lib.MIN.JS").write_text("function b(){return 1}\n")
        files = {p.name for p in iter_source_files(tmp_path)}
        assert files == {"app.js"}

    def test_slurp_index_has_no_vis_network_nodes(self):
        graph = index_project(_SLURP_PACKAGE)
        sources = {n.get("source_file", "") for n in graph["nodes"]}
        assert not [s for s in sources if "_vendor" in s or s.endswith(".min.js")]


# ---------------------------------------------------------------------------
# Framework build output is generated, never the project's own source
# ---------------------------------------------------------------------------

_APP_TS = "export function app(): number { return 1 }\n"
_GENERATED_JS = "function generated() { return 1 }\n"


def _indexed_files(root: Path) -> set[str]:
    return {p.relative_to(root).as_posix() for p in iter_source_files(root)}


def _put(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


class TestFrameworkBuildOutputIsSkipped:
    @pytest.mark.parametrize("rel", [
        ".next/server/app/page.js",              # Next.js: next build / next dev
        ".nuxt/components.d.ts",                 # Nuxt: generated app and types
        ".svelte-kit/generated/root.js",         # SvelteKit: generated routes and types
        ".turbo/cache/task.js",                  # Turborepo: task cache
        ".vercel/output/functions/api.func/index.js",  # Vercel: Build Output API
        ".output/server/index.js",               # Nitro (Nuxt 3, SolidStart): production build
        "apps/web/.next/static/chunks/main.js",  # same, inside a monorepo package
    ])
    def test_build_output_is_skipped(self, tmp_path, rel):
        _put(tmp_path, "src/app.ts", _APP_TS)
        _put(tmp_path, rel, _GENERATED_JS)
        assert _indexed_files(tmp_path) == {"src/app.ts"}

    @pytest.mark.parametrize("folder", ["next", "nuxt", "output", "turbo", "vercel",
                                        "svelte-kit", "outputs", "out"])
    def test_source_folders_with_similar_names_are_indexed(self, tmp_path, folder):
        # No dot, or `out` without a Next.js export in it: could be real code.
        _put(tmp_path, f"{folder}/handler.ts", _APP_TS)
        assert _indexed_files(tmp_path) == {f"{folder}/handler.ts"}

    def test_out_holding_a_next_static_export_is_skipped(self, tmp_path):
        _put(tmp_path, "src/app.ts", _APP_TS)
        _put(tmp_path, "out/_next/static/chunks/main.js", _GENERATED_JS)
        _put(tmp_path, "out/sw.js", _GENERATED_JS)
        assert _indexed_files(tmp_path) == {"src/app.ts"}

    def test_only_the_out_that_holds_the_export_is_skipped(self, tmp_path):
        _put(tmp_path, "apps/web/out/_next/static/main.js", _GENERATED_JS)
        _put(tmp_path, "apps/web/out/sw.js", _GENERATED_JS)
        _put(tmp_path, "apps/api/out/handler.ts", _APP_TS)
        assert _indexed_files(tmp_path) == {"apps/api/out/handler.ts"}

    def test_out_is_judged_on_disk_so_the_root_is_needed(self, tmp_path):
        _put(tmp_path, "out/_next/static/main.js", _GENERATED_JS)
        rel = Path("out/_next/static/main.js")
        assert _should_skip(rel, tmp_path)
        # Without the root nothing says what out/ holds: not skipped.
        assert not _should_skip(rel)
        assert _should_skip(Path(".next/server/page.js"))

    def test_index_has_no_build_output_nodes(self, tmp_path):
        _put(tmp_path, "src/app.ts", _APP_TS)
        _put(tmp_path, ".next/server/app/page.js", _GENERATED_JS)
        _put(tmp_path, "out/_next/static/main.js", _GENERATED_JS)
        sources = {n["source_file"] for n in index_project(tmp_path)["nodes"]}
        assert sources == {"src/app.ts"}

    def test_empty_index_names_the_build_directories(self, tmp_path):
        from slurp.indexer import skipped_source_files

        _put(tmp_path, ".next/server/page.js", _GENERATED_JS)
        _put(tmp_path, "out/_next/static/main.js", _GENERATED_JS)
        _put(tmp_path, "out/sw.js", _GENERATED_JS)
        assert skipped_source_files(tmp_path) == {".next": 1, "out": 2}


# ---------------------------------------------------------------------------
# Skipped directories are pruned during the walk, never entered
# ---------------------------------------------------------------------------

def _tricky_tree(root: Path) -> None:
    """Every case the walk must agree on: skip dirs, out/, symlinks, minified."""
    for rel in ("src/app.py", "src/web/page.ts", "src/web/lib.min.js",
                "node_modules/pkg/index.js", "node_modules/pkg/deep/x.js",
                "pkg.egg-info/meta.py", ".next/server/a.js", "apps/web/.nuxt/b.ts",
                "out/_next/static/c.js", "out/sw.js", "tools/out/real.py",
                ".hidden/visible.py", "inner/d.py", "outside/e.py"):
        _put(root, rel, "def f():\n    return 1\n")
    proj_outside = root / "outside"
    (root / "proj").mkdir()
    for rel in ("src", "node_modules", "pkg.egg-info", ".next", "apps", "out", "tools",
                ".hidden", "inner"):
        (root / rel).rename(root / "proj" / rel)
    (root / "proj" / "linkin").symlink_to(root / "proj" / "inner")   # dir link inside
    (root / "proj" / "linkout").symlink_to(proj_outside)             # dir link outside
    (root / "proj" / "filelink.py").symlink_to(proj_outside / "e.py")  # file link outside
    (root / "proj" / "innerlink.py").symlink_to(root / "proj" / "inner" / "d.py")


def _reference_files(root: Path) -> list[Path]:
    """The v1.1.0 algorithm: walk everything with rglob, filter afterwards."""
    from slurp.indexer import _INDEXED_EXTENSIONS

    out, resolved = [], root.resolve()
    for path in sorted(root.rglob("*")):
        if not path.is_file() or _should_skip(path.relative_to(root), root):
            continue
        try:
            path.resolve().relative_to(resolved)
        except ValueError:
            continue
        if path.suffix.lower() in _INDEXED_EXTENSIONS:
            out.append(path)
    return out


class TestSkippedDirectoriesArePruned:
    def test_a_skipped_directory_is_never_opened(self, tmp_path, monkeypatch):
        import os

        _put(tmp_path, "src/app.py", "def f():\n    return 1\n")
        for rel in ("node_modules/a/b/c.js", ".next/server/d.js", "out/_next/e.js",
                    "pkg.egg-info/f.py", "web/.svelte-kit/g.ts"):
            _put(tmp_path, rel, "function g() {}\n")
        opened: list[str] = []
        real_scandir = os.scandir

        def spy(path="."):
            opened.append(Path(path).relative_to(tmp_path).as_posix())
            return real_scandir(path)

        monkeypatch.setattr(os, "scandir", spy)
        assert _indexed_files(tmp_path) == {"src/app.py"}
        assert sorted(opened) == [".", "src", "web"]

    def test_the_files_found_are_exactly_those_of_the_old_walk(self, tmp_path):
        _tricky_tree(tmp_path)
        root = tmp_path / "proj"
        assert list(iter_source_files(root)) == _reference_files(root)
        assert {p.relative_to(root).as_posix() for p in iter_source_files(root)} == {
            "src/app.py", "src/web/page.ts", "tools/out/real.py", ".hidden/visible.py",
            "inner/d.py", "innerlink.py"}

    def test_the_root_itself_may_have_a_skipped_name(self, tmp_path):
        _put(tmp_path, "node_modules/proj/app.py", "def f():\n    return 1\n")
        root = tmp_path / "node_modules" / "proj"
        assert _indexed_files(root) == {"app.py"}


# ---------------------------------------------------------------------------
# No private (_-prefixed) attribute survives into the written graph
# ---------------------------------------------------------------------------

# Every language, each with the import forms whose resolver keeps metadata on
# the import node (_imported_symbols, _go_alias, _java_import, _rust_symbols…).
_ALL_LANGUAGES = {
    "py/util.py": "def helper():\n    return 1\n",
    "py/app.py": "from py.util import helper\n\ndef main():\n    return helper()\n",
    "web/client.ts": "export function send(): number { return 1 }\n",
    "web/use.ts": 'import { send } from "./client"\nimport * as ns from "./client"\n'
                  "export function boot(): number { return send() + ns.send() }\n",
    "web/a.js": 'import { send } from "./client"\nexport function x() { return send() }\n',
    "go.mod": "module example.com/m\n\ngo 1.22\n",
    "auth/auth.go": "package auth\n\nfunc Login() int { return 1 }\n",
    "cmd/main.go": 'package main\n\nimport (\n\t"example.com/m/auth"\n\tal "example.com/m/auth"\n)\n\n'
                   "func run() int { return auth.Login() + al.Login() }\n",
    "java/com/a/Gw.java": "package com.a;\npublic class Gw { public void charge() {} }\n",
    "java/com/b/Use.java": "package com.b;\nimport com.a.Gw;\nimport com.a.*;\n"
                           "public class Use { void run(Gw g) { g.charge(); } }\n",
    "rs/src/lib.rs": "pub mod pay;\nuse crate::pay::Engine;\npub fn run() { Engine::new(); }\n",
    "rs/src/pay.rs": "pub struct Engine;\nimpl Engine { pub fn new() -> Self { Engine } }\n",
    "cs/A.cs": "using System;\nclass A { void Run() {} }\n",
    "rb/a.rb": "require 'json'\ndef run\nend\n",
    "php/a.php": "<?php\nuse Foo\\Bar;\nfunction run() {}\n",
    "kt/a.kt": "import foo.Bar\nfun run() {}\n",
    "sc/a.scala": "import foo.Bar\nobject A { def run() = 1 }\n",
    "sw/a.swift": "import Foundation\nfunc run() {}\n",
    "c/a.c": "#include <stdio.h>\nint run(void) { return 1; }\n",
    "cpp/a.cpp": "#include <vector>\nint run() { return 1; }\n",
    "lua/a.lua": "local m = require('m')\nfunction run() end\n",
    "ex/a.ex": "defmodule A do\n  alias Foo.Bar\n  def run, do: 1\nend\n",
    "ps/a.ps1": "Import-Module Foo\nfunction Invoke-Run { 1 }\n",
}


def _private_keys(graph: dict) -> set[str]:
    return ({k for n in graph["nodes"] for k in n if k.startswith("_")}
            | {k for e in graph["links"] for k in e if k.startswith("_")})


class TestNoPrivateAttributesInOutput:
    @pytest.fixture
    def polyglot(self, tmp_path):
        root = tmp_path / "poly"
        for rel, text in _ALL_LANGUAGES.items():
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        return root

    def test_index_project_output_has_no_private_keys(self, polyglot):
        graph = index_project(polyglot)
        assert _private_keys(graph) == set()
        # Resolution still happened before the metadata was dropped.
        assert sum(1 for e in graph["links"] if e["relation"] == "calls") >= 5

    def test_cli_output_has_no_private_keys(self, polyglot, tmp_path):
        out = tmp_path / "graph.json"
        res = CliRunner().invoke(cli, ["index", str(polyglot), "-o", str(out),
                                       "--ignore-file", "/dev/null"])
        assert res.exit_code == 0, res.output
        assert _private_keys(json.loads(out.read_text())) == set()

    def test_smart_fast_path_output_has_no_private_keys(self, polyglot, tmp_path):
        import subprocess

        for args in (["init", "-q"], ["config", "user.email", "t@t"],
                     ["config", "user.name", "t"], ["add", "-A"], ["commit", "-qm", "x"]):
            subprocess.run(["git", "-C", str(polyglot), *args], check=True, capture_output=True)
        out = tmp_path / "graph.json"
        base = ["index", str(polyglot), "-o", str(out), "--ignore-file", "/dev/null"]
        assert CliRunner().invoke(cli, base).exit_code == 0
        use = polyglot / "web" / "use.ts"
        use.write_text(use.read_text().replace("send() + ns.send()", "ns.send() + send()"))
        res = CliRunner().invoke(cli, [*base, "--smart"])
        assert res.exit_code == 0, res.output
        assert "Full index needed" not in res.output  # the fast path ran
        assert _private_keys(json.loads(out.read_text())) == set()


# ---------------------------------------------------------------------------
# The walk that the v1.3 manifest records: directories with their mtimes
# ---------------------------------------------------------------------------

class TestSourceTreeWalk:
    def test_files_are_those_of_iter_source_files(self, tmp_path):
        from slurp.indexer import walk_source_tree

        _tricky_tree(tmp_path)
        root = tmp_path / "proj"
        _dirs, files = walk_source_tree(root)
        assert files == list(iter_source_files(root))

    def test_dirs_are_the_walked_ones_with_their_mtimes(self, tmp_path):
        import os

        from slurp.indexer import walk_source_tree

        _tricky_tree(tmp_path)
        root = tmp_path / "proj"
        dirs, _files = walk_source_tree(root)
        assert set(dirs) == {"", "src", "src/web", "apps", "apps/web", "out", "tools",
                             "tools/out", ".hidden", "inner"} - {"out"}
        for rel, mtime in dirs.items():
            assert mtime == os.stat(root / rel).st_mtime_ns

    def test_a_directory_is_stat_before_it_is_listed(self, tmp_path, monkeypatch):
        # A file created between the listing and the stat would bump the mtime
        # the manifest records and never be noticed as new.
        import os

        from slurp import indexer

        _put(tmp_path, "a.py", "x = 1\n")
        calls: list[str] = []
        real_stat, real_scandir = os.stat, os.scandir
        monkeypatch.setattr(indexer.os, "stat",
                            lambda p, *a, **k: (calls.append(f"stat {p}"),
                                                real_stat(p, *a, **k))[1])
        monkeypatch.setattr(indexer.os, "scandir",
                            lambda p=".": (calls.append(f"scandir {p}"), real_scandir(p))[1])
        indexer.walk_source_tree(tmp_path)
        assert calls[:2] == [f"stat {tmp_path}", f"scandir {tmp_path}"]

    def test_listing_one_directory_matches_the_walk(self, tmp_path):
        from slurp.indexer import list_source_dir, walk_source_tree

        _tricky_tree(tmp_path)
        root = tmp_path / "proj"
        dirs, files = walk_source_tree(root)
        for rel in dirs:
            listed = list_source_dir(root, rel)
            assert listed is not None
            _mtime, subdirs, here = listed
            expected_files = [p for p in files
                              if p.parent == (root / rel if rel else root)]
            assert here == expected_files
            children = {d for d in dirs
                        if d and (d.rsplit("/", 1)[0] if "/" in d else "") == rel}
            assert {f"{rel}/{s}" if rel else s for s in subdirs} == children

    def test_a_missing_directory_lists_as_none(self, tmp_path):
        from slurp.indexer import list_source_dir

        assert list_source_dir(tmp_path, "gone") is None

    def test_index_project_can_take_the_files_to_index(self, tmp_path):
        _put(tmp_path, "a.py", "def a():\n    return 1\n")
        _put(tmp_path, "b.py", "def b():\n    return 2\n")
        graph = index_project(tmp_path, files=[tmp_path / "a.py"])
        assert {n["source_file"] for n in graph["nodes"]} == {"a.py"}


class TestParserForExtension:
    def test_python_is_ast_and_go_is_regex(self):
        from slurp.indexer import parser_for_extension

        assert parser_for_extension(".py") == "ast"
        assert parser_for_extension(".go") == "regex"
        assert parser_for_extension(".lua") == "regex"

    def test_typescript_follows_the_grammar(self, monkeypatch):
        from slurp import indexer

        monkeypatch.setattr(indexer, "_TREE_SITTER_AVAILABLE", True)
        assert indexer.parser_for_extension(".tsx") == "tree-sitter"
        monkeypatch.setattr(indexer, "_TREE_SITTER_AVAILABLE", False)
        assert indexer.parser_for_extension(".tsx") == "regex fallback"
