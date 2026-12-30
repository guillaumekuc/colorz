"""Which names a piece of code gives, and whether they read well."""
import ast

SHORTEST = 3
SHORT_NAMES = {"id", "up"}
TERSE_WORDS = {
    "abs", "acc", "arr", "btn", "cfg", "cmd", "cnt", "col", "ctx", "cur", "desc", "dest", "dir",
    "dist", "dst", "elm", "err", "evt", "ext", "fmt", "idx", "img", "lab", "lay", "len", "msg",
    "num", "obj", "opt", "opts", "orig", "pal", "pos", "prev", "pts", "rad", "ref", "rel", "req",
    "res", "sel", "src", "str", "sub", "tmp", "tri", "val", "win",
}
BOOLEAN_PREFIXES = ("is_", "has_")
DEFINITIONS = (ast.FunctionDef, ast.ClassDef, ast.Import, ast.ImportFrom)


def bound_names(node):
    """The names this node gives: definitions, arguments and assigned variables."""
    if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
        return [node.name]
    if isinstance(node, ast.arg):
        return [node.arg]
    if isinstance(node, ast.alias):
        return [node.asname] if node.asname else []
    if isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign, ast.For, ast.comprehension)):
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]

        return [name for target in targets for name in target_names(target)]

    return []


def target_names(target):
    if isinstance(target, ast.Name):
        return [target.id]
    if isinstance(target, ast.Attribute):
        return [target.attr]
    if isinstance(target, ast.Starred):
        return target_names(target.value)
    if isinstance(target, (ast.Tuple, ast.List)):
        return [name for element in target.elts for name in target_names(element)]

    return []


def is_variable(name):
    return not name.isupper()


def is_descriptive(name):
    bare_name = name.strip("_")
    if not bare_name or bare_name in SHORT_NAMES:
        return True

    words = bare_name.lower().split("_")

    return len(bare_name) >= SHORTEST and not TERSE_WORDS.intersection(words)


def is_boolean(value):
    if isinstance(value, ast.Constant):
        return isinstance(value.value, bool)
    if isinstance(value, ast.UnaryOp):
        return isinstance(value.op, ast.Not)
    if isinstance(value, ast.BoolOp):
        return all(is_boolean(part) for part in value.values)

    return isinstance(value, ast.Compare)


def boolean_names(node):
    """The names given to a value seen to be true or false."""
    if isinstance(node, ast.Assign) and is_boolean(node.value):
        return bound_names(node)
    if not isinstance(node, ast.arguments):
        return []

    positional = node.posonlyargs + node.args
    with_default = positional[len(positional) - len(node.defaults):]
    pairs = [*zip(with_default, node.defaults), *zip(node.kwonlyargs, node.kw_defaults)]

    return [argument.arg for argument, default in pairs if is_boolean(default)]


def has_boolean_prefix(name):
    return name.lower().lstrip("_").startswith(BOOLEAN_PREFIXES)
