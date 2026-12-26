import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from common import ENV, FLAGS, MYPY, ROOT


def clean(text):
    return "\n".join(
        re.sub(r"# (?:E:|N:|Fail|This will|flags:).*", "", line).rstrip()
        for line in text.split("\n")
    )


def capture(nodes=None):
    import pytest
    from mypy.test import testcheck

    cases = []
    original = testcheck.TypeCheckSuite.run_case
    build = testcheck.build.build

    def record(self, case):
        stubs = {}
        files = {"main.py": clean("\n".join(case.input))}
        for path, content in case.files:
            if path.endswith(".pyi"):
                stubs[Path(path).name] = content
            else:
                files[Path(path).name] = clean(content)
        flags = (
            ["--warn-return-any"]
            if "# flags: --warn-return-any" in "\n".join(case.input)
            else []
        )
        data = dict(
            name=case.name,
            files=files,
            stubs=stubs,
            flags=flags,
            cache=case.writescache,
        )

        def observe(*args, **kwargs):
            opts = kwargs["options"]
            assert not opts.native_parser and not opts.num_workers
            data["python"] = list(opts.python_version)
            data["options"] = {
                k: getattr(opts, k)
                for k in (
                    "native_parser",
                    "num_workers",
                    "reveal_verbose_types",
                    "allow_empty_bodies",
                    "show_column_numbers",
                    "hide_error_codes",
                    "warn_return_any",
                    "incremental",
                    "use_builtins_fixtures",
                )
            }
            source = kwargs["sources"][0]
            assert source.module == "__main__"
            source.text = files["main.py"]
            Path(source.path).write_text(source.text)
            for path, _ in case.files:
                if path.endswith(".py"):
                    Path(path).write_text(files[Path(path).name])
            result = build(*args, **kwargs)
            for name, module in result.manager.modules.items():
                path = Path(module.path)
                if path.suffix == ".pyi":
                    stubs[path.name] = path.read_text()
            if case.writescache:
                data["modules"] = sorted(result.manager.modules)
            return result

        testcheck.build.build = observe
        try:
            original(self, case)
        finally:
            testcheck.build.build = build
        data["fixture"] = "".join(s + "\n" for s in case.output)
        cases.append(data)

    testcheck.TypeCheckSuite.run_case = record
    code = pytest.main(
        [
            "--assert=plain",
            "-o",
            "addopts=",
            "-q",
            *(nodes or ["mypy/test/testcheck.py", "-k", "check-basic"]),
        ]
    )
    if code or len(cases) != (len(nodes) if nodes else 46):
        raise RuntimeError(len(cases))
    Path(sys.argv[2]).write_text(json.dumps(cases))


def cli(files, flags):
    with tempfile.TemporaryDirectory() as tmp:
        cwd = Path(tmp)
        for name, content in files.items():
            (cwd / name).parent.mkdir(parents=True, exist_ok=True)
            (cwd / name).write_text(content)
        (cwd / "empty.ini").write_text("[mypy]\n")
        p = subprocess.run(
            [
                MYPY,
                *FLAGS,
                "--no-incremental",
                "--cache-dir",
                "/dev/null",
                *flags,
                "main.py",
            ],
            env=ENV,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert not p.stderr and p.returncode in (0, 1, 2), p
        return dict(stdout=p.stdout, exit=p.returncode)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        capture()
    else:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cases.json"
            subprocess.run(
                [sys.executable, __file__, "collect", path],
                cwd=ROOT / "upstream",
                env={**ENV, "PYTHONPATH": str(ROOT / "upstream")},
                check=True,
            )
            cases = json.loads(path.read_text())
        for c in cases:
            c["cli"] = cli(c["files"], c["flags"])
        (ROOT / "cases.json").write_text(json.dumps(cases, indent=2) + "\n")
