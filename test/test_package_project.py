"""Regression checks for release contents and atomic archive publication."""

from contextlib import redirect_stderr, redirect_stdout
import importlib.util
import io
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("release_builder", ROOT / "package-project.py")
assert spec is not None and spec.loader is not None
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


class ReleaseTests(unittest.TestCase):
    def test_menu_tasks_and_unattended_packaging(self) -> None:
        # None means the operation must not run. A bool is its expected argument.
        cases = (
            ([], [""], None, None),
            ([], ["1"], False, None),
            ([], ["2", "y"], False, True),
            ([], ["2", "n"], False, False),
            ([], ["2", ""], False, False),
            ([], ["3", ""], True, False),
            ([], ["3", "y"], True, True),
            (["build-runtime"], [], False, None),
            (["build-runtime", "--refresh"], [], True, None),
            (["package"], [], False, False),
            (["package", "--with-resources"], [], False, True),
            (["package", "--refresh"], [], True, False),
            (["package", "--with-resources", "--refresh"], [], True, True),
            (["--refresh"], [], True, False),
            (["--with-resources"], [], False, True),
            (["--refresh", "--with-resources"], [], True, True),
        )
        with tempfile.TemporaryDirectory() as folder:
            build = Path(folder)
            runtime = build / "python"
            runtime.mkdir()
            (runtime / builder.RECEIPT).touch()
            archive = build / "fixture.zip"
            archive.touch()
            for args, answers, refresh, resources in cases:
                with (
                    self.subTest(args=args, answers=answers),
                    patch.object(sys, "argv", ["package-project.py", *args]),
                    patch("builtins.input", side_effect=answers) as prompt,
                    patch.object(builder.Environment, "get_conda_env", return_value="base"),
                    patch.object(builder.Environment, "check_commands", return_value=True),
                    patch.multiple(builder, BUILD=build, RUNTIME=runtime),
                    patch.object(builder, "prepare_runtime") as prepare,
                    patch.object(builder, "write_archive", return_value=archive) as write,
                    redirect_stdout(io.StringIO()),
                ):
                    self.assertEqual(builder.main(), 0)
                    self.assertEqual(prompt.call_count, len(answers))
                    if refresh is None:
                        prepare.assert_not_called()
                    else:
                        prepare.assert_called_once_with(refresh=refresh)
                    if resources is None:
                        write.assert_not_called()
                    else:
                        write.assert_called_once_with(resources)

    def test_menu_creates_missing_runtime_only_after_confirmation(self) -> None:
        def stage_python(command: list[str | Path], *, check: bool) -> None:
            self.assertTrue(check)
            self.assertEqual(command[:3], ["uv", "python", "install"])
            stage = Path(command[command.index("--install-dir") + 1])
            install = stage / "cpython-3.13.16-test"
            python = builder.interpreter(install)
            python.parent.mkdir(parents=True)
            python.touch()
            alias = stage / "cpython-3.13-test"
            if os.name == "nt":
                import _winapi

                _winapi.CreateJunction(str(install), str(alias))
            else:
                alias.symlink_to(install.name, target_is_directory=True)

        for existing_directory, answer in ((False, "y"), (True, "y"), (False, "n"), (True, "")):
            with self.subTest(existing_directory=existing_directory, answer=answer), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                runtime = root / "deps" / "python"
                if existing_directory:
                    runtime.mkdir(parents=True)
                with (
                    patch.object(sys, "argv", ["package-project.py"]),
                    patch("builtins.input", side_effect=["1", answer]) as prompt,
                    patch.object(builder.Environment, "check_commands", return_value=True),
                    patch.multiple(builder, BUILD=root / "BUILD", RUNTIME=runtime),
                    patch.object(builder.subprocess, "run", side_effect=stage_python) as run,
                    patch.object(builder, "install_runtime_dependencies"),
                    patch.object(builder, "check_runtime"),
                    redirect_stdout(io.StringIO()),
                ):
                    self.assertEqual(builder.main(), 0)
                    self.assertEqual(prompt.call_count, 2)
                    self.assertIn("No portable Python environment found in deps/python. Create one?", prompt.call_args.args[0])
                    if answer == "y":
                        run.assert_called_once()
                        self.assertTrue(builder.interpreter(runtime).is_file())
                        self.assertEqual(list(runtime.parent.iterdir()), [runtime])
                    else:
                        run.assert_not_called()
                        self.assertEqual(runtime.exists(), existing_directory)
                        if existing_directory:
                            self.assertEqual(list(runtime.iterdir()), [])

    def test_invalid_command_combinations_exit_before_work(self) -> None:
        for args in (["unknown"], ["build-runtime", "--with-resources"]):
            with (
                self.subTest(args=args),
                patch.object(sys, "argv", ["package-project.py", *args]),
                patch.object(builder.Menu, "select") as menu,
                patch.object(builder.Environment, "check_commands") as check,
                redirect_stderr(io.StringIO()),
                self.assertRaises(SystemExit) as error,
            ):
                builder.main()
            self.assertEqual(error.exception.code, 2)
            menu.assert_not_called()
            check.assert_not_called()

    def test_update_reuses_cpython_and_next_build_only_verifies(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            runtime = Path(folder) / "python"
            python = builder.interpreter(runtime)
            python.parent.mkdir(parents=True)
            python.write_bytes(b"original interpreter")
            marker = runtime / builder.RECEIPT
            marker.write_text(f"v2 {builder.TARGET} cpython-{builder.PYTHON_VERSION} old\n")
            requirements = Path(folder) / "requirements.txt"
            requirements.write_text("gmsh\n")
            with (
                patch.multiple(builder, RUNTIME=runtime, REQUIREMENTS=requirements),
                patch.object(builder.subprocess, "run") as run,
                patch.object(builder, "staging_directory") as stage,
                patch.object(sys, "executable", str(python)),
                patch.dict(sys.modules, {"distlib.scripts": None}),
                patch.object(builder, "check_runtime") as verify,
            ):
                builder.prepare_runtime(refresh=False)
                install, rewrite = run.call_args_list
                command = install.args[0]
                self.assertEqual(command[:4], ["uv", "pip", "install", "--python"])
                self.assertEqual(command[4], python)
                self.assertIn("--exact", command)
                self.assertEqual(command[-2:], ["-r", requirements])
                self.assertEqual(python.read_bytes(), b"original interpreter")
                self.assertEqual(rewrite.args[0], [python, "-I", ROOT / "_portable_entry_points.py", runtime])
                stage.assert_not_called()

                verify.reset_mock()
                builder.prepare_runtime(refresh=False)
                verify.assert_called_once_with(runtime)
                self.assertEqual(run.call_count, 2)

    def test_failed_in_place_update_leaves_receipt_pending_for_retry(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            runtime = Path(folder) / "python"
            python = builder.interpreter(runtime)
            python.parent.mkdir(parents=True)
            python.touch()
            receipt = f"v2 {builder.TARGET} cpython-{builder.PYTHON_VERSION} old\n"
            (runtime / builder.RECEIPT).write_text(receipt)
            with (
                patch.object(builder, "RUNTIME", runtime),
                patch.object(builder.subprocess, "run", side_effect=subprocess.CalledProcessError(1, "uv")),
                self.assertRaises(subprocess.CalledProcessError),
            ):
                builder.prepare_runtime(refresh=False)
            self.assertTrue(python.exists())
            self.assertEqual((runtime / builder.RECEIPT).read_text(), receipt.replace(" old", " pending"))
            self.assertEqual(list(Path(folder).iterdir()), [runtime])
            with (
                patch.object(builder, "RUNTIME", runtime),
                patch.object(builder.subprocess, "run") as run,
                patch.object(builder, "check_runtime"),
            ):
                builder.prepare_runtime(refresh=False)
                self.assertEqual(run.call_args_list[0].args[0][4], python)
                self.assertNotIn("pending", (runtime / builder.RECEIPT).read_text())

    def test_clean_rebuild_requires_conda_before_work_or_resource_prompt(self) -> None:
        for args, answers in (([], ["3"]), (["package", "--refresh"], []), (["build-runtime", "--refresh"], [])):
            with (
                self.subTest(args=args),
                patch.object(sys, "argv", ["package-project.py", *args]),
                patch("builtins.input", side_effect=answers),
                patch.object(builder.Environment, "get_conda_env", return_value=None),
                patch.object(builder.Environment, "check_commands") as check,
                patch.object(builder, "prepare_runtime") as prepare,
                redirect_stdout(io.StringIO()),
                redirect_stderr(io.StringIO()) as error,
            ):
                self.assertEqual(builder.main(), 1)
                self.assertIn("conda run", error.getvalue())
                check.assert_not_called()
                prepare.assert_not_called()

    @unittest.skipUnless(os.name == "nt", "Windows ACL inheritance")
    def test_staging_inherits_the_same_permissions_as_an_ordinary_directory(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            parent = Path(folder)
            reference = parent / "reference"
            reference.mkdir()
            with builder.staging_directory(parent, "archive") as stage:
                expected = subprocess.check_output(["icacls", "."], cwd=reference)
                self.assertEqual(subprocess.check_output(["icacls", "."], cwd=stage), expected)

    def test_archive_uses_working_tree_and_preserves_prior_output_on_failure(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            build = root / "BUILD"
            build.mkdir()
            runtime = root / "deps/python"
            for name in (*builder.ROOT_FILES, "tools/demo.py", "tools/private/model.json",
                         "tools/local.patch.yaml", "utils/__init__.py", "launcher/window.ui", "deps/python/python",
                         "deps/python/__pycache__/local.pyc", "deps/ocr-models/model.onnx", "deps/tools/helper"):
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"fixture")
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            subprocess.run(["git", "add", "--", "tools/demo.py", "tools/private", "utils", "launcher"], cwd=root, check=True)
            (root / "tools/demo.py").write_bytes(b"working tree")
            with patch.multiple(builder, ROOT=root, BUILD=build, RUNTIME=runtime):
                base_files = list(builder.release_files(False))
                self.assertIn(runtime / "python", base_files)
                self.assertNotIn(root / "deps/tools/helper", base_files)
                self.assertNotIn(root / "deps/ocr-models/model.onnx", base_files)
                archive = builder.write_archive(True)
                if zipfile.is_zipfile(archive):
                    with zipfile.ZipFile(archive) as release:
                        names = release.namelist()
                        self.assertEqual(release.read("tools/demo.py"), b"working tree")
                else:
                    with tarfile.open(archive) as release:
                        names = release.getnames()
                        script = release.extractfile("tools/demo.py")
                        assert script is not None
                        self.assertEqual(script.read(), b"working tree")
                self.assertIn("tools/private/model.json", names)
                self.assertIn("launcher/window.ui", names)
                self.assertIn("deps/ocr-models/model.onnx", names)
                self.assertIn("deps/tools/helper", names)
                self.assertNotIn("tools/local.patch.yaml", names)
                self.assertNotIn("deps/python/__pycache__/local.pyc", names)
                original = archive.read_bytes()
                (root / "LICENSE").unlink()
                with self.assertRaises(FileNotFoundError):
                    builder.write_archive(True)
                self.assertEqual(archive.read_bytes(), original)

    @unittest.skipUnless(os.name == "nt", "Windows junctions")
    def test_archive_rejects_resource_junctions(self) -> None:
        import _winapi

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            target = root / "real-tools"
            target.mkdir()
            tools = root / "deps" / "tools"
            tools.mkdir(parents=True)
            _winapi.CreateJunction(str(target), str(tools / "alias"))
            build = root / "BUILD"
            build.mkdir()
            with (
                patch.multiple(builder, ROOT=root, ROOT_FILES=(), RUNTIME=root / "deps/python", BUILD=build),
                patch.object(builder.subprocess, "check_output", return_value=b""),
                self.assertRaisesRegex(ValueError, "is a junction"),
            ):
                builder.write_archive(with_resources=True)
            self.assertEqual(list(build.iterdir()), [])
