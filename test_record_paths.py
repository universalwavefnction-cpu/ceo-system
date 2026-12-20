"""The door merges a record path that moved on main during a passed check without checking again, so no kernel file
may read one. The guard reads the kernel's Python and public.txt as text and runs none of it.

It sees only constant `/` chains from the kernel's own folder: a name assigned from `__file__` (`parents[n]` too;
plain, chained or annotated; every value a name takes in any scope),
`KERNEL` imported by name or `*` from the kernel's modules (ceo.py) or from test_door (the folder), and `ceo.KERNEL`.
It cannot see a reader that walks the whole folder or reads through git. Those five were checked by hand:
test_bootstrap (clones the checkout, runs a scratch project), test_project_restart (copies routines/ and tools/, opens
no night note), test_publish (exports public.txt's files only), test_fleet (links the checkout, its board runs on the
example projects), and the top-level globs of *.py and test_*.py and copies of tools/ (test_score, test_bug_door),
which match no record."""
import ast
import posixpath
import unittest
from pathlib import Path

from ceo_door import is_record

ROOT = Path(__file__).resolve().parent
HOME = "/kernel"  # the kernel's folder, as the chains below resolve it
IMPORTED = {"test_door": HOME, "test_door_fix": HOME, "test_suite_once": HOME}  # their KERNEL is the folder


MODULES = object()  # key in names: module name -> the path its KERNEL names


def kernels(module):
    """The path a kernel module's KERNEL names, or None for any other module."""
    return IMPORTED.get(module) or (HOME + "/ceo.py" if module == "ceo" or module.startswith("ceo_") else None)


def inside(path):
    return path if path and (path == HOME or path.startswith(HOME + "/")) else None


def each(paths, step):
    """Every kernel path step makes of paths: a name bound twice, as a global and a local, names both."""
    return {made for made in map(step, paths) if made}


def resolve(node, names):
    """Every kernel path a constant chain may name: empty for none."""
    if isinstance(node, ast.Name):
        return names.get(node.id, set())
    if isinstance(node, ast.Attribute):
        if isinstance(node.value, ast.Name) and node.attr == "KERNEL" and node.value.id in names[MODULES]:
            return {names[MODULES][node.value.id]}
        if node.attr != "parent":
            return set()
        return each(resolve(node.value, names), lambda base: inside(posixpath.dirname(base)))
    if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Attribute) and node.value.attr == "parents":
        up = node.slice
        if not (isinstance(up, ast.Constant) and isinstance(up.value, int) and up.value >= 0):
            return set()
        def climb(base):
            for _ in range(up.value + 1):
                base = posixpath.dirname(base)
            return inside(base)
        return each(resolve(node.value.value, names), climb)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div) and isinstance(node.right, ast.Constant):
        if not isinstance(node.right.value, str):
            return set()
        step = node.right.value
        return each(resolve(node.left, names), lambda base: inside(posixpath.normpath(posixpath.join(base, step))))
    if isinstance(node, ast.Call):
        func, args = node.func, node.args
        path_class = (isinstance(func, ast.Name) and func.id in ("Path", "PurePath")
                      or isinstance(func, ast.Attribute) and func.attr in ("Path", "PurePath")
                      and isinstance(func.value, ast.Name) and func.value.id == "pathlib")
        if path_class:
            return resolve(args[0], names) if len(args) == 1 else set()
        if isinstance(func, ast.Attribute):
            if func.attr == "dirname" and len(args) == 1:
                return each(resolve(args[0], names), lambda base: inside(posixpath.dirname(base)))
            bases = resolve(func.value, names)
            if func.attr in ("resolve", "absolute") and not args:
                return bases
            if func.attr == "with_name" and len(args) == 1 and isinstance(args[0], ast.Constant):
                return each(bases, lambda base: inside(posixpath.join(posixpath.dirname(base), args[0].value)))
            if func.attr == "joinpath" and all(isinstance(a, ast.Constant) for a in args):
                steps = [a.value for a in args]
                return each(bases, lambda base: inside(posixpath.normpath(posixpath.join(base, *steps))))
    return set()


def bindings(node):
    """(target name, value) for each plain, chained or annotated assignment to a name."""
    if isinstance(node, ast.Assign):
        return [(target.id, node.value) for target in node.targets if isinstance(target, ast.Name)]
    if isinstance(node, (ast.AnnAssign, ast.NamedExpr)) and isinstance(node.target, ast.Name) and node.value:
        return [(node.target.id, node.value)]
    return []


def named(path):
    """Every record path the file at `path` names under the kernel's own folder."""
    tree = ast.parse(path.read_bytes(), str(path))
    names = {"__file__": {f"{HOME}/{path.relative_to(ROOT).as_posix()}"}, MODULES: {}}
    for node in ast.walk(tree):  # from ceo import KERNEL, from ceo_base import *, import ceo
        if isinstance(node, ast.ImportFrom) and node.module and node.level == 0 and kernels(node.module):
            for alias in node.names:
                if alias.name in ("KERNEL", "*"):
                    names.setdefault(alias.asname or "KERNEL", set()).add(kernels(node.module))
        if isinstance(node, ast.Import):
            for alias in node.names:
                if kernels(alias.name):
                    names[MODULES][alias.asname or alias.name] = kernels(alias.name)
    bound = None
    while bound != sum(map(len, names.values())):  # every value a name takes in any scope, chains of chains too
        bound = sum(map(len, names.values()))
        for node in ast.walk(tree):
            for name, value in bindings(node):
                made = resolve(value, names)
                if made:
                    names.setdefault(name, set()).update(made)
    found = set()
    for node in ast.walk(tree):
        values = resolve(node, names) if isinstance(node, (ast.BinOp, ast.Call, ast.Attribute)) else ()
        found |= {value[len(HOME) + 1:] for value in values if value != HOME and is_record(value[len(HOME) + 1:])}
    return found


class RecordPaths(unittest.TestCase):
    def test_test_inputs_under_record_folders_require_a_check(self):
        for path in ("orders/README.md", "bugs/2/repro.sh", "bugs/217/repro.sh", "bugs/219/repro.sh", "bugs/221/repro.sh",
                     "bugs/223/repro.sh", "bugs/225/repro.sh", "bugs/227/repro.sh", "bugs/228/repro.sh",
                     "bugs/229/repro.sh", "bugs/244/repro.sh"):
            with self.subTest(path=path):
                self.assertFalse(is_record(path))
                self.assertTrue(is_record(path + ".bak"))
        for path in ("bugs/219.md", "bugs/219/report.txt", "orders/980-other.md"):
            with self.subTest(path=path):
                self.assertTrue(is_record(path))

    def test_no_kernel_file_names_a_record_path(self):
        files = [*ROOT.glob("*.py"), *ROOT.glob("tools/*.py"), *ROOT.glob("ears/*.py")]
        found = {f"{path.relative_to(ROOT)} names {record}" for path in files for record in named(path)}
        listed = [line.strip() for line in (ROOT / "public.txt").read_text().splitlines()]  # as publish strips it
        found |= {f"public.txt ships {line}" for line in listed if line and not line.startswith("#") and is_record(line)}
        self.assertFalse(found, "a record path is read by the kernel, so the door would merge it unchecked:\n"
                         + "\n".join(sorted(found)))


if __name__ == "__main__":
    unittest.main()
