#!/usr/bin/env python3
"""Bundle a Homebrew bottle's Mach-O binaries so they resolve inside our app.

Rebases @@HOMEBREW_PREFIX@@/@@HOMEBREW_CELLAR@@ placeholders onto
@executable_path/@loader_path, copies any missing dependency dylibs from the
provided dependency trees or /opt/homebrew, fixes nested loader paths, and
ad-hoc re-signs every binary (macOS kills modified, still-signed executables).

Usage:
  bundle-macho-tree.py ROOT [--dep-tree DIR ...] [--python-framework]

ROOT is the runtime directory (contains bin/ and lib/).
"""
from __future__ import annotations

import argparse
import os
import pathlib
import re
import shutil
import subprocess
import sys

PREFIX_PLACEHOLDER = "@@HOMEBREW_PREFIX@@/opt/"
CELLAR_PLACEHOLDER = "@@HOMEBREW_CELLAR@@/"


def macho_files(root: pathlib.Path) -> list[pathlib.Path]:
    candidates = []
    if "--python-framework" in sys.argv:
        candidates = [p for p in root.rglob("*") if p.is_file()]
    else:
        for pattern in ("bin/*", "lib/*.dylib", "lib/postgresql/*.dylib"):
            candidates += list(root.glob(pattern))
    out = []
    for path in candidates:
        info = subprocess.run(
            ["file", str(path)], capture_output=True, text=True
        ).stdout
        if "Mach-O" in info:
            out.append(path)
    return out


def deps(path: pathlib.Path) -> list[str]:
    out = subprocess.run(
        ["otool", "-L", str(path)], capture_output=True, text=True
    ).stdout
    return [line.strip().split()[0] for line in out.splitlines()[1:] if line.strip()]


def copy_dependency(name: str, package: str, root: pathlib.Path,
                    dep_trees: list[pathlib.Path]) -> bool:
    target = root / "lib" / name
    if target.exists():
        return True
    candidates = []
    for tree in dep_trees:
        candidates += list(tree.rglob(name))
    opt = pathlib.Path("/opt/homebrew/opt") / package / "lib" / name
    candidates.append(opt)
    # versioned installs such as icu4c@79
    candidates += list(pathlib.Path("/opt/homebrew/opt").glob(f"{package}@*/lib/{name}"))
    for candidate in candidates:
        if candidate.is_file():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(candidate, target)
            return True
    return False


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=pathlib.Path)
    parser.add_argument("--dep-tree", action="append", default=[], type=pathlib.Path)
    parser.add_argument("--python-framework", action="store_true")
    args = parser.parse_args()
    root = args.root.resolve()

    files = macho_files(root)
    # First pass: make sure every referenced dependency is present locally.
    pending = True
    rounds = 0
    while pending and rounds < 6:
        pending = False
        rounds += 1
        for path in files:
            for dep in deps(path):
                if dep.startswith(PREFIX_PLACEHOLDER):
                    rest = dep[len(PREFIX_PLACEHOLDER):]
                    package, _, name = rest.partition("/lib/")
                    name = name.split(" (")[0]
                    if copy_dependency(name, package, root, args.dep_tree):
                        new = root / "lib" / name
                        if new.is_file() and new not in files:
                            files.append(new)
                        pending = True
    print(f"macho files: {len(files)}")

    # Some dependencies are already relative in the bottle but simply absent
    # from our tree (e.g. libicuuc -> libicudata). Copy them in, then repeat the
    # load-command pass so their own references are rebased too.
    pending = True
    rounds = 0
    while pending and rounds < 6:
        pending = False
        rounds += 1
        for path in files:
            real = path.resolve()
            for dep in deps(real):
                if dep.startswith("@loader_path/"):
                    rest = dep[len("@loader_path/"):]
                    if rest.startswith("../"):
                        continue
                elif dep.startswith("@executable_path/../lib/"):
                    rest = dep[len("@executable_path/../lib/"):]
                elif dep.startswith("@rpath/"):
                    # Some bottles (libwebp → libsharpyuv) reference a sibling
                    # through an rpath instead of a loader path.
                    rest = dep[len("@rpath/"):]
                elif dep.startswith("/opt/homebrew/") or dep.startswith("/usr/local/"):
                    # absolute reference from a copied dependency
                    base = pathlib.PurePosixPath(dep).name
                    target_dir = (root / "lib" if path.relative_to(root).as_posix().startswith("bin/")
                                  else path.parent)
                    target = target_dir / base
                    if not target.exists():
                        hits = list(pathlib.Path("/opt/homebrew/opt").glob(f"*/lib/{base}"))
                        if hits:
                            target_dir.mkdir(parents=True, exist_ok=True)
                            shutil.copy2(hits[0], target)
                            # The copy has its own references (libbrotlidec ->
                            # libbrotlicommon); without this the next round never
                            # sees them and the tree keeps an absolute Homebrew
                            # path, so the app only runs on a machine with
                            # Homebrew installed.
                            if target.is_file() and target not in files:
                                files.append(target)
                        elif not path.parent.joinpath(base).exists():
                            continue
                    pending = True
                    continue
                else:
                    continue
                if "/" in rest:
                    continue
                rel_root = path.relative_to(root).as_posix()
                if rel_root.startswith("bin/"):
                    # Binaries' real load context is ../lib, never their own dir.
                    target_dir = root / "lib"
                elif rel_root.startswith("lib/postgresql/"):
                    target_dir = root / "lib" / "postgresql"
                else:
                    target_dir = path.parent
                expected = target_dir / rest
                if expected.exists():
                    continue
                source = None
                candidate = root / "lib" / rest
                if candidate.is_file():
                    source = candidate
                else:
                    for tree in args.dep_tree:
                        hits = list(tree.rglob(rest))
                        if hits:
                            source = hits[0]
                            break
                if source is None:
                    hits = list(pathlib.Path("/opt/homebrew/opt").glob(f"*/lib/{rest}"))
                    if hits:
                        source = hits[0]
                if source is None:
                    continue
                expected.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, expected)
                if expected.is_file() and expected not in files:
                    files.append(expected)
                pending = True

    changed = True
    rounds = 0
    while changed and rounds < 10:
        changed = False
        rounds += 1
        for path in files:
            real = path.resolve()
            rel = path.relative_to(root).as_posix()
            if "Mach-O" not in subprocess.run(
                ["file", str(real)], capture_output=True, text=True
            ).stdout:
                continue
            for dep in deps(real):
                base = pathlib.PurePosixPath(dep).name
                new = None
                if (dep.startswith(PREFIX_PLACEHOLDER) or dep.startswith(CELLAR_PLACEHOLDER)
                        or dep.startswith("@rpath/")):
                    base = pathlib.PurePosixPath(dep).name
                    sub = ""
                    if not (root / "lib" / base).exists() and (root / "lib" / "postgresql" / base).exists():
                        sub = "postgresql/"
                    if rel.startswith("bin/"):
                        new = f"@executable_path/../lib/{sub}{base}"
                    elif "/lib/python" in rel:
                        new = f"@loader_path/{base}"
                    else:
                        new = f"@loader_path/{base}"
                elif dep.startswith("/opt/homebrew/") or dep.startswith("/usr/local/"):
                    # Dependency dylibs copied from an installed prefix still
                    # carry absolute references; rebase them like placeholders.
                    if rel.startswith("bin/"):
                        new = f"@executable_path/../lib/{base}"
                    else:
                        new = f"@loader_path/{base}"
                elif args.python_framework and dep.startswith("/Library/Frameworks/Python.framework/"):
                    suffix = dep.split("/Versions/3.14/", 1)[-1]
                    if "/Python.app/Contents/MacOS" in rel:
                        new = f"@executable_path/../../../../{suffix}"
                    elif "/lib-dynload/" in rel:
                        new = f"@loader_path/../../../{suffix}"
                    elif "/lib/" in rel:
                        new = f"@loader_path/{suffix}"
                    elif "/bin/" in rel:
                        new = f"@executable_path/../{suffix}"
                    else:
                        new = f"@loader_path/{suffix}"
                if new and new != dep:
                    subprocess.run(
                        ["install_name_tool", "-change", dep, new, str(real)],
                        check=False, capture_output=True,
                    )
                    changed = True

    # Fix references that point at a sibling directory that does not exist.
    for path in files:
        real = path.resolve()
        for dep in deps(real):
            if not dep.startswith("@loader_path/"):
                continue
            rest = dep[len("@loader_path/"):]
            if rest.startswith("../"):
                continue
            here = path.parent / rest
            there = path.parent / ".." / rest
            if not here.exists() and there.exists():
                subprocess.run(
                    ["install_name_tool", "-change", dep, f"@loader_path/../{rest}", str(real)],
                    check=True, capture_output=True,
                )

    # Binaries should never carry bare @loader_path references: their load
    # context is @executable_path, not the directory of a library.
    for path in files:
        if not path.relative_to(root).as_posix().startswith("bin/"):
            continue
        real = path.resolve()
        for dep in deps(real):
            prefix = None
            if dep.startswith("@loader_path/") and not dep.startswith("@loader_path/../"):
                prefix, rest = "@loader_path/", dep[len("@loader_path/"):]
            elif dep.startswith("@executable_path/../lib/"):
                prefix, rest = "@executable_path/../lib/", dep[len("@executable_path/../lib/"):]
            else:
                continue
            if "/" in rest or not rest:
                continue
            target = root / "lib" / rest
            candidate = f"@executable_path/../lib/{rest}"
            if not target.exists():
                nested = root / "lib" / "postgresql" / rest
                if nested.exists():
                    rest = f"postgresql/{rest}"
                    candidate = f"@executable_path/../lib/{rest}"
            subprocess.run(
                ["install_name_tool", "-change", dep, candidate, str(real)],
                check=True, capture_output=True,
            )

    # Final safety net: rebase any absolute host path (installed-prefix dylibs)
    # and normalise dylib ids. This is what makes the runtime independent of
    # Homebrew on the user's machine.
    for _ in range(6):
        changed = False
        for path in files:
            real = path.resolve()
            rel = path.relative_to(root).as_posix()
            if "Mach-O" not in subprocess.run(
                ["file", str(real)], capture_output=True, text=True
            ).stdout:
                continue
            for dep in deps(real):
                base = pathlib.PurePosixPath(dep).name
                new = None
                if dep.startswith("/opt/homebrew/") or dep.startswith(
                    "/usr/local/"
                ) or dep.startswith("/Library/Frameworks/Python.framework/"):
                    if "/Python.app/Contents/MacOS" in rel:
                        new = f"@executable_path/../../../../{base}"
                    elif "/lib-dynload/" in rel:
                        new = f"@loader_path/../../../{base}"
                    elif "/bin/" in rel:
                        new = f"@executable_path/../{base}"
                    else:
                        new = f"@loader_path/{base}"
                if new and new != dep:
                    subprocess.run(
                        ["install_name_tool", "-change", dep, new, str(real)],
                        check=False, capture_output=True,
                    )
                    changed = True
            current = subprocess.run(
                ["otool", "-D", str(real)], capture_output=True, text=True
            ).stdout.splitlines()
            if len(current) > 1:
                want = f"@loader_path/{real.name}"
                if current[1].strip() != want:
                    subprocess.run(
                        ["install_name_tool", "-id", want, str(real)],
                        check=False, capture_output=True,
                    )
                    changed = True
        remaining = [
            d for f in files for d in deps(f.resolve())
            if d.startswith(("/opt/homebrew", "/usr/local",
                            "/Library/Frameworks/Python.framework"))
        ]
        if not remaining:
            break

    leftovers = [d for f in files for d in deps(f.resolve())
                 if d.startswith(("@@", "/Library/Frameworks", "@rpath/"))]
    print("unresolved refs:", len(leftovers))

    for path in files:
        real = str(path.resolve())
        subprocess.run(["codesign", "--remove-signature", real], capture_output=True)
        result = subprocess.run(
            ["codesign", "-s", "-", "--force", real], capture_output=True, text=True
        )
        if result.returncode:
            print("sign failed:", real, result.stderr[:120])
    print("signed", len(files), "files")
    return 0


if __name__ == "__main__":
    sys.exit(main())
