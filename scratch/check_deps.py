import os
import ast
import sys
import importlib.util

src_dir = r"src"
imported_modules = set()

for root, dirs, files in os.walk(src_dir):
    for f in files:
        if f.endswith(".py"):
            p = os.path.join(root, f)
            with open(p, "r", encoding="utf-8", errors="ignore") as fp:
                try:
                    tree = ast.parse(fp.read(), filename=p)
                except Exception:
                    continue
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        for alias in node.names:
                            imported_modules.add(alias.name.split(".")[0])
                    elif isinstance(node, ast.ImportFrom):
                        if node.module:
                            imported_modules.add(node.module.split(".")[0])

stdlib = getattr(sys, "stdlib_module_names", set())
external = sorted([m for m in imported_modules if m not in stdlib and m != "koko"])

print("Checking external packages with find_spec:")
for m in external:
    spec = importlib.util.find_spec(m)
    if spec is None:
        print(f"  [MISSING] {m}")
    else:
        print(f"  [OK] {m}")
