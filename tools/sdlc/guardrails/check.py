#!/usr/bin/env python3
"""Inspect canonical Git blobs locally and a trusted source snapshot in CI."""

import argparse
import fnmatch
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path, PurePosixPath

HERE = Path(__file__).resolve().parent
DEFAULT_MODULE = {"Domain": "domain", "Repository": "repository", "Transport": "transport", "CompositionRoots": [], "OptionalPackages": []}


class CheckError(Exception):
    pass


class GeneratorInputError(CheckError):
    pass


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args])


def git_paths(raw):
    return [os.fsdecode(item) for item in raw.split(b"\0") if item]


def safe_path(value, allow_root=False):
    if not isinstance(value, str) or not value or "\\" in value or "\x00" in value:
        raise CheckError(f"invalid path {value!r}")
    if value == "." and allow_root:
        return value
    path = PurePosixPath(value)
    if path.is_absolute() or path.as_posix() != value or any(part in (".", "..", ".git") for part in path.parts):
        raise CheckError(f"invalid path {value!r}")
    return value


def generated(path):
    return bool(re.search(r"(?:^|/)(?:repository/postgres/sqlc|mocks|gen)/|(?:\.pb\.go|_gen\.go)$", path))


def scope(paths, read):
    findings = []
    for path in sorted(paths):
        if PurePosixPath(path).name == ".env":
            findings.append(f"{path}: SCOPE001 unstage the .env file; never commit secrets")
        if path.endswith(".go"):
            content = read(path)
            if content is not None and re.search(r"[\u0400-\u04ff]", content.decode("utf-8", errors="replace")):
                findings.append(f"{path}: SCOPE002 use English in code, comments, logs and errors")
    return findings


def snapshot(repo, revision, *, tree=False):
    if not re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", revision):
        raise CheckError("revision must be a full hexadecimal Git object ID")
    if not tree:
        revision = git(repo, "rev-parse", "--verify", f"{revision}^{{commit}}").decode().strip()
    records = git_paths(git(repo, "ls-tree", "-r", "-z", revision))
    entries = {}
    for record in records:
        metadata, path = record.split("\t", 1)
        mode, kind, oid = metadata.split()
        safe_path(path)
        entries[path] = (mode, kind, oid)
    return entries


def materialize(repo, root, entries):
    with subprocess.Popen(["git", "-C", str(repo), "cat-file", "--batch"], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE) as reader:
        for path, (mode, kind, oid) in entries.items():
            target = root / path
            if kind != "blob" or mode not in {"100644", "100755", "120000"}:
                raise CheckError(f"{path}: unsupported Git entry mode {mode}")
            reader.stdin.write((oid + "\n").encode("ascii"))
            reader.stdin.flush()
            header = reader.stdout.readline().split()
            if len(header) != 3 or header[:2] != [oid.encode("ascii"), b"blob"]:
                raise CheckError(f"{path}: unable to read Git blob")
            size = int(header[2])
            content = reader.stdout.read(size)
            if len(content) != size or reader.stdout.read(1) != b"\n":
                raise CheckError(f"{path}: incomplete Git blob")
            target.parent.mkdir(parents=True, exist_ok=True)
            if mode == "120000":
                destination = os.fsdecode(content)
                canonical = (target.parent / destination).resolve()
                if os.path.isabs(destination) or not canonical.is_relative_to(root):
                    raise CheckError(f"{path}: symlink escapes the source snapshot")
                target.symlink_to(destination)
            else:
                target.write_bytes(content)
                if mode == "100755":
                    target.chmod(0o755)
        reader.stdin.close()
        if reader.wait():
            raise CheckError("git cat-file failed")


def policy_config(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    if set(data) != {"version", "modules", "generators"} or data["version"] != 1:
        raise CheckError("invalid guardrail policy version or keys")
    modules = []
    module_paths = set()
    for item in data["modules"]:
        if not {"Path", *DEFAULT_MODULE} <= set(item) <= {"Path", *DEFAULT_MODULE, "GeneratedPaths"}:
            raise CheckError("invalid module policy keys")
        module_path = safe_path(item["Path"], allow_root=True)
        if module_path in module_paths:
            raise CheckError(f"duplicate module {module_path}")
        module_paths.add(module_path)
        if "GeneratedPaths" in item and (not isinstance(item["GeneratedPaths"], list)
                                         or any(not isinstance(pattern, str) or not pattern for pattern in item["GeneratedPaths"])):
            raise CheckError(f"{module_path}: invalid generated path patterns")
        for key in ("Domain", "Repository", "Transport"):
            safe_path(item[key])
        for file in item["CompositionRoots"]:
            safe_path(file)
            if not file.endswith(".go") or not file.startswith(item["Transport"] + "/"):
                raise CheckError(f"{file}: composition root must be a Go file within transport")
        for package in item["OptionalPackages"]:
            safe_path(package)
        modules.append(item)
    outputs = set()
    for item in data["generators"]:
        kind = item.get("kind")
        allowed = {"kind", "input", "output"}
        if kind == "go-label-v1":
            allowed |= {"package", "constant"}
        if set(item) != allowed or kind not in {"go-label-v1", "go-generate-literal-v1", "copy-v1"}:
            raise CheckError("unknown generator or invalid generator keys")
        safe_path(item["input"])
        output = safe_path(item["output"])
        if output in outputs or output == item["input"] or not any(module_contains(module, output) for module in modules):
            raise CheckError(f"invalid or duplicate generated output {output}")
        for name in allowed & {"package", "constant"}:
            if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", item[name]):
                raise CheckError(f"invalid Go identifier {item[name]}")
        outputs.add(output)
    return modules, data["generators"]


def read_regular(root, path):
    source = root / path
    if not source.exists() and not source.is_symlink():
        return None
    if not source.is_file() or source.is_symlink() or not source.resolve().is_relative_to(root):
        raise CheckError(f"{path}: expected a regular source file")
    return source.read_bytes()


def expected_output(root, item):
    value = read_regular(root, item["input"])
    if value is None:
        raise GeneratorInputError(f'{item["input"]}: GEN001 restore the registered generator input and regenerate')
    if item["kind"] == "copy-v1":
        return value
    if item["kind"] == "go-generate-literal-v1":
        # Interpret only this fixed printf grammar. Candidate text is never passed to a shell.
        directives = re.findall(rb"(?m)^//go:generate[ \t]+([^\r\n]*)$", value)
        pattern = rb"""sh -c "printf '([A-Za-z0-9_ .;=/-]*(?:\\[n"][A-Za-z0-9_ .;=/-]*)*)' > ([a-zA-Z0-9_./-]+)" """
        match = re.fullmatch(pattern.strip(), directives[0]) if len(directives) == 1 else None
        if match is None:
            raise GeneratorInputError(f'{item["input"]}: GEN001 use the registered literal printf directive and regenerate')
        destination = safe_path(match[2].decode("ascii"))
        output = (PurePosixPath(item["input"]).parent / destination).as_posix()
        if output != item["output"]:
            raise GeneratorInputError(f'{item["input"]}: GEN001 write only the registered output {item["output"]}')
        return match[1].replace(b'\\"', b'"').replace(b"\\n", b"\n")
    if not re.fullmatch(rb"[a-z][a-z0-9_-]*\n", value):
        raise GeneratorInputError(f'{item["input"]}: GEN001 supply a lowercase ASCII label and one newline, then regenerate')
    label = value.decode("ascii").rstrip("\n")
    return (f'// Code generated by go-label-v1; DO NOT EDIT.\n\n'
            f'package {item["package"]}\n\nconst {item["constant"]} = "{label}"\n').encode("ascii")


def module_contains(module, path):
    return module["Path"] == "." or path.startswith(module["Path"] + "/")


def module_generated(module, path):
    if not module_contains(module, path):
        return False
    relative = path if module["Path"] == "." else path.removeprefix(module["Path"] + "/")
    patterns = module.get("GeneratedPaths")
    if patterns is None:
        return generated(relative)
    return any(fnmatch.fnmatchcase(relative, pattern) or fnmatch.fnmatchcase("/" + relative, pattern)
               or PurePosixPath(relative).match(pattern) for pattern in patterns)


def generation(root, paths, modules, generators, *, local, changed):
    outputs = {item["output"] for item in generators}
    relevant = set(changed) if local else set(paths)
    findings = [f"{path}: GEN001 generated path is unregistered; register its pinned generator and regenerate"
                for path in sorted(relevant - outputs) if any(module_generated(module, path) for module in modules)]
    for item in generators:
        output = item["output"]
        try:
            expected = expected_output(root, item)
        except GeneratorInputError as error:
            findings.append(str(error))
            continue
        if read_regular(root, output) != expected:
            findings.append(f"{output}: GEN001 generated output differs; run the registered generator and stage its output")
    return findings


def go_check(root, modules):
    if not modules:
        return 0
    if shutil.which("go") is None:
        raise CheckError("Go is required for typed guardrails")
    env = dict(os.environ, GOENV="off", GOTOOLCHAIN="local", GOWORK="off", GOFLAGS="-mod=readonly",
               CGO_ENABLED="0", GOPROXY="off", GOSUMDB="off", GOOS="", GOARCH="")
    # Build trusted source with a direct tool invocation so a child exit of 2 remains distinguishable.
    with tempfile.TemporaryDirectory(prefix="sdlc-go-check-") as scratch:
        binary = Path(scratch) / "guardrails"
        subprocess.run(["go", "build", "-o", str(binary), str(HERE / "main.go")], cwd=scratch, env=env, check=True)
        return subprocess.run([str(binary), str(root), json.dumps(modules)], cwd=scratch, env=env).returncode


def check(root, paths, args, *, changed=None):
    local = args.mode == "staged"
    changed = changed or []
    modules, generators = policy_config(args.policy) if args.policy else ([], [])
    if local:
        affected = set(changed)
        affected.update(item["output"] for item in generators if item["input"] in affected)
        modules = [module for module in modules if any(module_contains(module, name) for name in affected)]
        generators = [item for item in generators if any(module_contains(module, item["output"]) for module in modules)]
        explicit = {module["Path"] for module in modules}
        # Generic projects opt in through their installed Go profile, a dedicated registry, or
        # the established domain/repository/transport layout. A lone incidental Go file is inert.
        for path in sorted(paths):
            if PurePosixPath(path).name != "go.mod":
                continue
            directory = str(PurePosixPath(path).parent)
            module = {"Path": directory, **DEFAULT_MODULE}
            if directory in explicit or not any(module_contains(module, name) for name in changed):
                continue
            module_root = root / directory
            installed = module_root / ".sdlc/project.json"
            project = json.loads(installed.read_text(encoding="utf-8"))["project"] if installed.is_file() else {}
            languages = project.get("stack", {}).get("languages")
            conventional = all((module_root / DEFAULT_MODULE[key]).is_dir() for key in ("Domain", "Repository", "Transport"))
            if args.go_profile or languages == ["go"] or conventional:
                if "generated_paths" in project:
                    module["GeneratedPaths"] = project["generated_paths"]
                modules.append(module)
    else:
        for module in modules:
            if read_regular(root, f'{module["Path"]}/go.mod'.removeprefix("./")) is None:
                raise CheckError(f'{module["Path"]}: required Go module is missing')
    findings = []
    if args.only in (None, "scope"):
        scope_paths = [path for path in (changed if local else paths) if path in paths
                       and (PurePosixPath(path).name == ".env" or any(module_contains(module, path) for module in modules))]
        findings.extend(scope(scope_paths, lambda path: read_regular(root, path)))
    if args.only in (None, "gen"):
        findings.extend(generation(root, paths, modules, generators, local=local, changed=changed))
    for finding in findings:
        print(finding, file=sys.stderr)
    if findings:
        return 1
    if args.only in (None, "go"):
        if local:
            modules = [module for module in modules if any(
                module_contains(module, name) and (name.endswith(".go") or PurePosixPath(name).name in {
                    "go.mod", "go.sum", "go.work", "go.work.sum",
                    "Taskfile.yml", "Taskfile.yaml", "taskfile.yml", "taskfile.yaml",
                }) for name in changed
            )]
        code = go_check(root, modules)
        if code:
            return code
    if local and args.legacy_tasks and args.only is None and os.environ.get("SKIP_KIT_TESTS") != "1":
        for module in modules:
            directory = root / module["Path"]
            if any((directory / name).is_file() for name in ("Taskfile.yml", "Taskfile.yaml", "taskfile.yml", "taskfile.yaml")):
                if shutil.which("task") is None:
                    raise CheckError(f'{module["Path"]}: task is required for staged lint and test')
                for task in ("lint", "test"):
                    if subprocess.run(["task", task], cwd=directory).returncode:
                        return 1
    return 0


def tree_paths(root):
    files = set()
    for directory, subdirectories, names in os.walk(root):
        subdirectories[:] = [name for name in subdirectories if name != ".git"]
        for name in subdirectories:
            if (Path(directory) / name).is_symlink():
                files.add((Path(directory) / name).relative_to(root).as_posix())
        files.update((Path(directory) / name).relative_to(root).as_posix() for name in names)
    return files


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    for mode in ("staged", "revision", "tree", "regenerate"):
        command = commands.add_parser(mode)
        command.add_argument("--policy", type=Path, required=mode != "staged")
        if mode == "regenerate":
            command.add_argument("--root", type=Path, required=True)
            continue
        command.add_argument("--only", choices=("go", "gen", "scope"))
        if mode == "staged":
            command.add_argument("--go-profile", action="store_true", help="apply Go conventions to selected staged modules")
            command.add_argument("--legacy-tasks", action="store_true", help="also run the staged Taskfile lint and test tasks")
        if mode == "tree":
            command.add_argument("--root", type=Path, required=True)
        else:
            command.add_argument("--repo", type=Path, default=Path.cwd())
            if mode == "revision":
                command.add_argument("--revision", required=True)
    args = parser.parse_args()
    try:
        if args.mode == "tree":
            root = args.root.resolve(strict=True)
            return check(root, tree_paths(root), args)
        if args.mode == "regenerate":
            root = args.root.resolve(strict=True)
            _, generators = policy_config(args.policy)
            for item in generators:
                output = root / item["output"]
                read_regular(root, item["output"])
                if not output.resolve().is_relative_to(root):
                    raise CheckError(f"{item['output']}: output escapes project root")
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_bytes(expected_output(root, item))
            return 0
        repo = args.repo.resolve(strict=True)
        with tempfile.TemporaryDirectory(prefix="sdlc-source-") as scratch:
            root = Path(scratch).resolve()
            if args.mode == "staged":
                # Capture one staged tree for both the diff and snapshot contents.
                index_tree = git(repo, "write-tree").decode().strip()
                try:
                    head = git(repo, "rev-parse", "--verify", "--quiet", "HEAD").decode().strip()
                except subprocess.CalledProcessError:
                    head = subprocess.check_output(["git", "-C", str(repo), "mktree"], input=b"").decode().strip()
                changed = git_paths(git(repo, "diff", "--name-only", "--no-renames", "-z", head, index_tree))
                if not changed:
                    return 0
                entries = snapshot(repo, index_tree, tree=True)
            else:
                changed = None
                entries = snapshot(repo, args.revision)
            materialize(repo, root, entries)
            return check(root, entries, args, changed=changed)
    except (CheckError, OSError, ValueError, subprocess.CalledProcessError, KeyError, TypeError) as error:
        print(f"guardrails: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
