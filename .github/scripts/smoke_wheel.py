"""Exercise an installed console entry point with only inert files outside the checkout."""

import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def main(executable: Path) -> None:
    with TemporaryDirectory(prefix="cncgate-") as base:
        work = Path(base) / "离线 报告"
        work.mkdir()
        source = work / "测试 文件.nc"

        def run(expected: int, *args: str) -> subprocess.CompletedProcess:
            result = subprocess.run(
                [str(executable), *args],
                cwd=work,
                check=False,
                capture_output=True,
                text=True,
                timeout=30,
            )
            if result.returncode != expected:
                raise AssertionError(
                    f"{args!r}: expected {expected}, got {result.returncode}\n"
                    f"stdout: {result.stdout}\nstderr: {result.stderr}"
                )
            return result

        preview = json.loads(run(0, "profile", "--dialect", "grbl", "--format", "json").stdout)
        assert preview["source"] == "builtin_example" and not source.exists()
        source.write_bytes("(comment-only fixture)\r\n".encode("utf-8-sig"))
        for name, dialect in (("baseline", "grbl"), ("candidate", "grbl"), ("other", "fanuc")):
            report = f"{name}.json"
            run(0, "check", source.name, "--format", "json", "--dialect", dialect, "--out", report)
            data = json.loads((work / report).read_bytes())
            assert data["summary"]["errors"] == data["summary"]["warnings"] == 0
            assert data["provenance"]["dialect"] == dialect
            if name == "baseline":
                assert data["provenance"] == preview["provenance"]

        link = work / ".cncgate.toml"
        try:
            link.symlink_to("missing local profile.toml")
        except (OSError, NotImplementedError):
            print("Symlink privilege not available; skipping the dangling-profile smoke check.")
        else:
            blocked = run(2, "profile", "--format", "json")
            assert "Config file not found" in blocked.stderr and not blocked.stdout
            denied = run(
                1, "check", source.name, "--format", "json", "--out", "should-not-exist.json"
            )
            assert "Config file not found" in denied.stderr and not denied.stdout
            assert not (work / "should-not-exist.json").exists()
            link.unlink()

        source.unlink()  # comparing must require only the archived reports
        args = ["compare", "baseline.json"]
        matched = run(0, *args, "candidate.json", "--format", "json")
        assert json.loads(matched.stdout) == {"has_increases": False, "changes": []}
        assert not matched.stderr
        mismatch = run(2, *args, "other.json", "--format", "json")
        assert not mismatch.stdout and "dialect" in mismatch.stderr
        print("Wheel smoke passed: 3 offline reports; comparison exit codes 0 and 2.")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(strict=True))
