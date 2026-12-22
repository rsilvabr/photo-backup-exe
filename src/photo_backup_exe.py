"""photo-backup.exe: photo-backup as a Windows program, no Python needed.

The photo-backup scripts ship unchanged in `scripts/` next to the program.
This launcher only routes:

    photo-backup.exe                           the interactive menu (photo_backup.py)
    photo-backup.exe --run-preset NAME ...     the menu, with its own options
    photo-backup.exe backup|manifest|restore|captureone|mirror ARGS
                                               one backend directly
    photo-backup.exe <scripts>\\<name>.py ARGS
                                               how the menu starts a backend: it
                                               runs [sys.executable, script, ...],
                                               and sys.executable is this program

Before running anything it sends the logs, unless PHOTOBACKUP_LOG_DIR is set,
to %LOCALAPPDATA%\\photo-backup\\Logs instead of the program folder.

photo-backup also starts jxl-photo (TIFF and JPEG kept as JXL). Two things the
scripts take for granted are not true inside this program, and the launcher
supplies them where a program is started (_Popen), the scripts unchanged:

- a jxl_photo.py is started with sys.executable, which here is not a Python:
  it gets the Python of this computer (_python), or a message that says what
  is missing;
- a TIFF needs libjxl's djxl on PATH: jxl-photo.exe brings its own, which is
  used when PATH has none (_offer_djxl).
"""

import json
import os
import runpy
import shutil
import subprocess
import sys
from pathlib import Path

BACKENDS = {
    "backup": "selective_backup.py",
    "manifest": "manifest_backup.py",
    "restore": "restore_backup.py",
    "captureone": "captureone_backup.py",
    "mirror": "mirror_backup.py",
}
MENU = "photo_backup.py"


def _app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent / "build" / "app"


APP = _app_dir()
SCRIPTS = APP / "scripts"


def _setup_environment() -> None:
    if not os.environ.get("PHOTOBACKUP_LOG_DIR"):
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home())
        os.environ["PHOTOBACKUP_LOG_DIR"] = str(base / "photo-backup" / "Logs")
    # The scripts import each other (`import selective_backup as sb`): the
    # copies in scripts\ are the only ones (the build leaves them out of the
    # program itself), so an edit of their settings is what runs.
    sys.path.insert(0, str(SCRIPTS))
    if getattr(sys, "frozen", False):
        # PyInstaller puts _internal\ in the DLL search path, and every program
        # started from here inherits it: another Python, or jxl-photo.exe, must
        # find its own DLLs, not this program's.
        import ctypes
        ctypes.windll.kernel32.SetDllDirectoryW(None)
        subprocess.Popen = _Popen


# --- jxl-photo ---------------------------------------------------------------
PYTHON_MIN = (3, 9)                 # jxl-photo's own minimum
# What jxl_photo.py's scripts import: a Python that has them all is preferred.
PYTHON_PACKAGES = ("numpy", "tifffile", "PIL", "imagecodecs")
_PROBE = ("import importlib.util as u, json, sys\n"
          "print(json.dumps([list(sys.version_info[:2]), sys.executable, "
          "[m for m in sys.argv[1:] if u.find_spec(m) is None]]))")
_real_popen = subprocess.Popen
_python_found = None                # (path or None, message or None), asked once


class _Popen(_real_popen):
    """subprocess.Popen for the scripts (subprocess.run uses it too), with the
    command line they mean (_command). Replacing it here, and not starting the
    Python from a second photo-backup.exe, keeps jxl-photo the direct child:
    its process number, its pipes and Ctrl+C are what photo-backup expects."""

    def __init__(self, args, *rest, **kwargs):
        super().__init__(_command(args), *rest, **kwargs)


def _command(args):
    if not isinstance(args, (list, tuple)) or not args:
        return args
    first = str(args[0])
    if first == sys.executable:
        # [sys.executable, "-B", jxl_photo.py, ...] or [..., "-c", code, ...]:
        # not one of the scripts of this program (_resolve), a Python's work.
        if len(args) > 1 and args[1] in ("-B", "-c"):
            return [_python(), *args[1:]]
    elif os.path.basename(first).casefold() == "jxl-photo.exe":
        _offer_djxl(os.path.dirname(first))
    return args


def _offer_djxl(folder) -> None:
    """Put the djxl that comes with jxl-photo.exe last on this program's PATH,
    when PATH has none."""
    libjxl = os.path.join(folder, "tools", "libjxl")
    if os.path.isfile(os.path.join(libjxl, "djxl.exe")) and shutil.which("djxl") is None:
        os.environ["PATH"] = os.pathsep.join(
            part for part in (os.environ.get("PATH", ""), libjxl) if part)


def _python() -> str:
    """The Python that runs a jxl_photo.py. None: the reason is printed, once,
    and OSError raised (photo-backup then says that jxl-photo did not answer)."""
    global _python_found
    if _python_found is None:
        _python_found = _find_python()
        if _python_found[1]:
            print(f"photo-backup: {_python_found[1]}", file=sys.stderr, flush=True)
    if _python_found[0] is None:
        raise FileNotFoundError(_python_found[1])
    return _python_found[0]


def _find_python():
    """(path, None), (path, what it lacks) or (None, why)."""
    chosen = os.environ.get("PHOTOBACKUP_PYTHON", "").strip().strip('"')
    lacking = None
    for candidate in [chosen] if chosen else _python_candidates():
        answer = _probe(candidate)
        if answer is None or tuple(answer[0]) < PYTHON_MIN:
            continue
        if not answer[2]:
            return answer[1], None
        lacking = lacking or answer
    if lacking:
        packages = " ".join("pillow" if name == "PIL" else name for name in lacking[2])
        return lacking[1], (f"the Python that runs jxl_photo.py lacks packages it needs. Install "
                            f'them: "{lacking[1]}" -m pip install {packages}')
    minimum = ".".join(map(str, PYTHON_MIN))
    if chosen:
        return None, (f"PHOTOBACKUP_PYTHON is not a Python {minimum} or newer that starts: "
                      f"{chosen}")
    return None, (f"jxl_photo.py needs Python {minimum} or newer, and none was found on this "
                  f"computer. Use jxl-photo.exe instead (it needs no Python: "
                  f"https://github.com/rsilvabr/jxl-photo-exe), or set PHOTOBACKUP_PYTHON to "
                  f"the path of a python.exe")


def _python_candidates():
    """Every python.exe on PATH, then the installed ones (PEP 514, newest
    first). Never the WindowsApps ones: those can be the stub that opens the
    Microsoft Store, or install a Python by themselves."""
    seen = set()
    on_path = [os.path.join(folder.strip('"'), "python.exe")
               for folder in os.environ.get("PATH", "").split(os.pathsep) if folder.strip('" ')]
    for path in on_path + _registered_pythons():
        key = os.path.normcase(os.path.abspath(path))
        if (key not in seen and os.path.join("microsoft", "windowsapps") not in key
                and os.path.isfile(path)):
            seen.add(key)
            yield path


def _registered_pythons():
    import winreg
    found = []
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(root, r"Software\Python\PythonCore") as core:
                tags = [winreg.EnumKey(core, i) for i in range(winreg.QueryInfoKey(core)[0])]
                for tag in tags:
                    try:
                        with winreg.OpenKey(core, tag + r"\InstallPath") as key:
                            path = winreg.QueryValueEx(key, "ExecutablePath")[0]
                    except OSError:
                        continue
                    number = tag.split("-")[0].split(".")
                    if "-32" not in tag and all(part.isdigit() for part in number):
                        found.append((tuple(map(int, number)), str(path)))
        except OSError:
            continue
    return [path for _number, path in sorted(found, key=lambda item: item[0], reverse=True)]


def _probe(path):
    """[[major, minor], its sys.executable, [packages it lacks]], or None when
    it is not a Python that starts."""
    try:
        run = subprocess.run([path, "-c", _PROBE, *PYTHON_PACKAGES], stdin=subprocess.DEVNULL,
                             capture_output=True, text=True, encoding="utf-8",
                             errors="replace", timeout=60,
                             env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        answer = json.loads(run.stdout)
        return answer if len(answer) == 3 else None
    except (OSError, ValueError, TypeError, subprocess.SubprocessError):
        return None


def _resolve(argv):
    """(script path, remaining arguments) for this command line."""
    if argv:
        first = argv[0]
        if first.lower() in BACKENDS:
            return SCRIPTS / BACKENDS[first.lower()], argv[1:]
        if first.lower().endswith(".py"):
            script = Path(first).resolve()
            # Only the bundled scripts: this is not a general Python launcher.
            if script.parent == SCRIPTS.resolve() and script.is_file():
                return script, argv[1:]
            sys.exit(f"photo-backup: not one of the bundled scripts: {first}")
    return SCRIPTS / MENU, argv


def main() -> None:
    # A redirected stdout falls back to the ANSI code page, where a path in
    # Japanese cannot be printed (the scripts do the same).
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    _setup_environment()
    script, args = _resolve(sys.argv[1:])
    sys.argv = [str(script)] + list(args)
    runpy.run_path(str(script), run_name="__main__")


if __name__ == "__main__":
    main()
