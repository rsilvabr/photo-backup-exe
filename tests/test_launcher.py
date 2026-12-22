"""The launcher's routing and the environment it gives the scripts.

    python -m pytest tests/test_launcher.py
"""
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import photo_backup_exe as exe   # noqa: E402

SCRIPTS = ["photo_backup.py", "selective_backup.py", "manifest_backup.py",
           "restore_backup.py", "captureone_backup.py", "mirror_backup.py"]


@pytest.fixture
def app(tmp_path, monkeypatch):
    root = tmp_path / "伊豆沼 [app] 100% & co"
    (root / "scripts").mkdir(parents=True)
    for name in SCRIPTS:
        (root / "scripts" / name).write_text("", encoding="utf-8")
    monkeypatch.setattr(exe, "APP", root)
    monkeypatch.setattr(exe, "SCRIPTS", root / "scripts")
    monkeypatch.delenv("PHOTOBACKUP_LOG_DIR", raising=False)
    monkeypatch.setattr(sys, "path", list(sys.path))
    return root


@pytest.mark.parametrize("name, script", [
    ("backup", "selective_backup.py"),
    ("MANIFEST", "manifest_backup.py"),
    ("restore", "restore_backup.py"),
    ("captureone", "captureone_backup.py"),
    ("mirror", "mirror_backup.py"),
])
def test_a_backend_by_name(app, name, script):
    path, args = exe._resolve([name, "--source", r"G:\伊豆沼 [FINAL]", "--dry-run"])
    assert path == app / "scripts" / script
    assert args == ["--source", r"G:\伊豆沼 [FINAL]", "--dry-run"]


@pytest.mark.parametrize("script", SCRIPTS[1:])
def test_the_menu_starts_a_backend_by_its_path(app, script):
    """photo_backup.py runs [sys.executable, <scripts>\\x.py, ...]."""
    full = str(app / "scripts" / script)
    path, args = exe._resolve([full, "--dest", r"H:\BACKUP", "--yes"])
    assert path == Path(full).resolve()
    assert args == ["--dest", r"H:\BACKUP", "--yes"]


def test_a_script_outside_the_package_is_refused(app, tmp_path):
    other = tmp_path / "evil.py"
    other.write_text("", encoding="utf-8")
    with pytest.raises(SystemExit) as e:
        exe._resolve([str(other)])
    assert "not one of the bundled scripts" in str(e.value.code)


def test_a_missing_bundled_script_is_refused(app):
    with pytest.raises(SystemExit):
        exe._resolve([str(app / "scripts" / "mobile_backup.py")])


@pytest.mark.parametrize("argv", [[], ["--run-preset", "NIGHTLY"], ["--list-presets"],
                                  ["--help"], ["--version"]])
def test_everything_else_goes_to_the_menu(app, argv):
    assert exe._resolve(argv) == (app / "scripts" / "photo_backup.py", argv)


def test_the_menu_runs_with_its_arguments(app, monkeypatch):
    seen = {}
    monkeypatch.setattr(exe.runpy, "run_path",
                        lambda path, run_name: seen.update(path=path, argv=list(sys.argv),
                                                           run_name=run_name))
    monkeypatch.setattr(sys, "argv", ["photo-backup.exe", "--run-preset", "NIGHTLY H"])
    exe.main()
    menu = str(app / "scripts" / "photo_backup.py")
    assert seen == {"path": menu, "argv": [menu, "--run-preset", "NIGHTLY H"],
                    "run_name": "__main__"}


def test_the_logs_go_to_localappdata(app, monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    exe._setup_environment()
    assert os.environ["PHOTOBACKUP_LOG_DIR"] == str(tmp_path / "local" / "photo-backup" / "Logs")
    assert sys.path[0] == str(app / "scripts")


def test_a_log_dir_already_set_is_kept(app, monkeypatch):
    monkeypatch.setenv("PHOTOBACKUP_LOG_DIR", r"D:\my logs")
    exe._setup_environment()
    assert os.environ["PHOTOBACKUP_LOG_DIR"] == r"D:\my logs"


# ---- jxl-photo: what the launcher supplies where the scripts start a program ----

@pytest.fixture
def frozen(tmp_path, monkeypatch):
    """As inside the program: sys.executable is photo-backup.exe."""
    program = str(tmp_path / "photo-backup.exe")
    monkeypatch.setattr(sys, "executable", program)
    monkeypatch.setattr(exe, "_python_found", None)
    monkeypatch.delenv("PHOTOBACKUP_PYTHON", raising=False)
    monkeypatch.setenv("PATH", "")
    monkeypatch.setattr(exe, "_registered_pythons", list)
    return program


REAL_PYTHON = sys.executable


def test_a_script_of_the_program_is_started_as_it_is(frozen, monkeypatch):
    monkeypatch.setattr(exe, "_python", lambda: pytest.fail("no Python is needed"))
    args = [frozen, r"C:\app\scripts\mirror_backup.py", "--dest", "H:\\B"]
    assert exe._command(args) == args
    assert exe._command("taskkill /T") == "taskkill /T"
    assert exe._command(["taskkill", "-B"]) == ["taskkill", "-B"]


@pytest.mark.parametrize("rest", [["-B", r"C:\jxl\jxl_photo.py", "encode", "--version"],
                                  ["-c", "code", r"C:\jxl", "jxl_tiff_encoder", "--serve"]])
def test_a_jxl_photo_script_gets_the_python_of_the_computer(frozen, monkeypatch, rest):
    monkeypatch.setenv("PHOTOBACKUP_PYTHON", REAL_PYTHON)
    monkeypatch.setattr(exe, "PYTHON_PACKAGES", ("json",))
    command = exe._command([frozen, *rest])
    assert command[1:] == rest
    assert os.path.normcase(command[0]) == os.path.normcase(REAL_PYTHON)


def test_popen_starts_that_python_directly(frozen, monkeypatch):
    monkeypatch.setenv("PHOTOBACKUP_PYTHON", REAL_PYTHON)
    monkeypatch.setattr(exe, "PYTHON_PACKAGES", ("json",))
    process = exe._Popen([frozen, "-c", "import os, sys; print(os.getpid(), sys.argv[1])", "伊 %"],
                         stdout=subprocess.PIPE, env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    out = process.communicate()[0].decode("utf-8").split(maxsplit=1)
    assert out[1].strip() == "伊 %"
    if sys.prefix == sys.base_prefix:       # a venv's python.exe starts the real one
        assert int(out[0]) == process.pid


def test_without_python_the_reason_is_said_once(frozen, capsys):
    for _ in range(2):
        with pytest.raises(OSError):
            exe._command([frozen, "-B", "jxl_photo.py"])
    err = capsys.readouterr().err
    assert err.count("none was found on this computer") == 1
    assert "jxl-photo.exe" in err and "PHOTOBACKUP_PYTHON" in err


def test_a_chosen_python_that_does_not_start_is_not_replaced(frozen, monkeypatch, capsys):
    monkeypatch.setenv("PHOTOBACKUP_PYTHON", r"C:\nowhere\python.exe")
    monkeypatch.setattr(exe, "_python_candidates", lambda: pytest.fail("only the chosen one"))
    with pytest.raises(OSError):
        exe._python()
    assert r"PHOTOBACKUP_PYTHON is not a Python" in capsys.readouterr().err


def test_the_first_python_with_the_packages_is_used(frozen, monkeypatch, capsys):
    answers = {"old": [[3, 8], "old", []], "bare": [[3, 15], "bare", ["numpy", "PIL"]],
               "broken": None, "good": [[3, 12], "good", []], "later": [[3, 13], "later", []]}
    monkeypatch.setattr(exe, "_probe", answers.get)
    monkeypatch.setattr(exe, "_python_candidates", lambda: list(answers))
    assert exe._python() == "good" and capsys.readouterr().err == ""
    monkeypatch.setattr(exe, "_python_found", None)
    monkeypatch.setattr(exe, "_python_candidates", lambda: ["broken", "bare"])
    assert exe._python() == "bare"
    assert '"bare" -m pip install numpy pillow' in capsys.readouterr().err


def test_the_store_s_python_exe_is_never_a_candidate(frozen, monkeypatch, tmp_path):
    folders = [tmp_path / "Microsoft" / "WindowsApps", tmp_path / "Python312"]
    for folder in folders:
        folder.mkdir(parents=True)
        (folder / "python.exe").write_bytes(b"")
    monkeypatch.setenv("PATH", os.pathsep.join(map(str, folders)))
    monkeypatch.setattr(exe, "_registered_pythons",
                        lambda: [str(tmp_path / "gone" / "python.exe"),
                                 str(folders[1] / "python.exe")])
    assert list(exe._python_candidates()) == [str(folders[1] / "python.exe")]


def test_the_djxl_of_jxl_photo_exe_is_used_when_path_has_none(frozen, monkeypatch, tmp_path):
    folder = tmp_path / "jxl-photo 伊豆沼 [x]"
    libjxl = folder / "tools" / "libjxl"
    libjxl.mkdir(parents=True)
    (libjxl / "djxl.exe").write_bytes(b"")
    monkeypatch.setenv("PATH", r"C:\some folder")
    args = [str(folder / "jxl-photo.exe"), "encode", "--version"]
    assert exe._command(args) == args
    assert os.environ["PATH"] == r"C:\some folder" + os.pathsep + str(libjxl)
    exe._command(args)
    assert os.environ["PATH"].count(str(libjxl)) == 1


def test_a_djxl_on_path_stays_the_one_used(frozen, monkeypatch, tmp_path):
    own, libjxl = tmp_path / "own", tmp_path / "j" / "tools" / "libjxl"
    for folder in (own, libjxl):
        folder.mkdir(parents=True)
        (folder / "djxl.exe").write_bytes(b"")
    monkeypatch.setenv("PATH", str(own))
    exe._command([str(tmp_path / "j" / "jxl-photo.exe"), "encode"])
    assert os.environ["PATH"] == str(own)


def test_the_scripts_popen_is_replaced_only_in_the_program(app, monkeypatch):
    monkeypatch.setattr(subprocess, "Popen", exe._real_popen)
    exe._setup_environment()
    assert subprocess.Popen is exe._real_popen
