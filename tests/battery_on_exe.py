"""Drives the built photo-backup.exe end to end, without Python on PATH.

    python tests/battery_on_exe.py [--app <folder>] [--work <folder>]
                                   [--real <photo folder>] [--keep]
                                   [--jxlphoto <folder>] [--jxlphoto-py <folder>]
                                   [--fixtures <folder>]

--app is the unzipped package (default: the newest folder in dist/). The
program runs from a copy in a HOSTILE folder (Japanese, brackets, a space, %
and &) whose files all carry the "downloaded from the internet" mark
(Zone.Identifier, ZoneId=3) that Explorer gives the files of a downloaded zip.

--jxlphoto is the unzipped jxl-photo-exe package (photo-backup's jxl-photo for
TIFF and JPEG kept as JXL; it runs from a copy in a hostile folder too).
Without it those sections are not run. --jxlphoto-py is a folder with
jxl_photo.py: it runs with the Python that runs this battery, which then needs
jxl-photo's packages. --fixtures holds real photos (JPEG_varied\\,
TIFF_scans_varied\\), copied into --work, never changed.

Every photo is SYNTHETIC, in --work (default: a folder in %TEMP%), except
--fixtures and --real: a real photo folder that only gets a --dry-run
(read-only, nothing is written next to it). Capture One's folders are fake ones
in --work too (PHOTOBACKUP_C1_*), and so are the settings file
(PHOTOBACKUP_CONFIG) and the logs (PHOTOBACKUP_LOG_DIR): nothing of this PC's
Capture One, presets or logs is read or changed. LOCALAPPDATA stays as it is (a
Python started with another one can register itself there); that the logs go to
%LOCALAPPDATA% by default is checked by tests/test_launcher.py.

Checks: each backend by name, a backup / re-run / verify / restore round trip
with bytes compared, a destination path past 260 characters, a manifest
(analyze, copy, verify), the mirror (dry run, run, a file gone to the trash; a
first export, a renamed shoot, one with other dates, photos numbered anew,
--follow, a listed folder that is gone), Capture One's own files (backup, verify, restore), the menu
(closed stdin, a preset run unattended, which goes through the menu's [sys.executable,
script.py] route), an edit of a setting in scripts\\selective_backup.py
reaching the backends that import it, TIFF and JPEG kept as JXL and restored
(with jxl-photo.exe, with the copy kept in the backup, with jxl_photo.py),
Ctrl+C and a hard stop followed by --resume, no process left behind, and that
the source tree is byte for byte the same afterwards.

The report lands in AI_tools/ of this repo.
"""

import argparse
import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MOTW = "[ZoneTransfer]\r\nZoneId=3\r\n"
HOSTILE = "伊豆沼 [app] 100% & co"


class Battery:
    def __init__(self):
        self.results, self.skips, self.section_name = [], [], ""

    def section(self, name):
        self.section_name = name
        print(f"\n== {name}", flush=True)

    def check(self, label, ok, detail=""):
        self.results.append((self.section_name, label, bool(ok), detail))
        print(f"   {'PASS' if ok else 'FAIL'}  {label}" + (f"  ({detail})" if detail and not ok else ""),
              flush=True)
        return ok


def _mark_downloaded(folder):
    n = 0
    for f in folder.rglob("*"):
        if f.is_file():
            with open(str(f) + ":Zone.Identifier", "w", encoding="ascii") as fh:
                fh.write(MOTW)
            n += 1
    return n


def _write(path, size):
    path.parent.mkdir(parents=True, exist_ok=True)
    # As full of detail as a photo, and always the same for a name and a size: of a file with next to
    # nothing in it the mirror can't tell whether it is gone, so its copy would stay (v0.14.3).
    path.write_bytes(random.Random(f"{path.name} {size}").randbytes(size))


def _tree(root):
    """A session with Nikon / AdobeRGB / Canon / scan names, an export folder,
    Capture One and NX Studio edits, outtakes, a folder without export, and
    paths with Japanese, Portuguese, brackets, `～` and `%`."""
    s = root / "2025" / "251223_São Luís [FINAL]" / "02_D200 ～ 伊豆沼 100%"
    files = {
        "DSC_9360.NEF": 300_000, "DSC_9360.JPG": 90_000, "DSC_9360.xmp": 400,
        "_DSC6489.NEF": 310_000, "_DSC6489.xmp": 410,
        "IMG_0014.CR2": 280_000, "000037.tif": 150_000,
        "_EXPORT/16B_JXL/DSC_9360_ProPhoto-g22_v1.jxl": 120_000,
        "_EXPORT/sRGB/_DSC6489_sRGB_v1.jpg": 60_000,
        "_EXPORT/WEB/IMG_0014.jpg": 30_000,
        "_EXPORT/WEB/000037.jpg": 30_000,
        "CaptureOne/Settings166/DSC_9360.NEF.cos": 5_000,
        "CaptureOne/Cache/Proxies/DSC_9360.NEF.cop": 50_000,
        "NKSC_PARAM/_DSC6489.NEF.nksc": 3_000,
        "_OUTTAKES/DSC_9361.NEF": 300_000,
        "DSC_9999.NEF": 300_000,
    }
    for rel, size in files.items():
        _write(s / rel, size)
    deep = s / ("very long folder name " * 4).strip() / ("another long folder name " * 4).strip()
    _write(deep / "Lightroom_Export" / "DSC_0001.jpg", 20_000)
    _write(deep / "DSC_0001.NEF", 200_000)
    # Not "not exported yet": any folder name containing "export" IS an export folder.
    _write(root / "2025" / "251224_ainda sem edição" / "DSC_0100.NEF", 100_000)
    return s


def _snapshot(root):
    out = {}
    for f in sorted(Path(root).rglob("*")):
        if f.is_file():
            st = f.stat()
            out[str(f.relative_to(root))] = (st.st_size, st.st_mtime_ns,
                                             hashlib.sha256(f.read_bytes()).hexdigest())
    return out


def _env(work, extra=None):
    """No Python on PATH: only Windows' own folders."""
    system_root = os.environ.get("SystemRoot", r"C:\Windows")
    keep = {k: v for k, v in os.environ.items()
            if k.upper() not in ("PATH", "PYTHONPATH", "PYTHONHOME", "PHOTOBACKUP_PYTHON",
                                 "VIRTUAL_ENV")}
    keep["PATH"] = os.pathsep.join([str(Path(system_root) / "System32"), system_root,
                                    str(Path(system_root) / "System32" / "Wbem")])
    keep["PHOTOBACKUP_LOG_DIR"] = str(work / "Logs")
    keep["PHOTOBACKUP_CONFIG"] = str(work / "config.json")
    keep["PHOTOBACKUP_C1_LOCALAPPDATA"] = str(work / "c1" / "local")
    keep["PHOTOBACKUP_C1_INSTALL"] = str(work / "c1" / "install")
    keep["PHOTOBACKUP_C1_WINDOWS_COLOR"] = str(work / "c1" / "color")
    keep.update(extra or {})
    return keep


def _left_behind(work, wait_s=20):
    """The processes that run from `work` or whose command line names it (not
    this battery's own, nor what started it), after at most `wait_s`."""
    query = ("Get-CimInstance Win32_Process | ForEach-Object { '{0}|{1}|{2}|{3}' -f "
             "$_.ProcessId, $_.ParentProcessId, $_.ExecutablePath, ($_.CommandLine -replace '\\s+', ' ') }")
    until = time.time() + wait_s
    while True:
        r = subprocess.run(["powershell", "-NoProfile", "-Command",
                            "[Console]::OutputEncoding=[Text.Encoding]::UTF8; " + query],
                           stdin=subprocess.DEVNULL, capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        rows = [line.split("|", 3) for line in r.stdout.splitlines() if line.count("|") >= 3]
        rows = {int(pid): (int(parent), path, line) for pid, parent, path, line in rows}
        if os.getpid() not in rows:
            return ["the processes could not be listed"]
        mine, pid = set(), os.getpid()
        while pid in rows and pid not in mine:
            mine.add(pid)
            pid = rows[pid][0]
        key = str(work).casefold()
        left = [f"{pid} {path or line}" for pid, (_parent, path, line) in rows.items()
                if pid not in mine and (key in path.casefold() or key in line.casefold())]
        if not left or time.time() > until:
            return left
        time.sleep(1)


def _talk(exe, args, env, cwd, answers, timeout=600):
    """Run the program and type each answer once its prompt shows: [(prompt,
    answer), ...] in order. (rc, output)."""
    process = subprocess.Popen([str(exe)] + [str(x) for x in args], env=env, cwd=str(cwd),
                               stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT)
    said = bytearray()

    def read():
        while chunk := process.stdout.read1(65536):
            said.extend(chunk)
    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    start, until = 0, time.time() + timeout
    for prompt, answer in answers:
        prompt = prompt.encode("utf-8")
        while (at := said.find(prompt, start)) < 0 and process.poll() is None:
            if time.time() > until:
                break
            time.sleep(0.05)
        if at < 0:
            break
        start = at + len(prompt)
        process.stdin.write((answer + "\r\n").encode("utf-8"))
        process.stdin.flush()
    try:
        process.stdin.close()
    except OSError:
        pass
    try:
        process.wait(max(1, until - time.time()))
    except subprocess.TimeoutExpired:
        process.kill()          # what it started ends by itself: its input is closed
        process.wait()
    reader.join(10)
    return process.returncode, bytes(said).decode("utf-8", "replace")


def _stored(dest):
    return {str(f.relative_to(dest)) for f in Path(dest).rglob("*")
            if f.is_file() and "_photo_backup" not in f.relative_to(dest).parts}


def _mirror_section(b, run, work, env, exe):
    b.section("the mirror")
    src = work / "M" / "2024 旅行 [m]"
    for name in ("DSC_0001.NEF", "DSC_0002.NEF", "DSC_0003.NEF", "Porto/DSC_0004.NEF",
                 "Porto/DSC_0005.NEF", "Porto/DSC_0006.NEF"):
        _write(src / name, 60_000)
    manifest = work / "mirror 100% [m].csv"
    manifest.write_text(f"Folder,Mode,Originals\n{src},2+,raw+jpeg\n", encoding="utf-8")
    dest = work / "MH [伊豆沼]"
    dest.mkdir()
    base = ["mirror", "--manifest", manifest, "--dest", dest]
    rc, out = run("mirror-dry-run", [*base, "--dry-run"])
    b.check("--dry-run: rc 0, nothing written to the destination",
            rc == 0 and not any(dest.iterdir()), f"rc={rc}")
    rc, out = run("mirror-copy", [*base, "--yes"])
    first = _stored(dest)
    b.check("run: rc 0, the 6 files are in the backup", rc == 0 and len(first) == 6,
            f"rc={rc} {len(first)} files")
    (src / "Porto" / "DSC_0005.NEF").unlink()
    _write(src / "DSC_0002.NEF", 70_000)
    old = next(f for f in dest.rglob("DSC_0005.NEF")).read_bytes()
    rc, out = run("mirror-again", [*base, "--yes"])
    now = _stored(dest)
    gone = first - now
    b.check("a file gone from the source left the backup, and only it",
            rc == 0 and len(gone) == 1 and next(iter(gone)).endswith("DSC_0005.NEF")
            and len(now) == 5, f"rc={rc} {gone}")
    trash = list((dest / "_photo_backup" / "trash").rglob("DSC_0005.NEF"))
    b.check("it is in the backup's trash, the same bytes",
            len(trash) == 1 and trash[0].read_bytes() == old, f"{len(trash)} found")
    b.check("the changed file was replaced, its old copy is in trash_versions",
            next(f for f in dest.rglob("DSC_0002.NEF") if "_photo_backup" not in f.parts)
            .stat().st_size == 70_000
            and any((dest / "_photo_backup" / "trash_versions").rglob("DSC_0002*")))
    rc, out = run("mirror-show-trash", ["mirror", "--dest", dest, "--show-trash"])
    b.check("--show-trash: rc 0", rc == 0, f"rc={rc}")
    b.check("no lock is left", not (dest / "_photo_backup" / "mirror.lock").exists())

    # From the menu. The preset goes on to the mirror without the menu's list of
    # this PC's drives; [8] itself is opened and left.
    (work / "config.json").write_text(json.dumps({"presets": {"ESPELHO 伊豆沼": {
        "kind": "mirror", "manifest": str(manifest), "dest": str(dest), "captureone": False}}},
        ensure_ascii=False), encoding="utf-8")
    (src / "Porto" / "DSC_0006.NEF").unlink()
    rc, out = _talk(exe, [], env, work, [
        ("Choose", "8"), ("[4] Empty the trash", "0"),      # the mirror's own menu, and back
        ("[0] Exit", "3"), ("Run which preset", "1"),       # the presets: this mirror
        ("Mirror now?", "y"), ("Run which preset", "0"), ("[0] Exit", "0")])
    (work / "_exe_logs" / "menu-mirror.log").write_text(f"rc={rc}\n\n{out}", encoding="utf-8")
    b.check("menu: [8] shows the mirror's menu, a mirror run from the menu asks once and removes "
            "one file", rc == 0 and "What is in the trash" in out and "Mirror now?" in out
            and "Traceback" not in out and len(_stored(dest)) == 4, f"rc={rc} {len(_stored(dest))}")
    _write(src / "Porto" / "DSC_0007.NEF", 60_000)
    rc, out = run("mirror-preset", ["--run-preset", "ESPELHO 伊豆沼"])
    b.check("--run-preset of a mirror: rc 0, the new file is in the backup",
            rc == 0 and any(n.endswith("DSC_0007.NEF") for n in _stored(dest)), f"rc={rc}")


def _shoots_section(b, run, work, env, exe):
    """What happens inside a shoot takes no copy out of a mirror (v0.14.2, v0.14.3)."""
    b.section("the mirror: shoots exported from, renamed, numbered anew")
    root = work / "S 旅行 [m] 5%"
    year, other = root / "2026", root / "2025"
    aso, rio, praia = year / "260412_阿蘇 [1] 5%", year / "260301_Rio", year / "260520_Praia"
    when = 1_766_000_000 * 10 ** 9 + 123_456_700

    def photos(folder, count, size, late=0, name="DSC_{:04d}.NEF"):
        """Every photo with bytes, a size and a date of its own."""
        for n in range(1, count + 1):
            path = folder / name.format(n)
            _write(path, size + n)
            path.write_bytes(f"<{folder.name} {n}>".encode() + path.read_bytes())
            os.utime(path, ns=(when + (late + size + n) * 60 * 10 ** 9,) * 2)

    def export(folder, count):
        photos(folder / "_EXPORT", count, 500, 100_000, "DSC_{:04d}_v1.jpg")

    def contents(folder, pattern="*.NEF"):
        return {f.read_bytes() for f in folder.rglob(pattern) if "_photo_backup" not in f.parts}

    photos(aso, 10, 1000)
    photos(rio, 60, 3000)
    photos(praia, 12, 5000)
    photos(other / "a", 4, 7000)
    manifest = work / "shoots 100% [m].csv"
    manifest.write_text("Folder,Mode,Originals,Mirror\n"
                        f"{year},1+,raw+jpeg,selection\n{other},1+,raw+jpeg,selection\n", encoding="utf-8")
    dest = work / "SH [伊豆沼]"
    dest.mkdir()
    base = ["mirror", "--manifest", manifest, "--dest", dest]
    rc, out = run("shoots-first", [*base, "--unattended"])
    b.check("the 86 photos of 4 shoots nobody exported from are in the backup",
            rc == 0 and len(contents(dest)) == 86, f"rc={rc} {len(contents(dest))}")

    export(aso, 3)
    rc, out = run("shoots-export", [*base, "--unattended"])
    b.check("Mirror=selection, 3 of 10 photos exported for the first time: the other 7 stay",
            rc == 0 and contents(aso) <= contents(dest) and len(contents(dest, "*_v1.jpg")) == 3,
            f"rc={rc} {len(contents(dest))}")
    b.check("the shoot is named, with the way to let them go", "STAY in the backup" in " ".join(out.split())
            and "--follow" in out)

    rio = rio.rename(year / "260301_Rio de Janeiro")
    export(rio, 2)
    export(praia, 1)
    rc, out = run("shoots-renamed", [*base, "--unattended"])
    b.check("a shoot renamed and exported from between two runs: its 60 photos are in the backup",
            rc == 0 and contents(rio) <= contents(dest), f"rc={rc} {len(contents(rio) - contents(dest))} missing")

    for path in rio.glob("*.NEF"):                                  # the camera's clock set right
        seen = path.stat().st_mtime_ns
        os.utime(path, ns=(seen + 3600 * 10 ** 9,) * 2)
    run("shoots-dates", [*base, "--unattended"])
    rio = rio.rename(year / "260301_Rio, the clock set right")
    rc, out = run("shoots-dates-renamed", [*base, "--unattended"])
    b.check("the dates of a shoot changed, a night, then it is renamed: its 60 photos are in the backup",
            rc == 0 and contents(rio) <= contents(dest), f"rc={rc} {len(contents(rio) - contents(dest))} missing")
    lost = (rio / "DSC_0050.NEF").read_bytes()
    (rio / "DSC_0050.NEF").unlink()
    rc, out = run("shoots-dates-deleted", [*base, "--unattended"])
    b.check("one photo of that shoot is deleted: its copy leaves, the other 59 stay",
            rc == 0 and lost not in contents(dest) and contents(rio) <= contents(dest),
            f"rc={rc} still there {lost in contents(dest)}, {len(contents(rio) - contents(dest))} missing")

    (praia / "DSC_0003.NEF").unlink()
    (praia / "DSC_0007.NEF").unlink()
    for n, path in enumerate(sorted(praia.glob("*.NEF")), 1):       # upwards: each new name is free
        path.rename(praia / f"DSC_{n:04d}.NEF")
    before = _snapshot(year)
    for night in (1, 2):
        rc, out = run(f"shoots-numbered-{night}", [*base, "--unattended"])
        b.check(f"2 of 12 photos deleted, the others numbered anew, night {night}: the 10 are in the backup",
                rc == 0 and contents(praia) <= contents(dest),
                f"rc={rc} {len(contents(praia) - contents(dest))} missing")

    held = _stored(dest)
    rc, out = run("follow-unattended", [*base, "--follow", aso, "--unattended"])
    b.check("--follow with nobody there: refused (rc 2), nothing leaves", rc == 2 and _stored(dest) == held,
            f"rc={rc}")
    for typed, label in (("6", "wrong"), ("7", "right")):
        rc, out = _talk(exe, [*base, "--follow", aso, "--yes"], env, work, [("To go on, type 7", typed)])
        (work / "_exe_logs" / f"follow-{label}.log").write_text(f"rc={rc}\n\n{out}", encoding="utf-8")
        gone = held - _stored(dest)
        if label == "wrong":
            b.check("--follow and a wrong number: rc 2, nothing leaves", rc == 2 and not gone, f"rc={rc} {gone}")
    trash = {f.name for f in (dest / "_photo_backup" / "trash").rglob("*.NEF")}
    b.check("--follow and the number of files: the 7 of that shoot leave, and only they",
            rc == 0 and "Traceback" not in out and len(gone) == 7 and all(aso.name in n for n in gone),
            f"rc={rc} {sorted(gone)}")
    b.check("they are in the trash", trash >= {f"DSC_{n:04d}.NEF" for n in range(4, 11)}, f"{sorted(trash)}")

    away = other.rename(root / "old")
    for name, how in (("mirror", "--unattended"), ("manifest", "--yes")):
        new = year / f"260601_New {name}"
        photos(new, 3, 9000 if name == "mirror" else 9500)
        rc, out = run(f"gone-folder-{name}", [name, *base[1:], how])
        b.check(f"{name}, a listed folder that is gone: rc 1, it is named, its 4 copies stay, the new "
                "shoot of the other line is in the backup", rc == 1 and "LISTED FOLDER GONE" in out
                and contents(away) | contents(new) <= contents(dest),
                f"rc={rc}")
    after = _snapshot(year)
    b.check("the photos on the source are byte for byte the same",
            all(after.get(name) == seen for name, seen in before.items()))


# At the same time, for the conversions of this battery.
JXL_WORKERS = 4

# Runs the program in a console of its own (no window), sends Ctrl+C to that
# console once `count` files are in the backup, and says how it ended:
# {"rc", "after_s" (from Ctrl+C to the end), "consoles" (the conhost.exe its
# processes started: each would be a window), "running" (converters at work)}.
_CTRL_C = r"""
import ctypes, json, os, pathlib, signal, subprocess, sys, time
report, out, dest, count, hard = sys.argv[1:6]
command = sys.argv[6:]
ctypes.windll.kernel32.SetConsoleCtrlHandler(None, False)
signal.signal(signal.SIGINT, lambda *a: None)
def stored():
    return sum(1 for f in pathlib.Path(dest).rglob("*.jxl") if "_photo_backup" not in f.parts)
with open(out, "wb") as log:
    process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=log,
                               stderr=subprocess.STDOUT)
    while stored() < int(count) and process.poll() is None:
        time.sleep(0.05)
    listing = subprocess.run([os.path.join(os.environ["SystemRoot"], "System32",
        "WindowsPowerShell", "v1.0", "powershell.exe"), "-NoProfile", "-Command",
        "Get-CimInstance Win32_Process | % { '{0}|{1}|{2}' -f $_.ProcessId, $_.ParentProcessId, $_.Name }"],
        stdin=subprocess.DEVNULL, capture_output=True, text=True).stdout
    rows = [line.split("|") for line in listing.splitlines() if line.count("|") == 2]
    family, names, grew = {process.pid}, [], True
    while grew:
        grew = False
        for pid, parent, name in rows:
            if int(parent) in family and int(pid) not in family:
                family.add(int(pid)); names.append(name.lower()); grew = True
    ended_before = process.poll()
    pressed = time.time()
    if hard == "hard":
        process.kill()
    else:
        ctypes.windll.kernel32.GenerateConsoleCtrlEvent(0, 0)
    try:
        rc = process.wait(180)
    except subprocess.TimeoutExpired:
        process.kill(); rc = "did not stop"
json.dump({"rc": rc, "after_s": round(time.time() - pressed, 1), "ended_before": ended_before,
           "consoles": names.count("conhost.exe"), "running": len(names)},
          open(report, "w"))
"""


class _Jxl:
    """TIFF and JPEG kept as JXL: the sections that need jxl-photo."""

    def __init__(self, b, run, work, env, exe, package):
        self.b, self.run, self.work, self.env, self.exe = b, run, work, env, exe
        self.package = package                      # as given: a plain path
        self.folder = work / "jxl-photo 伊豆沼 [j] & co"
        shutil.copytree(package, self.folder)
        _mark_downloaded(self.folder)
        self.jxlphoto = self.folder / "jxl-photo.exe"
        self.magick_exe = package / "tools" / "imagemagick" / "magick.exe"
        self.py = None                              # (jxl_photo.py, its environment)

    def magick(self, *args):
        r = subprocess.run([str(self.magick_exe), *map(str, args)], stdin=subprocess.DEVNULL,
                           capture_output=True,
                           env={**os.environ, "MAGICK_HOME": str(self.magick_exe.parent)})
        if r.returncode != 0:
            raise RuntimeError(r.stderr.decode("utf-8", "replace")[:500])
        return r.stdout

    def pixels(self, tiff):
        # Read from a plain path: ImageMagick takes [ ] and % in a name as its own.
        plain = self.work / "_pixels.tif"
        shutil.copyfile(tiff, plain)
        try:
            return (self.magick("identify", "-format", "%w %h %z", f"{plain}[0]"),
                    hashlib.sha256(self.magick(f"{plain}[0]", "-depth", "16", "rgba:-")).hexdigest())
        finally:
            plain.unlink()

    def session(self, root, fixtures=None):
        """JPEG and TIFF with an export each: 8-bit and 16-bit TIFF (no camera
        profile: lossless both), Japanese and Portuguese names, brackets, %."""
        s = root / "2026" / "260101_São Luís [JXL]" / "伊豆沼 100% & co"
        made = self.work / "_made"
        made.mkdir(exist_ok=True)
        self.magick("-size", "1200x800", "plasma:red-blue", "-quality", "92", made / "a.jpg")
        for depth in (8, 16):
            self.magick("-size", "900x600", "plasma:green-orange", "-depth", depth,
                        "-compress", "none", made / f"t{depth}.tif")
        files = {"DSC_0001.jpg": made / "a.jpg", "DSC_0002 [8].tif": made / "t8.tif",
                 "DSC_0003 編集.TIF": made / "t16.tif"}
        if fixtures:
            jpegs = [f for f in sorted((fixtures / "JPEG_varied").iterdir())
                     if f.suffix.lower() in (".jpg", ".jpeg") and 10_000 < f.stat().st_size
                     and not f.name.startswith("not_a_jpeg")]
            tiffs = [f for f in sorted((fixtures / "TIFF_scans_varied").iterdir())
                     if f.suffix.lower() in (".tif", ".tiff") and f.stat().st_size < 60_000_000
                     and f.name.startswith(("rgb8_silverfast", "gray8", "rgb16_noicc"))]
            files.update({f.name: f for f in jpegs[:12] + tiffs[:4]})
        s.mkdir(parents=True)
        for name, source in files.items():
            shutil.copyfile(source, s / name)
            export = s / "_EXPORT" / f"{Path(name).stem}_v1.jpg"
            export.parent.mkdir(exist_ok=True)
            data = (made / "a.jpg").read_bytes()
            text = name.encode("utf-8")
            export.write_bytes(data[:2] + b"\xff\xfe" + (len(text) + 2).to_bytes(2, "big") + text
                               + data[2:])
        return s

    def compare(self, root, restored, label):
        b, src = self.b, [f for f in root.rglob("*") if f.is_file()]
        jpegs = [f for f in src if f.suffix.lower() in (".jpg", ".jpeg")]
        tiffs = [f for f in src if f.suffix.lower() in (".tif", ".tiff")]
        def back(f):
            return restored / f.relative_to(root)
        bad = [f.name for f in jpegs
               if not back(f).is_file() or back(f).read_bytes() != f.read_bytes()]
        b.check(f"{label}: {len(jpegs)} JPEG come back byte for byte", not bad, ", ".join(bad))
        bad = [f.name for f in tiffs
               if not back(f).is_file() or self.pixels(back(f)) != self.pixels(f)]
        b.check(f"{label}: {len(tiffs)} TIFF come back pixel for pixel", not bad, ", ".join(bad))

    def round_trip(self, fixtures):
        b, run, work = self.b, self.run, self.work
        b.section("TIFF and JPEG kept as JXL (jxl-photo.exe in a hostile folder; no Python, djxl or "
                  "ExifTool on PATH)")
        for tool in ("djxl", "cjxl", "exiftool"):
            if shutil.which(tool, path=self.env["PATH"]):
                b.check(f"no {tool} on the PATH the program gets", False)
        root = work / "J"
        session = self.session(root, fixtures)
        before = _snapshot(root)
        dest = work / "JH バックアップ [x] 5%"
        dest.mkdir()
        common = ["backup", "--source", root / "2026", "--base", root, "--dest", dest,
                  "--tiff", "jxl", "--jpeg", "jxl", "--jxlphoto", self.jxlphoto]
        total = len(before)
        rc, out = run("jxl-dry-run", [*common, "--dry-run"])
        b.check("--dry-run: rc 0, nothing written", rc == 0 and not any(dest.iterdir()), f"rc={rc}")
        rc, out = run("jxl-backup", [*common, "--yes"])
        kept = _stored(dest)
        n_tiff = sum(1 for f in before if f.lower().endswith((".tif", ".tiff")))
        b.check(f"backup: rc 0, every one of the {total} files is a JXL, in serve mode",
                rc == 0 and f"{total} converted ({n_tiff} TIFF" in out and "serve mode" in out
                and all(n.endswith(".jxl") for n in kept), f"rc={rc}")
        b.check("djxl was found in jxl-photo.exe's own folder", "djxl proves" in out)
        rc, out = run("jxl-again", [*common, "--yes"])
        b.check("re-run: rc 0, nothing converted again", rc == 0 and _stored(dest) == kept
                and " converted (" not in out, f"rc={rc}")
        rc, out = run("jxl-verify-full", [*common, "--verify", "full"])
        b.check("--verify full: rc 0", rc == 0, f"rc={rc}")
        tools = dest / "_photo_backup" / "tools"
        copy = [d for d in tools.iterdir() if d.name.startswith("jxl-photo")]
        b.check("jxl-photo.exe and photo-backup's scripts are kept in the backup",
                len(copy) == 1 and (copy[0] / "jxl-photo.exe").is_file()
                and any(tools.glob("photo-backup */mirror_backup.py")))

        out1 = work / "JR given"
        rc, out = run("jxl-restore", ["restore", "--backup", dest, "--to", out1, "--yes",
                                      "--jxlphoto", self.jxlphoto])
        b.check("restore with --jxlphoto: rc 0", rc == 0, f"rc={rc}")
        self.compare(root, out1, "restore with --jxlphoto")
        out2 = work / "JR kept [伊豆沼] 100%"
        kept_before = _snapshot(copy[0])
        rc, out = run("jxl-restore-kept", ["restore", "--backup", dest, "--to", out2, "--yes"])
        b.check("restore with the copy kept in the backup: rc 0, it says so",
                rc == 0 and "kept in the backup" in out, f"rc={rc}")
        self.compare(root, out2, "restore with the kept copy")
        b.check("the kept copy was not changed by running it", _snapshot(copy[0]) == kept_before)

        jdest = work / "JH3"
        run("jxl-jpeg-only", ["backup", "--source", root / "2026", "--base", root, "--dest", jdest,
                              "--jpeg", "jxl", "--jxlphoto", self.jxlphoto, "--yes"])
        out3 = work / "JR3"
        rc, out = run("jxl-jpeg-only-restore", ["restore", "--backup", jdest, "--to", out3, "--yes"])
        b.check("a backup of JPEG as JXL only, restored with the kept copy: rc 0", rc == 0, f"rc={rc}")
        self.compare(root, out3, "JPEG only")

        manifest = work / "jxl.csv"
        manifest.write_text(f"Folder,Mode,Originals,Mirror,Tiff,Jpeg\n{root / '2026'},2+,raw+jpeg,,"
                            f"jxl,jxl\n", encoding="utf-8")
        mdest = work / "JH4"
        rc, out = run("jxl-mirror", ["mirror", "--manifest", manifest, "--dest", mdest, "--yes",
                                     "--jxlphoto", self.jxlphoto])
        got = _stored(mdest)
        b.check("mirror with Tiff=jxl, Jpeg=jxl: rc 0, every file is a JXL",
                rc == 0 and got and all(n.endswith(".jxl") for n in got), f"rc={rc} {len(got)}")
        # The way most people set it: once, in the menu; a preset then uses it.
        pdest, config = work / "JH5", work / "config.json"
        config.write_text(json.dumps({"presets": {"JXL": {
            "kind": "mirror", "manifest": str(manifest), "dest": str(pdest),
            "captureone": False}}}), encoding="utf-8")
        plain = str(self.package / "jxl-photo.exe")
        rc, out = _talk(self.exe, [], self.env, work, [
            ("[0] Exit", "4"), ("Set where jxl-photo is", "y"), ("type - for none", plain),
            ("Set where the conversions run", "n"), ("Turn the conversion", "n")])
        (work / "_exe_logs" / "menu-settings.log").write_text(out, encoding="utf-8")
        b.check("menu [4] Settings: the path of jxl-photo.exe is accepted and remembered",
                "Not saved" not in out and "Traceback" not in out
                and json.loads(config.read_text(encoding="utf-8")).get("jxlphoto") == plain)
        rc, out = run("jxl-menu-preset", ["--run-preset", "JXL"])
        got = _stored(pdest)
        b.check("a preset then keeps TIFF and JPEG as JXL: rc 0",
                rc == 0 and got and all(n.endswith(".jxl") for n in got), f"rc={rc} {len(got)}")
        b.check("the photos are byte for byte the same", _snapshot(root) == before)
        self.root, self.total = root, total
        self.single_calls("jxl-photo.exe", self.jxlphoto, {})

    def single_calls(self, name, jxlphoto, extra_env):
        """One jxl-photo per file (JXLPHOTO_SERVE = False) and each JPEG made
        again by jxl-photo, not by djxl (DJXL = "none")."""
        b, tag = self.b, "exe" if name.endswith(".exe") else "py"
        sb = self.exe.parent / "scripts" / "selective_backup.py"
        text = sb.read_text(encoding="utf-8")
        edited = re.sub(r'^DJXL = ""', 'DJXL = "none"',
                        re.sub(r"^JXLPHOTO_SERVE = True", "JXLPHOTO_SERVE = False", text,
                               flags=re.M), flags=re.M)
        sb.write_text(edited, encoding="utf-8")
        try:
            dest, restored = self.work / f"SH {tag}", self.work / f"SR {tag}"
            rc, out = self.run(f"single-{tag}-backup", [
                "backup", "--source", self.root / "2026", "--base", self.root, "--dest", dest,
                "--tiff", "jxl", "--jpeg", "jxl", "--jxlphoto", jxlphoto, "--yes"],
                extra_env=extra_env)
            b.check(f"one {name} per file, no serve mode: rc 0, {self.total} converted",
                    rc == 0 and f"{self.total} converted" in out and "serve mode" not in out
                    and "djxl proves" not in out, f"rc={rc}")
            rc, out = self.run(f"single-{tag}-restore", ["restore", "--backup", dest, "--to",
                                                         restored, "--yes"], extra_env=extra_env)
            b.check(f"one kept {name} per file: restore, rc 0", rc == 0, f"rc={rc}")
            self.compare(self.root, restored, f"one {name} per file")
        finally:
            sb.write_text(text, encoding="utf-8")

    def with_python(self, scripts):
        b, run, work = self.b, self.run, self.work
        b.section("jxl_photo.py, with the Python of this computer")
        folder = work / "jxl py [伊豆沼]"
        shutil.copytree(scripts, folder, ignore=shutil.ignore_patterns(".git", "tests", "docs",
                                                                       "tools", "__pycache__"))
        script = folder / "jxl_photo.py"
        # A jxl_photo.py finds its tools on PATH, as with the Python version.
        tools = [str(self.package / "tools" / name) for name in ("libjxl", "exiftool", "imagemagick")]
        path = os.pathsep.join([self.env["PATH"], *tools])
        chosen = {"PATH": path, "PHOTOBACKUP_PYTHON": sys.executable}
        on_path = {"PATH": os.pathsep.join([path, str(Path(sys.executable).parent)])}
        dest = work / "PH"
        common = ["backup", "--source", self.root / "2026", "--base", self.root, "--tiff", "jxl",
                  "--jpeg", "jxl", "--jxlphoto", script, "--yes", "--dest"]
        rc, out = run("py-backup", [*common, dest], extra_env=on_path)
        b.check(f"backup, python.exe on PATH: rc 0, {self.total} converted in serve mode",
                rc == 0 and f"{self.total} converted" in out and "serve mode" in out, f"rc={rc}")
        kept = dest / "_photo_backup" / "tools"
        b.check("jxl_photo.py is kept in the backup", any(kept.glob("jxl-photo */jxl_photo.py")))
        restored = work / "PR"
        rc, out = run("py-restore-kept", ["restore", "--backup", dest, "--to", restored, "--yes"],
                      extra_env=chosen)
        b.check("restore with the kept jxl_photo.py, PHOTOBACKUP_PYTHON: rc 0",
                rc == 0 and "kept in the backup" in out and "jxl_photo.py" in out, f"rc={rc}")
        self.compare(self.root, restored, "restore with the kept jxl_photo.py")
        b.check("no __pycache__ in the backup or beside the scripts",
                not list(dest.rglob("__pycache__")) and not list(folder.rglob("__pycache__")))
        self.single_calls("jxl_photo.py", script, chosen)
        # A file that cannot be converted: jxl-photo's own log of it is found by
        # the number of its process, so that process must be the direct child.
        bad = work / "B" / "2026" / "260303_Bad" / "_EXPORT" / "DSC_0009.jpg"
        bad.parent.mkdir(parents=True)
        good = (work / "_made" / "a.jpg").read_bytes()
        bad.write_bytes(good[:len(good) // 2])
        rc, out = run("py-bad-jpeg", ["backup", "--source", work / "B" / "2026", "--base", work / "B",
                                      "--dest", work / "BH", "--jpeg", "jxl", "--jxlphoto", script,
                                      "--yes"], extra_env=chosen)
        b.check("a cut JPEG: rc 1, copied as it is, jxl-photo's log of it is kept",
                rc == 1 and any(n.endswith("DSC_0009.jpg") for n in _stored(work / "BH"))
                and any((work / "Logs" / "jxl-photo").glob("*DSC_0009.jpg*.log")), f"rc={rc}")
        self.py = (script, chosen)
        none = {"PATH": path, "PHOTOBACKUP_PYTHON": str(work / "no python.exe")}
        dest2 = work / "PH2"
        rc, out = run("py-no-python", [*common, dest2], extra_env=none)
        b.check("no Python: the backup is refused (rc 2), the reason is said, nothing written",
                rc == 2 and "is not a Python" in out and not dest2.exists(), f"rc={rc}")
        rc, out = run("py-no-python-restore", ["restore", "--backup", dest, "--to", work / "PR2",
                                               "--yes"], extra_env=none)
        jpegs = [f for f in (work / "PR2").rglob("*") if f.suffix.lower() in (".jpg", ".jpeg")]
        b.check("no Python: the restore gives the JPEG back and says what the TIFF need",
                "is not a Python" in out and "NEEDS_JXLPHOTO" in out and jpegs, f"rc={rc}")
        rc, out = run("py-no-python-other", ["restore", "--backup", dest, "--to", work / "PR3",
                                             "--yes", "--jxlphoto", self.jxlphoto], extra_env=none)
        b.check("no Python, --jxlphoto jxl-photo.exe: the same backup is restored whole", rc == 0,
                f"rc={rc}")
        self.compare(self.root, work / "PR3", "a backup made with jxl_photo.py")

    def stop(self, tag, dest, args, count, hard=False, extra_env=None):
        """Start a backup, stop it once `count` files are in `dest`: the helper's report."""
        logs = self.work / "_exe_logs"
        report = logs / f"{tag}.json"
        subprocess.run([sys.executable, "-c", _CTRL_C, str(report), str(logs / f"{tag}.log"),
                        str(dest), str(count), "hard" if hard else "ctrl-c", str(self.exe),
                        *map(str, args)], env={**self.env, **(extra_env or {})}, cwd=str(self.work),
                       creationflags=subprocess.CREATE_NO_WINDOW, timeout=900, check=True)
        said = json.loads(report.read_text())
        print(f"   [{tag}] {said}", flush=True)
        return said, (logs / f"{tag}.log").read_text(encoding="utf-8", errors="replace")

    def stop_and_resume(self):
        b, run, work = self.b, self.run, self.work
        b.section("Ctrl+C, a hard stop and --resume")
        root = work / "R"
        export = root / "2026" / "260202_Longo" / "_EXPORT"
        export.mkdir(parents=True)
        big = work / "_made" / "big.jpg"
        self.magick("-size", "4500x3000", "plasma:red-blue", "-quality", "95", big)
        data, total = big.read_bytes(), 80
        for i in range(total):              # one picture, a comment of its own in each
            text = f"photo {i:04d}".encode()
            (export / f"DSC_{i:04d}.jpg").write_bytes(
                data[:2] + b"\xff\xfe" + (len(text) + 2).to_bytes(2, "big") + text + data[2:])
        cases = [("ctrl-c", False, self.jxlphoto, {}), ("hard-stop", True, self.jxlphoto, {})]
        if self.py:
            cases.append(("ctrl-c-py", False, *self.py))
        for tag, hard, jxlphoto, extra_env in cases:
            dest = work / f"RH {tag}"
            common = ["backup", "--source", root / "2026", "--base", root, "--dest", dest,
                      "--jpeg", "jxl", "--jxlphoto", jxlphoto, "--yes"]
            said, out = self.stop(tag, dest, common, 5, hard, extra_env)
            done = len(_stored(dest))
            b.check(f"{tag}: it was at work (converters running) and opened no console window",
                    said["ended_before"] is None and said["running"] > 1 and said["consoles"] == 0,
                    str(said))
            if hard:
                b.check(f"hard-stop: ended in the middle ({done} of {total} files)", 0 < done < total)
            else:
                b.check(f"{tag}: rc 130 in {said['after_s']} s, no traceback, in the middle ({done} "
                        f"of {total} files)", said["rc"] == 130 and said["after_s"] < 60
                        and "Traceback" not in out and 0 < done < total, str(said))
            left = _left_behind(work)
            b.check(f"{tag}: no process left behind", not left, "; ".join(left)[:300])
            rc, out = run(f"{tag}-resume", [*common, "--resume"], extra_env=extra_env)
            b.check(f"{tag}: --resume, rc 0, all {total} files are in the backup, the ones done were "
                    "not made again", rc == 0 and len(_stored(dest)) == total
                    and f"{total} converted" not in out, f"rc={rc} {len(_stored(dest))}")
            rc, out = run(f"{tag}-verify", [*common[:-1], "--verify", "full"],
                          extra_env=extra_env)
            b.check(f"{tag}: --verify full after it, rc 0", rc == 0, f"rc={rc}")
            restored = work / f"RR {tag}"
            rc, out = run(f"{tag}-restore", ["restore", "--backup", dest, "--to", restored, "--yes"],
                          extra_env=extra_env)
            b.check(f"{tag}: restore, rc 0, every JPEG byte for byte", rc == 0 and all(
                (restored / f.relative_to(root)).read_bytes() == f.read_bytes()
                for f in export.iterdir()), f"rc={rc}")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--app", help="the unzipped package (default: newest in dist/)")
    p.add_argument("--work", help="scratch folder (default: in %%TEMP%%)")
    p.add_argument("--real", help="a real photo folder: dry-run only")
    p.add_argument("--jxlphoto", help="the unzipped jxl-photo-exe package")
    p.add_argument("--jxlphoto-py", help="a folder with jxl_photo.py")
    p.add_argument("--fixtures", help="real photos: JPEG_varied\\ and TIFF_scans_varied\\")
    p.add_argument("--keep", action="store_true", help="keep the scratch folder")
    a = p.parse_args()

    if a.app:
        src_app = Path(a.app)
    else:
        found = sorted((d for d in (ROOT / "dist").glob("photo-backup-*-x64") if d.is_dir()),
                       key=lambda d: d.stat().st_mtime)
        if not found:
            sys.exit("no package in dist/: run build.py or pass --app")
        src_app = found[-1]
    work = Path(a.work) if a.work else Path(tempfile.mkdtemp(prefix="pb_exe_battery_"))
    if work.exists() and any(work.iterdir()):
        sys.exit(f"--work must be empty or new: {work}")
    work.mkdir(parents=True, exist_ok=True)
    work = work.resolve()       # no 8.3 names: the processes are looked up by this path
    b = Battery()
    started = time.time()

    app = work / HOSTILE
    shutil.copytree(src_app, app)
    marked = _mark_downloaded(app)
    exe = app / "photo-backup.exe"
    scripts = app / "scripts"
    version = re.search(r'^__version__ = "([^"]+)"',
                        (scripts / "photo_backup.py").read_text(encoding="utf-8"), re.M).group(1)
    env = _env(work)
    log_dir = work / "Logs"
    logs = work / "_exe_logs"
    logs.mkdir()

    def run(tag, args, stdin=subprocess.DEVNULL, cwd=None, extra_env=None, timeout=1800):
        t = time.time()
        r = subprocess.run([str(exe)] + [str(x) for x in args], cwd=str(cwd or work),
                           env=_env(work, extra_env) if extra_env else env,
                           stdin=stdin, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout)
        out = (r.stdout or "") + (r.stderr or "")
        (logs / f"{tag}.log").write_text(f"$ photo-backup.exe {' '.join(map(str, args))}\n"
                                         f"rc={r.returncode} ({time.time() - t:.1f}s)\n\n{out}",
                                         encoding="utf-8")
        print(f"   [{tag}] rc={r.returncode} {time.time() - t:.1f}s", flush=True)
        b.check(f"{tag}: no Python traceback", "Traceback" not in out,
                out[out.find("Traceback"):][:300] if "Traceback" in out else "")
        return r.returncode, out

    # ---- the program itself ----------------------------------------------------
    b.section(f"the program ({src_app.name}, {marked} files marked as downloaded)")
    b.check("no python.exe on the PATH the program gets",
            shutil.which("python", path=env["PATH"]) is None)
    rc, out = run("version", ["--version"])
    b.check(f"--version: photo_backup.py {version}", rc == 0 and version in out, out.strip())
    rc, out = run("help", ["--help"])
    b.check("--help: the menu's own help", rc == 0 and "--run-preset" in out, f"rc={rc}")
    for name, prog in (("backup", "selective_backup.py"), ("manifest", "manifest_backup.py"),
                       ("restore", "restore_backup.py"), ("captureone", "captureone_backup.py"),
                       ("mirror", "mirror_backup.py")):
        rc, out = run(f"{name}-version", [name, "--version"])
        b.check(f"{name} --version: {prog} {version}",
                rc == 0 and prog in out and version in out, out.strip())
    # Capture One's restore refuses to run inside a Windows package (a Store app):
    # the program must not be one. The one it is started from may be (a terminal
    # of the Store), so it is compared with this battery's own Python.
    probe = scripts / "_probe.py"
    ask = "import ctypes; n = ctypes.c_uint32(0); print('PACKAGE', " \
          "ctypes.windll.kernel32.GetCurrentPackageFullName(ctypes.byref(n), None))"
    probe.write_text(ask, encoding="utf-8")
    rc, out = run("package", [probe])
    probe.unlink()
    own = subprocess.run([sys.executable, "-c", ask], capture_output=True, text=True).stdout
    b.check("Capture One's restore: the program is not a Windows package",
            rc == 0 and out.strip() and out.strip() == own.strip(), f"{out.strip()} / {own.strip()}")
    source_zip = ROOT / "deps" / f"photo-backup-v{version}.zip"
    if source_zip.is_file():
        with zipfile.ZipFile(source_zip) as zf:
            top = zf.namelist()[0].split("/")[0]
            published = {f.name: zf.read(f"{top}/{f.name}") for f in scripts.iterdir()}
        b.check(f"the {len(published)} files of scripts\\ are those of the tag v{version}, byte for "
                "byte", all((scripts / n).read_bytes() == data for n, data in published.items()))
    else:
        b.skips.append(f"{source_zip.name} not in deps/: scripts\\ was not compared with the tag")
    rc, out = run("not-bundled", [str(work / "x.py")])
    b.check("a .py outside scripts\\ is refused", rc != 0 and "not one of the bundled" in out,
            f"rc={rc}")

    # ---- a backup round trip ---------------------------------------------------
    b.section("backup, re-run, verify, restore")
    g = work / "G"
    session = _tree(g)
    before = _snapshot(g)
    # A destination whose prefix pushes the longest path past 260 characters.
    dest = work / "H" / ("バックアップ [x] 5% " * 3).strip() / "PHOTO_BACKUP"
    dest.mkdir(parents=True)
    longest = max(len(str(dest)) + len(k) + 1 for k in before)
    common = ["--source", g / "2025", "--dest", dest, "--base", g]
    rc, out = run("backup-dry-run", ["backup", *common, "--dry-run"])
    m = re.search(r"copy \(new\)\s+(\d+)", out)
    planned = int(m.group(1)) if m else 0
    b.check("dry-run: rc 0, a NEW count", rc == 0 and planned > 0, f"rc={rc} planned={planned}")
    b.check("dry-run wrote nothing to the destination", not any(dest.iterdir()))
    rc, out = run("backup-copy", ["backup", *common, "--yes"])
    b.check(f"copy: rc 0, 'copied {planned} files'",
            rc == 0 and f"copied {planned} files" in out, f"rc={rc}")
    copied = [f for f in dest.rglob("*") if f.is_file() and "_photo_backup" not in f.parts]
    b.check(f"the copies are on the disk ({len(copied)} files)", len(copied) == planned,
            f"{len(copied)} != {planned}")
    b.check(f"a destination path past 260 characters was written (longest {longest})",
            longest > 260 and any(len(str(f)) > 260 for f in copied))
    b.check("the Capture One cache is left out, the .cos and NKSC_PARAM are in",
            not any("Cache" in f.parts for f in copied)
            and any(f.suffix == ".cos" for f in copied) and any(f.suffix == ".nksc" for f in copied))
    b.check("_OUTTAKES and the unselected DSC_9999.NEF are left out",
            not any("_OUTTAKES" in f.parts or f.name == "DSC_9999.NEF" for f in copied))
    same = all(f.read_bytes() == (g / f.relative_to(dest)).read_bytes() for f in copied)
    b.check("every copy has the bytes of its source", same)
    rc, out = run("backup-again", ["backup", *common, "--yes"])
    b.check(f"re-run: {planned} already the same, nothing copied",
            rc == 0 and re.search(rf"already the same\s+{planned}\b", out)
            and re.search(r"copy \(new\)\s+0\b", out), f"rc={rc}")
    rc, out = run("verify-full", ["backup", *common, "--verify", "full"])
    b.check(f"verify full: OK {planned}", rc == 0 and f"OK {planned}" in out, f"rc={rc}")
    restored = work / "restored [伊豆沼]"
    rc, out = run("restore", ["restore", "--backup", dest, "--to", restored, "--yes"])
    b.check(f"restore: RESTORED {planned}", rc == 0 and f"RESTORED {planned}" in out, f"rc={rc}")
    back = [f for f in restored.rglob("*") if f.is_file()]
    b.check("every restored file has the bytes of its source",
            len(back) == planned and all(f.read_bytes() == (g / f.relative_to(restored)).read_bytes()
                                         for f in back), f"{len(back)} files")

    # ---- photos that changed since their backup (v0.14.1) ------------------------
    b.section("changed photos")
    cg, cdest = work / "CHANGED", work / "H changed"
    shutil.copytree(g / "2025", cg / "2025")
    cdest.mkdir()
    changed = ["backup", "--source", cg / "2025", "--dest", cdest, "--base", cg]
    rc, _out = run("changed-first", [*changed, "--yes"])
    twice = [f for f in sorted(cdest.rglob("*.NEF")) if (cg / f.relative_to(cdest)).is_file()][:2]
    b.check("two RAWs to change are in the backup", rc == 0 and len(twice) == 2, f"rc={rc}")
    olds = {f: f.read_bytes() for f in twice}
    for f, new_date in zip(twice, (True, False)):
        src = cg / f.relative_to(cdest)
        when = src.stat()
        src.write_bytes(olds[f][:-1] + bytes([olds[f][-1] ^ 1]))
        moved = 3600 * 10 ** 9 if new_date else 1600          # as exiftool -P puts a date back
        os.utime(src, ns=(when.st_atime_ns, when.st_mtime_ns + moved))
    rc, out = run("changed-nobody", [*changed, "--yes"])           # as a scheduled task
    b.check("without an answer: rc 1, both left as they were",
            rc == 1 and all(f.read_bytes() == old for f, old in olds.items()), f"rc={rc}")
    rc, out = run("changed-yes", [*changed, "--changed", "replace", "--yes"])
    b.check("with a yes the photo with a new date is replaced",
            twice[0].read_bytes() == (cg / twice[0].relative_to(cdest)).read_bytes(), f"rc={rc}")
    kept = [f.read_bytes() for f in cdest.rglob("*.NEF") if "versions" in f.parts]
    b.check("its old copy is in versions", olds[twice[0]] in kept, f"{len(kept)} files")
    b.check("the edit that kept its date is named, or replaced on the yes",
            twice[1].read_bytes() == (cg / twice[1].relative_to(cdest)).read_bytes() or rc == 1, f"rc={rc}")

    # ---- a manifest --------------------------------------------------------------
    b.section("manifest")
    manifest = work / "manifest [m].csv"
    manifest.write_text("Folder,Mode,Originals\n"
                        f"{g / '2025'},2+,raw+jpeg\n", encoding="utf-8")
    mdest = work / "H2"
    rc, out = run("manifest-analyze", ["manifest", "--manifest", manifest, "--analyze"])
    b.check("--analyze: rc 0", rc == 0, f"rc={rc}")
    rc, out = run("manifest-copy", ["manifest", "--manifest", manifest, "--dest", mdest, "--yes"])
    b.check("copy: rc 0", rc == 0, f"rc={rc}")
    b.check("mode 2+: the folder without an export is copied whole, DSC_9999 too",
            any(f.name == "DSC_0100.NEF" for f in mdest.rglob("*"))
            and any(f.name == "DSC_9999.NEF" for f in mdest.rglob("*")))
    rc, out = run("manifest-verify", ["manifest", "--manifest", manifest, "--dest", mdest,
                                      "--verify", "quick"])
    b.check("--verify quick: rc 0", rc == 0, f"rc={rc}")

    # ---- Capture One's own files (fake folders) ------------------------------------
    b.section("Capture One's own files (fake Capture One folders in the scratch folder)")
    _write(work / "c1" / "local" / "CaptureOne" / "Styles50" / "My style.costyle", 2_000)
    _write(work / "c1" / "local" / "Capture_One" / "settings.xml", 1_000)
    (work / "c1" / "install").mkdir(parents=True)
    (work / "c1" / "color").mkdir(parents=True)
    cdest = work / "H3"
    rc, out = run("captureone-copy", ["captureone", "--dest", cdest, "--yes"])
    style = list((cdest / "_captureone").rglob("My style.costyle"))
    b.check("backup: rc 0, the style is in _captureone", rc == 0 and len(style) == 1, f"rc={rc}")
    b.check("RESTORE_CAPTUREONE.cmd is generated",
            (cdest / "_captureone" / "RESTORE_CAPTUREONE.cmd").is_file())
    rc, out = run("captureone-verify", ["captureone", "--verify", cdest])
    b.check("--verify: rc 0", rc == 0, f"rc={rc}")
    cout = work / "c1 restored"
    rc, out = run("captureone-restore", ["captureone", "--restore-from", cdest, "--to", cout,
                                         "--yes"])
    b.check("restore --to: rc 0, the style is back",
            rc == 0 and len(list(cout.rglob("My style.costyle"))) == 1, f"rc={rc}")

    # ---- the menu ----------------------------------------------------------------------
    b.section("the menu")
    rc, out = run("menu-closed-stdin", [])
    b.check("double-click with no input: the main menu, then 'No more input', rc 2",
            rc == 2 and "No more input" in out and "[7]" in out, f"rc={rc}")
    pdest = work / "H4"
    pdest.mkdir()
    (work / "config.json").write_text(json.dumps({"presets": {"NIGHTLY 伊豆沼": {
        "kind": "backup", "sources": [str(g / "2025")], "dest": str(pdest),
        "captureone": False}}}, ensure_ascii=False), encoding="utf-8")
    rc, out = run("menu-list-presets", ["--list-presets"])
    b.check("--list-presets names the preset", rc == 0 and "NIGHTLY 伊豆沼" in out, f"rc={rc}")
    # From another folder, as the Task Scheduler would start it.
    rc, out = run("menu-run-preset", ["--run-preset", "NIGHTLY 伊豆沼"], cwd=work / "H")
    b.check("--run-preset: rc 0, the backend ran as a child process (menu -> exe -> script)",
            rc == 0 and "copied" in out and any(pdest.rglob("*.NEF")), f"rc={rc}")

    # ---- the mirror ------------------------------------------------------------------------
    _mirror_section(b, run, work, env, exe)
    _shoots_section(b, run, work, env, exe)

    # ---- the settings at the top of the scripts are the ones that run -------------------
    b.section("an edited setting reaches every backend")
    sb = scripts / "selective_backup.py"
    text = sb.read_text(encoding="utf-8")
    m = re.search(r"^SPACE_MARGIN_GB = ([\d.]+)", text, re.M)
    b.check("SPACE_MARGIN_GB found in scripts\\selective_backup.py", m)
    if m:
        sb.write_text(text.replace(m.group(0), "SPACE_MARGIN_GB = 7.25", 1), encoding="utf-8")
        for name in ("backup", "manifest"):
            rc, out = run(f"edited-{name}-help", [name, "--help"])
            b.check(f"{name} --help shows the edited default 7.25", rc == 0 and "7.25" in out,
                    f"rc={rc}")
        sb.write_text(text, encoding="utf-8")

    # ---- TIFF and JPEG kept as JXL ----------------------------------------------------------
    if a.jxlphoto:
        # The converters at the same time: a choice of this battery, made as a
        # user would (the setting at the top of the script), put back at the end.
        text = sb.read_text(encoding="utf-8")
        few = re.sub(r"^JXL_TIFF_WORKERS = 0", "JXL_TIFF_WORKERS = 2",
                     re.sub(r"^JXL_WORKERS = 0", f"JXL_WORKERS = {JXL_WORKERS}", text, flags=re.M),
                     flags=re.M)
        sb.write_text(few, encoding="utf-8")
        jxl = _Jxl(b, run, work, env, exe, Path(a.jxlphoto))
        jxl.round_trip(Path(a.fixtures) if a.fixtures else None)
        if a.jxlphoto_py:
            jxl.with_python(Path(a.jxlphoto_py))
        else:
            b.skips.append("no --jxlphoto-py folder: jxl_photo.py through Python was not run")
        jxl.stop_and_resume()
        sb.write_text(text, encoding="utf-8")
    else:
        b.skips.append("no --jxlphoto folder: TIFF and JPEG kept as JXL, Ctrl+C and --resume "
                       "were not run")

    # ---- a real folder, read only ---------------------------------------------------------
    if a.real:
        b.section("a real photo folder (dry-run only)")
        real = Path(a.real)
        real_before = _snapshot(real)
        rdest = work / "H5"
        rdest.mkdir()
        rc, out = run("real-dry-run", ["backup", "--source", real, "--dest", rdest, "--dry-run"])
        m = re.search(r"copy \(new\)\s+(\d+)", out)
        b.check(f"dry-run: rc 0, NEW {m.group(1) if m else '?'} files",
                rc == 0 and m and int(m.group(1)) > 0, f"rc={rc}")
        b.check("nothing written to the destination", not any(rdest.iterdir()))
        b.check("the real folder is byte for byte the same", _snapshot(real) == real_before)
    else:
        b.skips.append("no --real folder: the real-photo dry-run was not run")

    # ---- what the program left -------------------------------------------------------------
    b.section("what the program left")
    b.check("the synthetic source tree is byte for byte the same", _snapshot(g) == before)
    b.check(f"the logs are in PHOTOBACKUP_LOG_DIR ({len(list(log_dir.glob('*')))} files)",
            log_dir.is_dir() and any(log_dir.glob("*.log")))
    b.check("nothing written into the program folder",
            not (scripts / "Logs").exists() and not (app / "Logs").exists()
            and not list(app.rglob("__pycache__")))
    left = _left_behind(work)
    b.check("no process left behind", not left, "; ".join(left)[:300])

    # ---- report ------------------------------------------------------------------------------
    passed = sum(1 for r in b.results if r[2])
    total = len(b.results)
    stamp = datetime.now().strftime("%y%m%d")
    report = ROOT / "AI_tools" / f"{stamp}_exe_battery_report.md"
    report.parent.mkdir(exist_ok=True)
    lines = [f"# photo-backup.exe battery — {datetime.now():%Y-%m-%d %H:%M}", "",
             f"Package: `{src_app}`  ", f"photo-backup {version}; ran from `{app}` "
             f"({marked} files marked as downloaded), no Python on PATH.  ",
             f"Result: **{passed} of {total} checks passed** in {time.time() - started:.0f} s.", ""]
    section = None
    for sec, label, ok, detail in b.results:
        if sec != section:
            lines += ["", f"## {sec}", ""]
            section = sec
        lines.append(f"- {'PASS' if ok else '**FAIL**'} {label}" + (f" — {detail}" if detail and not ok else ""))
    if b.skips:
        lines += ["", "## Not run", ""] + [f"- {s}" for s in b.skips]
    report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\n{passed} of {total} checks passed. Report: {report}")
    if a.keep:
        print(f"kept: {work}")
    else:
        shutil.rmtree(work, onexc=lambda f, q, e: (os.chmod(q, 0o777), f(q)))
    sys.exit(0 if passed == total else 1)


if __name__ == "__main__":
    main()
