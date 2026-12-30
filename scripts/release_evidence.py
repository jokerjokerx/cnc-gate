"""Build and verify a fresh, local release-evidence bundle; never publish or sign off."""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import zipfile
from datetime import UTC, datetime
from email.parser import BytesParser
from importlib import metadata
from pathlib import Path, PurePosixPath

VERSION = "0.3.0rc1"
WHEEL = f"cnc_gate-{VERSION}-py3-none-any.whl"
SDIST = f"cnc_gate-{VERSION}.tar.gz"
PASS = "EXECUTED_LOCAL_CHECKS_PASSED"
FAIL = "EXECUTION_FAILED"
REQUIRED_STEPS = (
    "ruff-check",
    "ruff-format",
    "pytest",
    "build",
    "venv",
    "install-wheel",
    "installed-version",
    "installed-metadata",
    "installed-cli-smoke",
)


def now():
    return datetime.now(UTC).isoformat()


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def unique_keys(pairs):
    data = {}
    for key, value in pairs:
        if key in data:
            raise ValueError(f"Duplicate JSON key: {key}")
        data[key] = value
    return data


def source_version(root):
    declared = tomllib.loads((root / "pyproject.toml").read_text("utf-8"))["project"]
    module = ast.parse((root / "cncgate" / "__init__.py").read_text("utf-8"))
    assignments = [
        ast.literal_eval(statement.value)
        for statement in module.body
        if isinstance(statement, ast.Assign)
        and any(
            isinstance(target, ast.Name) and target.id == "__version__"
            for target in statement.targets
        )
    ]
    if (
        declared.get("name") != "cnc-gate"
        or declared.get("version") != VERSION
        or assignments != [VERSION]
        or declared.get("dependencies") != []
    ):
        raise ValueError("Project name, versions or zero-dependency CLI declaration differ")
    return VERSION


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()


def source_identity(root):
    if Path(git(root, "rev-parse", "--show-toplevel")).resolve() != root:
        raise ValueError("Repository root required")
    if git(root, "status", "--porcelain", "--untracked-files=all"):
        raise ValueError("Candidate checkout must be clean and committed")
    return {
        "commit": git(root, "rev-parse", "HEAD"),
        "tree": git(root, "rev-parse", "HEAD^{tree}"),
        "version": source_version(root),
    }


def covered_file(root, name):
    rel = PurePosixPath(name)
    if (
        not name
        or rel.is_absolute()
        or rel.as_posix() != name
        or any(part in (".", "..") or ":" in part or "\\" in part for part in rel.parts)
    ):
        raise ValueError("Unsafe evidence path")
    path = root
    for part in rel.parts:
        path /= part
        if path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction()):
            raise ValueError("Evidence links are not accepted")
    if not path.is_file() or not path.resolve().is_relative_to(root):
        raise ValueError(f"Missing or invalid evidence file: {name}")
    return path


def inventory(root):
    result = {}
    for path in sorted(root.rglob("*")):
        if path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction()):
            raise ValueError("Evidence links are not accepted")
        if path.is_dir():
            continue
        name = path.relative_to(root).as_posix()
        if name in ("manifest.json", "SHA256SUMS"):
            continue
        path = covered_file(root, name)
        result[name] = {"sha256": digest(path), "size_bytes": path.stat().st_size}
    return result


_PRIVATE_WINDOWS_HOME = re.compile(rb"(?i)(?:file:///)?[a-z]:[\\/]+users[\\/]+[^\\/\s\"']+[\\/]+")


def reject_historical_raw_member(name):
    """Do not ship the prior workstation's raw QA/DX/MCP process records."""
    canonical = "/" + name.replace("\\", "/")
    if any(f"/release-evidence/{part}/" in canonical for part in ("DX", "MCP", "QA")):
        raise ValueError("Historical raw execution evidence is not a distribution member")


def reject_workstation_identifiers(stream):
    """Bounded scan for literal/JSON-escaped Windows home path markers.

    This is a targeted release guard, not a comprehensive secret scanner.
    Do not include the matching value or workstation path in the error.
    """
    tail = b""
    while chunk := stream.read(65536):
        data = tail + chunk
        if _PRIVATE_WINDOWS_HOME.search(data):
            raise ValueError("Distribution contains a Windows home-directory identifier")
        tail = data[-512:]


def artifact_metadata(directory):
    wheel = covered_file(directory, f"artifacts/{WHEEL}")
    sdist = covered_file(directory, f"artifacts/{SDIST}")
    with zipfile.ZipFile(wheel) as archive:
        for member in archive.infolist():
            reject_historical_raw_member(member.filename)
            if not member.is_dir():
                with archive.open(member) as stream:
                    reject_workstation_identifiers(stream)
        names = [name for name in archive.namelist() if name.endswith(".dist-info/METADATA")]
        if names != [f"cnc_gate-{VERSION}.dist-info/METADATA"]:
            raise ValueError("Unexpected wheel metadata entry")
        wheel_meta = BytesParser().parsebytes(archive.read(names[0]))
    with tarfile.open(sdist, "r:gz") as archive:
        for member in archive.getmembers():
            reject_historical_raw_member(member.name)
            if member.isfile():
                stream = archive.extractfile(member)
                if stream is None:
                    raise ValueError("Unable to inspect distribution member")
                with stream:
                    reject_workstation_identifiers(stream)
        name = f"cnc_gate-{VERSION}/PKG-INFO"
        members = [member for member in archive.getmembers() if member.name == name]
        if len(members) != 1 or not members[0].isfile():
            raise ValueError("Unexpected sdist metadata entry")
        stream = archive.extractfile(members[0])
        if stream is None:
            raise ValueError("Missing sdist metadata")
        with stream:
            sdist_meta = BytesParser().parsebytes(stream.read())
        for doc in ("docs/privacy.md", "docs/release-evidence.md"):
            doc_members = [
                member
                for member in archive.getmembers()
                if member.name == f"cnc_gate-{VERSION}/{doc}"
            ]
            if len(doc_members) != 1 or not doc_members[0].isfile():
                raise ValueError(f"Missing distribution documentation: {doc}")
    for item in (wheel_meta, sdist_meta):
        if item.get("Name") != "cnc-gate" or item.get_all("Version") != [VERSION]:
            raise ValueError("Artifact package or version mismatch")
        for requirement in item.get_all("Requires-Dist", []):
            # The two optional extras may have dependencies. Reject unconditional deps.
            if not re.search(r";\s*extra\s*==\s*['\"](?:dev|mcp)['\"]$", requirement):
                raise ValueError("Unexpected runtime dependency in distribution metadata")


def write_receipt(directory, record):
    record["finished_at"] = now()
    record["not_executed_steps"] = [
        step for step in REQUIRED_STEPS if step not in {x["id"] for x in record["steps"]}
    ]
    record["files"] = inventory(directory)
    manifest = directory / "manifest.json"
    manifest.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8", newline="\n")
    sums = {"manifest.json": digest(manifest)}
    sums.update({key: info["sha256"] for key, info in record["files"].items()})
    (directory / "SHA256SUMS").write_text(
        "".join(f"{value}  {key}\n" for key, value in sorted(sums.items())),
        encoding="utf-8",
        newline="\n",
    )


def verify(root, directory):
    identity = source_identity(root)
    manifest = covered_file(directory, "manifest.json")
    record = json.loads(manifest.read_text("utf-8"), object_pairs_hook=unique_keys)
    if (
        record.get("schema_version") != 2
        or record.get("status") != PASS
        or record.get("independent_signoff") != "NOT_PERFORMED"
        or record.get("source") != identity
        or record.get("not_executed_steps") != []
    ):
        raise ValueError("Not a successful matching local candidate execution")
    if record.get("files") != inventory(directory):
        raise ValueError("Evidence inventory mismatch")
    steps = record.get("steps")
    if not isinstance(steps, list) or [step.get("id") for step in steps] != list(REQUIRED_STEPS):
        raise ValueError("Required execution steps are missing, repeated or out of order")
    expected_files = {f"artifacts/{WHEEL}", f"artifacts/{SDIST}"}
    for step in steps:
        name = f"logs/{step['id']}.txt"
        expected_files.add(name)
        if (
            type(step.get("exit_code")) is not int
            or step["exit_code"] != 0
            or step.get("log") != name
        ):
            raise ValueError("Required execution step did not pass")
        covered_file(directory, name)
    if set(record["files"]) != expected_files:
        raise ValueError("Unexpected or missing evidence file")
    sums = covered_file(directory, "SHA256SUMS")
    expected = {"manifest.json": digest(manifest)}
    expected.update({key: info["sha256"] for key, info in record["files"].items()})
    if sums.read_text("utf-8") != "".join(
        f"{value}  {key}\n" for key, value in sorted(expected.items())
    ):
        raise ValueError("SHA256SUMS mismatch")
    artifact_metadata(directory)
    installed_version = (directory / "logs" / "installed-version.txt").read_text("utf-8")
    if installed_version.strip() != f"cncgate {VERSION}":
        raise ValueError("Installed CLI version differs")
    return digest(manifest)


def sanitize(text, replacements):
    for original, label in sorted(replacements, key=lambda pair: -len(pair[0])):
        if original:
            variants = {original, original.replace("\\", "/"), original.replace("/", "\\")}
            variants |= {spelling.replace("\\", "\\\\") for spelling in variants}
            for spelling in variants:
                text = re.sub(
                    re.escape(spelling),
                    lambda _, replacement=label: replacement,
                    text,
                    flags=re.IGNORECASE,
                )
    return text


def build(root, directory):
    identity = source_identity(root)
    if directory.is_relative_to(root) or directory.exists():
        raise ValueError("Choose a new evidence directory outside the source checkout")
    directory.mkdir(parents=True)
    (directory / "logs").mkdir()
    (directory / "artifacts").mkdir()
    record = {
        "schema_version": 2,
        "source": identity,
        "status": FAIL,
        "independent_signoff": "NOT_PERFORMED",
        "started_at": now(),
        "environment": {"os": platform.system(), "python": platform.python_version()},
        "steps": [],
        "scope_note": "Local synthetic software checks only; see logs for skips.",
        "not_executed": [
            "Independent sign-off",
            "New remote CI and external environment matrix",
            "Physical machine or controller validation",
        ],
    }
    env = {
        **os.environ,
        "PYTHONIOENCODING": "utf-8",
        "PYTHONUTF8": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
        "PIP_DISABLE_PIP_VERSION_CHECK": "1",
        "PIP_NO_INDEX": "1",
    }
    env.pop("PYTHONPATH", None)
    env.pop("PYTHONHOME", None)
    # Use the source commit timestamp for builders that support SOURCE_DATE_EPOCH.
    # This is not a promise of bit-reproducibility across toolchains.
    env["SOURCE_DATE_EPOCH"] = git(root, "show", "-s", "--format=%ct", identity["commit"])
    record["environment"]["source_date_epoch"] = env["SOURCE_DATE_EPOCH"]
    try:
        record["environment"]["tools"] = {
            name: metadata.version(name)
            for name in ("pytest", "ruff", "build", "setuptools", "wheel", "mcp")
        }
        with tempfile.TemporaryDirectory(prefix="cncgate-evidence-") as temp:
            base = Path(temp)
            source = base / "source"
            source.mkdir()
            archive = base / "source.zip"
            subprocess.run(
                [
                    "git",
                    "-C",
                    str(root),
                    "archive",
                    "--format=zip",
                    "-o",
                    str(archive),
                    identity["commit"],
                ],
                check=True,
            )
            with zipfile.ZipFile(archive) as exported:
                exported.extractall(source)
            source_version(source)
            work = base / "outside_checkout"
            work.mkdir()
            venv = base / "installed"
            bin_path = venv / ("Scripts" if os.name == "nt" else "bin")
            installed_python = bin_path / ("python.exe" if os.name == "nt" else "python")
            cli = bin_path / ("cncgate.exe" if os.name == "nt" else "cncgate")
            replacements = [
                (str(root), "<CHECKOUT>"),
                (str(directory), "<EVIDENCE>"),
                (str(source), "<SOURCE>"),
                (str(base), "<TEMP>"),
                (str(Path.home()), "<HOME>"),
                (str(Path(sys.executable)), "<PYTHON>"),
            ]

            def run(step, command, cwd=source, timeout=300, stdout_exact=None, step_env=None):
                started = now()
                code = None
                try:
                    proc = subprocess.run(
                        list(map(str, command)),
                        cwd=cwd,
                        env=env if step_env is None else step_env,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT,
                        encoding="utf-8",
                        errors="replace",
                        timeout=timeout,
                        check=False,
                    )
                    code = proc.returncode
                    output = proc.stdout
                    if code == 0 and stdout_exact is not None and output.strip() != stdout_exact:
                        code = 1
                        output += "\nUnexpected version output.\n"
                except subprocess.TimeoutExpired:
                    output = "Command timed out; no successful result recorded.\n"
                except OSError as exc:
                    output = str(exc) + "\n"
                path = f"logs/{step}.txt"
                (directory / path).write_text(
                    sanitize(output, replacements), encoding="utf-8", newline="\n"
                )
                record["steps"].append(
                    {
                        "id": step,
                        "started_at": started,
                        "finished_at": now(),
                        "command": [sanitize(str(arg), replacements) for arg in command],
                        "exit_code": code,
                        "log": path,
                    }
                )
                print(f"{step}: {code}", flush=True)
                if code != 0:
                    raise ValueError(f"Local execution failed: {step}")

            python = sys.executable
            run("ruff-check", [python, "-m", "ruff", "check", "."])
            run("ruff-format", [python, "-m", "ruff", "format", "--check", "."])
            run(
                "pytest",
                [
                    python,
                    "-m",
                    "pytest",
                    "-q",
                    "-ra",
                    "-p",
                    "no:cacheprovider",
                    "--basetemp",
                    base / "pytest",
                ],
                # Child subprocess fixtures intentionally execute modules outside the repo.
                # Resolve imports to this source archive only; do not reuse an editable install.
                step_env={**env, "PYTHONPATH": str(source)},
            )
            run(
                "build",
                [python, "-m", "build", "--no-isolation", "--outdir", directory / "artifacts"],
            )
            artifact_metadata(directory)
            run("venv", [python, "-m", "venv", venv], cwd=work)
            run(
                "install-wheel",
                [
                    installed_python,
                    "-m",
                    "pip",
                    "install",
                    "--no-index",
                    "--no-deps",
                    directory / "artifacts" / WHEEL,
                ],
                cwd=work,
            )
            run(
                "installed-version", [cli, "--version"], cwd=work, stdout_exact=f"cncgate {VERSION}"
            )
            run(
                "installed-metadata",
                [
                    installed_python,
                    "-I",
                    "-c",
                    (
                        "import importlib.metadata as m, cncgate; "
                        f"assert m.version('cnc-gate') == cncgate.__version__ == '{VERSION}'; "
                        "assert all('; extra ==' in x for x in m.requires('cnc-gate') or []); "
                        "print(cncgate.__version__)"
                    ),
                ],
                cwd=work,
            )
            run(
                "installed-cli-smoke",
                [
                    installed_python,
                    "-I",
                    source / ".github" / "scripts" / "smoke_wheel.py",
                    cli,
                ],
                cwd=work,
            )
        if source_identity(root) != identity:
            raise ValueError("Source changed during the evidence run")
        record["status"] = PASS
    except (
        OSError,
        ValueError,
        subprocess.SubprocessError,
        metadata.PackageNotFoundError,
        zipfile.BadZipFile,
        tarfile.TarError,
    ) as exc:
        # Never copy arbitrary exception paths to a shareable result.
        record["failure"] = type(exc).__name__
        print(f"Build failed: {exc}", file=sys.stderr)
    write_receipt(directory, record)
    if record["status"] != PASS:
        return 1
    try:
        verified = verify(root, directory)
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        subprocess.SubprocessError,
        zipfile.BadZipFile,
        tarfile.TarError,
    ) as exc:
        record["status"] = FAIL
        record["failure"] = "FinalVerificationError"
        write_receipt(directory, record)
        print(f"Final verification failed: {exc}", file=sys.stderr)
        return 1
    print(f"Verified manifest SHA256: {verified}")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("build", "verify"))
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parent.parent)
    args = parser.parse_args(argv)
    root, directory = args.repo.resolve(), args.out.resolve()
    try:
        if args.command == "build":
            return build(root, directory)
        print(f"Integrity verified (not a sign-off): {verify(root, directory)}")
        return 0
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        subprocess.SubprocessError,
        zipfile.BadZipFile,
        tarfile.TarError,
    ) as exc:
        print(f"Evidence error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
