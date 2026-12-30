"""The coding QC rules a tool can check, on Python's own syntax tree (nothing to install).

Left to a review by hand: comments say why, patterns are named.
"""
import ast
import fnmatch
import os
import typing

from . import names

FUNCTION_LINES = 60
FILE_LINES = 1000
NESTING = 2
CHECKED_FOLDERS = ("pykrita", "style", "tests")
PACKAGES = ("PyQt5", "colorz", "panel", "style")     # whose modules are imported by name
FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
BLOCKS = (ast.If, ast.For, ast.While, ast.With, ast.Try)
EXITS = (ast.Return, ast.Raise, ast.Continue, ast.Break)


class Violation(typing.NamedTuple):
    path: str
    line: int
    rule: str
    message: str


def is_guard(statement):
    return (isinstance(statement, ast.If) and not statement.orelse
            and isinstance(statement.body[-1], (ast.Return, ast.Raise)))


def is_docstring(statement):
    return isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Constant)


def is_elif(statement, parent):
    """An elif is an If alone in the else of another, at the same column."""
    return (isinstance(parent, ast.If) and isinstance(statement, ast.If)
            and parent.orelse == [statement] and statement.col_offset == parent.col_offset)


class Checker:
    """Goes through one file; every rule adds what it finds to violations."""

    def __init__(self, path, source):
        self.path = path
        self.lines = source.splitlines()
        self.tree = ast.parse(source)
        self.violations = []

    def report(self, node, rule, message):
        self.violations.append(Violation(self.path, getattr(node, "lineno", 1), rule, message))

    def check(self):
        self._check_file_length()
        self._check_module_state()
        for node in ast.walk(self.tree):
            self._check_names(node)
            self._check_booleans(node)
            self._check_import(node)
            self._check_index(node)
            self._check_own_line(node)
            self._check_exits(node)
            if isinstance(node, FUNCTIONS):
                self._check_function_length(node)
                self._check_function_blocks(node)
                self._check_nesting(node, node, 0)

        return sorted(self.violations, key=lambda found: found.line)

    def _check_file_length(self):
        if len(self.lines) > FILE_LINES:
            self.report(self.tree, "granular-files", "%d lines" % len(self.lines))

    def _check_module_state(self):
        variables = [statement for statement in self.tree.body
                     if not isinstance(statement, names.DEFINITIONS)]
        for statement in variables:
            for name in filter(names.is_variable, names.bound_names(statement)):
                self.report(statement, "no-globals", "module variable '%s'" % name)
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Global):
                self.report(node, "no-globals", "global " + ", ".join(node.names))

    def _check_names(self, node):
        for name in names.bound_names(node):
            if not names.is_descriptive(name):
                self.report(node, "descriptive-names", "'%s'" % name)

    def _check_booleans(self, node):
        for name in names.boolean_names(node):
            if not names.has_boolean_prefix(name):
                self.report(node, "boolean-prefix", "'%s' should start with is_ / has_" % name)

    def _check_import(self, node):
        if not isinstance(node, ast.ImportFrom):
            return

        if node.module and node.module not in PACKAGES:
            self.report(node, "whole-imports", "from %s: import the module" % node.module)

    def _check_index(self, node):
        """[0] or [2] stands for a field; [-1] is the end of a sequence."""
        if not isinstance(node, ast.Subscript) or not isinstance(node.slice, ast.Constant):
            return

        if isinstance(node.slice.value, int):
            self.report(node, "named-fields", ast.unparse(node))

    def _check_own_line(self, node):
        body = getattr(node, "body", None)
        if not isinstance(body, list) or not body:
            return

        first_statement, *_others = body
        if first_statement.lineno == getattr(node, "lineno", 0):
            self.report(node, "explicit-blocks", "body on the line of its condition")

    def _check_exits(self, node):
        if isinstance(node, ast.If) and node.orelse and isinstance(node.body[-1], EXITS):
            self.report(node, "guard-clauses", "else after an exit")

    def _check_function_length(self, function):
        length = function.end_lineno - function.lineno + 1
        if length > FUNCTION_LINES:
            self.report(function, "tiny-functions", "%s: %d lines" % (function.name, length))

    def _check_function_blocks(self, function):
        """A blank line after the guard clauses, and one before the final return."""
        body = [statement for statement in function.body if not is_docstring(statement)]
        guards = 0
        while guards < len(body) and is_guard(body[guards]):
            guards += 1
        if 0 < guards < len(body):
            self._check_gap(body[guards - 1], body[guards], "after the guard clauses")
        if len(body) > 1 and isinstance(body[-1], ast.Return) and guards < len(body) - 1:
            self._check_gap(body[-2], body[-1], "before the return")

    def _check_gap(self, statement, following, place):
        between = self.lines[statement.end_lineno:following.lineno - 1]
        if all(line.strip() for line in between):
            self.report(following, "function-blocks", "no blank line " + place)

    def _check_nesting(self, function, parent, depth):
        children = [child for child in ast.iter_child_nodes(parent)
                    if not isinstance(child, FUNCTIONS)]
        for child in children:
            is_deeper = isinstance(child, BLOCKS) and not is_elif(child, parent)
            child_depth = depth + is_deeper
            if is_deeper and child_depth > NESTING:
                self.report(child, "guard-clauses", "nested %d deep" % child_depth)
            self._check_nesting(function, child, child_depth)


def python_files(folder):
    for parent, _folders, file_names in os.walk(folder):
        for file_name in fnmatch.filter(sorted(file_names), "*.py"):
            yield os.path.join(parent, file_name)


def default_folders(repository):
    return [os.path.join(repository, folder) for folder in CHECKED_FOLDERS]


def check_folders(folders):
    paths = [path for folder in folders for path in python_files(folder)]
    violations = []
    for path in paths:
        with open(path, encoding="utf-8") as source_file:
            violations += Checker(path, source_file.read()).check()

    return violations
