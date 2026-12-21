"""Exercise an installed console entry point with only inert files outside the checkout."""

import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def main(executable: Path) -> None:
    with TemporaryDirectory(prefix="cncgate-") as base:
        work = Path(base) / "离线 报告"
        work.mkdir()
        source = work / "测试 文件.nc"

        def run(
            expected: int, *args: str, encoding: str | None = None
        ) -> subprocess.CompletedProcess:
            result = subprocess.run(
                [str(executable), *args],
                cwd=work,
                check=False,
                capture_output=True,
                text=True,
                encoding=encoding,
                env=None if encoding is None else {**os.environ, "PYTHONIOENCODING": encoding},
                timeout=30,
            )
            if result.returncode != expected:
                raise AssertionError(
                    f"{args!r}: expected {expected}, got {result.returncode}\n"
                    f"stdout: {result.stdout}\nstderr: {result.stderr}"
                )
            return result

        preview = json.loads(run(0, "profile", "--dialect", "grbl", "--format", "json").stdout)
        version_line = run(0, "--version").stdout.strip()
        assert version_line == f"cncgate {preview['provenance']['checker_version']}"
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

        text_console = run(0, "check", source.name, encoding="cp1252")
        assert text_console.stdout.isascii() and not text_console.stderr
        # An inert invalid token triggers diagnostics with non-ASCII text.
        encoded_fixture = work / "中文 诊断.nc"
        encoded_fixture.write_text("?中文😀", encoding="utf-8")
        for format_name in ("json", "sarif"):
            args = ("check", encoded_fixture.name, "--format", format_name)
            unicode_output = run(1, *args, encoding="utf-8")
            legacy_output = run(1, *args, encoding="cp1252")
            assert legacy_output.stdout.isascii() and not legacy_output.stderr
            assert json.loads(legacy_output.stdout) == json.loads(unicode_output.stdout)
        ordinary = run(1, "check", encoded_fixture.name, "--format", "json", encoding="utf-8")
        compact = run(
            1, "check", encoded_fixture.name, "--format", "json", "--counts-only", encoding="utf-8"
        )
        ordinary_data, compact_data = json.loads(ordinary.stdout), json.loads(compact.stdout)
        assert "中文😀" in ordinary_data["diagnostics"][0]["raw_line"]
        assert "中文😀" not in compact.stdout
        assert set(compact_data["diagnostics"][0]) == {"severity", "rule_id"}
        assert compact_data["provenance"] == ordinary_data["provenance"]
        for name, output in (("ordinary.json", ordinary), ("compact.json", compact)):
            (work / name).write_text(output.stdout, encoding="utf-8")
        matched_counts = run(
            0,
            "compare",
            "ordinary.json",
            "compact.json",
            "--require-provenance",
            "--format",
            "json",
        )
        assert json.loads(matched_counts.stdout) == {"has_increases": False, "changes": []}
        # A shell/editor may save the same report as BOM-marked UTF-16.
        (work / "archive-utf16.json").write_text(ordinary.stdout, encoding="utf-16")
        recoded = run(
            0,
            "compare",
            "compact.json",
            "archive-utf16.json",
            "--require-provenance",
            "--format",
            "json",
        )
        assert recoded.stdout == matched_counts.stdout and not recoded.stderr

        # Compare a clean report with a count-only report from the same settings.
        clean_args = ("check", source.name, "--format", "json", "--out", "clean.json")
        run(0, *clean_args)
        focus = ("--require-provenance", "--increases-only", "--format", "json")
        increase = run(1, "compare", "clean.json", "compact.json", *focus)
        assert not increase.stderr
        assert json.loads(increase.stdout) == {
            "has_increases": True,
            "changes": [
                {
                    "severity": "ERROR",
                    "rule_id": "ERR_UNPARSED_TOKEN",
                    "before": 0,
                    "after": 1,
                    "delta": 1,
                }
            ],
        }
        decrease = run(0, "compare", "compact.json", "clean.json", *focus)
        assert decrease.stdout == matched_counts.stdout and not decrease.stderr

        result_path = work / "差值 review.json"
        saved_diff = run(
            1, "compare", "clean.json", "compact.json", *focus, "--out", result_path.name
        )
        assert not saved_diff.stdout and not saved_diff.stderr
        assert result_path.read_text(encoding="utf-8") == increase.stdout
        for name in ("clean.json", "compact.json"):
            original = (work / name).read_bytes()
            denied = run(2, "compare", "clean.json", "compact.json", *focus, "--out", name)
            assert "cannot overwrite the input file" in denied.stderr and not denied.stdout
            assert (work / name).read_bytes() == original
        encoded_fixture.unlink()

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

        archive = work / "previous report.json"
        old_report = b"previous report must remain on failure"
        archive.write_bytes(old_report)
        if sys.platform == "win32":
            # A Windows reader that is still open denies a file replacement.
            with archive.open("rb") as held:
                blocked_write = run(
                    1, "check", source.name, "--format", "json", "--out", archive.name
                )
                assert (
                    "Error writing output file:" in blocked_write.stderr
                    and not blocked_write.stdout
                )
                assert held.read() == old_report and archive.read_bytes() == old_report
        run(0, "check", source.name, "--format", "json", "--out", archive.name)
        assert json.loads(archive.read_bytes())["summary"]["exit_code"] == 0

        source.unlink()  # comparing must require only the archived reports
        args = ["compare", "baseline.json"]
        matched = run(0, *args, "candidate.json", "--format", "json")
        assert json.loads(matched.stdout) == {"has_increases": False, "changes": []}
        assert not matched.stderr
        mismatch = run(2, *args, "other.json", "--format", "json")
        assert not mismatch.stdout and "dialect" in mismatch.stderr
        report = (work / "candidate.json").read_text(encoding="utf-8")
        assert report.count('"exit_code": 0') == 1
        repeated = report.replace('"exit_code": 0', '"exit_code": 1, "exit_code": 0')
        (work / "ambiguous.json").write_text(repeated, encoding="utf-8")
        rejected = run(2, *args, "ambiguous.json", "--require-provenance", "--format", "json")
        assert "duplicate JSON object key" in rejected.stderr and not rejected.stdout
        print("Wheel smoke passed: offline reports and comparison exit codes 0, 1 and 2.")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(strict=True))
