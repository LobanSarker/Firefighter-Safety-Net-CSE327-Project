"""Keeps the folder structure honest (see dashboards/README.md, "Rules of the road").

These tests read the source code, not the running site. They fail when code is put in
the wrong kind of file, so the structure stays easy to follow as the project grows.
"""
import ast
from pathlib import Path

from django.test import SimpleTestCase

APP = Path(__file__).resolve().parent.parent
FEATURES = ("accounts", "admin_panel", "alerts", "chat", "devices", "incidents", "mobile", "monitoring", "public", "sites")
# Calls that change the database.
WRITE_CALLS = {"save", "create", "bulk_create", "update", "delete", "get_or_create", "update_or_create"}


def python_files(*folders):
    for folder in folders:
        yield from sorted((APP / folder).glob("*.py"))


def imported_modules(path):
    """Every module a file imports, written as dotted names relative to the app (".core.access")."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            prefix = "." * node.level + (node.module or "")
            names.append(prefix)
            names.extend(f"{prefix}.{alias.name}" if node.module else f"{prefix}{alias.name}" for alias in node.names)
        elif isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
    return names


def called_methods(path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return {node.func.attr for node in ast.walk(tree) if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)}


def relative(path):
    return path.relative_to(APP).as_posix()


class ArchitectureTests(SimpleTestCase):
    def test_core_does_not_depend_on_features(self):
        for path in python_files("core"):
            for module in imported_modules(path):
                with self.subTest(file=relative(path), imports=module):
                    self.assertFalse(any(module.startswith(f"..{feature}") for feature in FEATURES))

    def test_queries_and_rules_never_change_data(self):
        for path in python_files(*FEATURES):
            if path.name in ("queries.py", "rules.py") or path.name == "documents.py":
                with self.subTest(file=relative(path)):
                    self.assertFalse(called_methods(path) & WRITE_CALLS)

    def test_rules_do_not_query_the_database(self):
        for path in python_files(*FEATURES):
            if path.name == "rules.py":
                with self.subTest(file=relative(path)):
                    self.assertNotIn(".objects", path.read_text(encoding="utf-8"))

    def test_only_core_audit_writes_audit_events(self):
        for path in APP.rglob("*.py"):
            if "migrations" in path.parts or "tests" in path.parts or "management" in path.parts:
                continue
            if relative(path) == "core/audit.py":
                continue
            with self.subTest(file=relative(path)):
                self.assertNotIn("AuditEvent.objects.create", path.read_text(encoding="utf-8"))

    def test_views_and_apis_leave_saving_to_actions(self):
        """Pages and JSON endpoints read the request and reply; actions.py does the saving."""
        for path in python_files(*FEATURES):
            if path.name in ("views.py", "api.py"):
                source = path.read_text(encoding="utf-8")
                with self.subTest(file=relative(path)):
                    self.assertNotIn("transaction.atomic", source)
                    self.assertFalse(called_methods(path) & (WRITE_CALLS - {"update"}))

    def test_lower_layers_never_import_pages(self):
        """actions/queries/rules must not depend on views, APIs or HTTP requests."""
        for path in python_files(*FEATURES):
            if path.name in ("actions.py", "queries.py", "rules.py", "deadlines.py", "readings.py"):
                for module in imported_modules(path):
                    with self.subTest(file=relative(path), imports=module):
                        self.assertFalse(module.endswith((".views", ".api")) or ".views." in module or ".api." in module)
                        self.assertFalse(module.startswith("django.http"))

    def test_role_names_are_not_typed_by_hand(self):
        """Use core.roles.Role instead of typing "Duty operator" etc. in feature code."""
        role_texts = ('"Owner / manager"', '"Duty operator"', '"Security guard"', '"Station officer"',
                      '"Firefighter"', '"Platform admin"')
        for path in python_files(*FEATURES):
            source = path.read_text(encoding="utf-8")
            with self.subTest(file=relative(path)):
                self.assertFalse([text for text in role_texts if text in source])
