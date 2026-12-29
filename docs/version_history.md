# Version history

A package version names the photo-backup release it carries: `v0.12.0-exe1`
is the first package of photo-backup v0.12.0. What changed in photo-backup
itself is in [its version history](https://github.com/rsilvabr/photo-backup/blob/main/docs/version_history.md).

| Version | Date | photo-backup | Highlights |
|---------|------|--------------|------------|
| **[v0.14.3-exe1](#v0143-exe1)** | 2026-12-29 | v0.14.3 | The mirror takes a copy out only with a proof that its photo is gone |
| [v0.14.2-exe1](#v0142-exe1) | 2026-12-28 | v0.14.2 | A shoot that is exported from or renamed keeps its copies in the mirror |
| [v0.14.1-exe1](#v0141-exe1) | 2026-12-23 | v0.14.1 | Changed photos are asked about, edits that keep the date are seen |
| [v0.14.0-exe1](#v0140-exe1) | 2026-12-22 | v0.14.0 | The mirror, TIFF and JPEG kept as JXL through jxl-photo, `--resume` |
| [v0.13.2-exe1](#v0132-exe1) | 2026-11-12 | v0.13.2 | photo-backup v0.13.2 |
| [v0.13.1-exe1](#v0131-exe1) | 2026-11-11 | v0.13.1 | photo-backup v0.13.1 |
| [v0.13.0-exe1](#v0130-exe1) | 2026-11-11 | v0.13.0 | photo-backup v0.13.0 |
| [v0.12.1-exe1](#v0121-exe1) | 2026-11-11 | v0.12.1 | photo-backup v0.12.1 |
| [v0.12.0-exe1](#v0120-exe1) | 2026-11-10 | v0.12.0 | First package |

---

## v0.14.3-exe1

*2026-12-29*

- Packages photo-backup
  [v0.14.3](https://github.com/rsilvabr/photo-backup/releases/tag/v0.14.3): the
  mirror takes a copy out only when it is proven that its photo is gone, so a shoot
  whose dates were changed and that was then renamed or moved keeps its copies.
- The program itself is as in v0.14.2-exe1. The battery also changes the dates of a
  shoot, renames it, and deletes one of its photos; it runs with jxl-photo-exe
  v2.31.3-exe1.

## v0.14.2-exe1

*2026-12-28*

- Packages photo-backup
  [v0.14.2](https://github.com/rsilvabr/photo-backup/releases/tag/v0.14.2): in a
  mirror, a shoot that is exported from or renamed and photos with new numbers keep
  their copies, `--follow` lets those of a shoot go, a manifest folder that is gone
  no longer stops the run, and what stays out of the backup is named.
- The program itself is as in v0.14.1-exe1. The battery also exports from, renames
  and numbers anew shoots of a mirror, lets one go with `--follow`, and takes a
  listed folder away.

## v0.14.1-exe1

*2026-12-23*

- Packages photo-backup
  [v0.14.1](https://github.com/rsilvabr/photo-backup/releases/tag/v0.14.1): a photo
  that changed since its backup is asked about, an edit that keeps size and date is
  seen on NTFS disks, a damaged copy is made again, and a library on another drive
  letter is verified there.
- The program itself is as in v0.14.0-exe1. The battery also changes a photo after
  its backup, with a new date and without one.

## v0.14.0-exe1

*2026-12-22*

- Packages photo-backup
  [v0.14.0](https://github.com/rsilvabr/photo-backup/releases/tag/v0.14.0)
  (a mirror that follows a manifest, with a 30-day trash; TIFF and JPEG kept as
  JPEG XL in the backup and given back under their own names; `--resume` after a
  stop).
- `mirror_backup.py` is in the package: `photo-backup.exe mirror ...`, and
  `[8] Mirror` in the menu.
- **jxl-photo, for TIFF and JPEG kept as JXL**, is not in the package: point
  `[4] Settings` at the `jxl-photo.exe` of
  [jxl-photo-exe](https://github.com/rsilvabr/jxl-photo-exe/releases)
  v2.31.2-exe1 or newer. No Python is needed, and its own djxl is used when
  `PATH` has none.
- A `jxl_photo.py` works too, with a Python installed on the computer: the
  program finds it (`PHOTOBACKUP_PYTHON` names one), or says what is missing.
  The same for the copy of jxl-photo a backup keeps.
  [How](how_it_works.md#starting-jxl-photo)
- The battery also covers the mirror, the JXL round trips, Ctrl+C, a hard stop
  and `--resume`; GitHub Actions runs it with the published jxl-photo-exe.

## v0.13.2-exe1

*2026-11-12*

- Packages photo-backup
  [v0.13.2](https://github.com/rsilvabr/photo-backup/releases/tag/v0.13.2)
  (fixes from a third bug sweep: a junction or a `subst` letter can no longer
  lead a backup into a source or a restore into the backup, `--revert-last`
  trusts only Capture One's places, nothing in the versions or orphans folder
  is replaced, a quicker `--verify quick`). The launcher and the build are
  unchanged.

## v0.13.1-exe1

*2026-11-11*

- Packages photo-backup
  [v0.13.1](https://github.com/rsilvabr/photo-backup/releases/tag/v0.13.1)
  (fixes and speed from a second bug sweep: a `--verify full` that survives
  unreadable files and Ctrl+C and reads both disks at once, small files copied
  and verified faster, a damaged catalog and odd file dates handled, shorter
  CSVs). The launcher and the build are unchanged.

## v0.13.0-exe1

*2026-11-11*

- Packages photo-backup
  [v0.13.0](https://github.com/rsilvabr/photo-backup/releases/tag/v0.13.0)
  (a session leaves out only the subfolders its mode names: the modes table
  has a new column, `LeaveOut`, and any other subfolder of a session is judged
  alone, so a `+` mode copies it). The launcher and the build are unchanged.

## v0.12.1-exe1

*2026-11-11*

- Packages photo-backup
  [v0.12.1](https://github.com/rsilvabr/photo-backup/releases/tag/v0.12.1)
  (a bug sweep: every file under a source is in the plan or counted, a bigger
  mode never copies less, a source that cannot be read is not a source that is
  gone, a destination that stops taking writes stops the backup). The launcher
  and the build are unchanged.

## v0.12.0-exe1

*2026-11-10*

- First package: photo-backup
  [v0.12.0](https://github.com/rsilvabr/photo-backup/releases/tag/v0.12.0)
  as `photo-backup.exe`, built by GitHub Actions with a build attestation.
- `photo-backup.exe` opens the menu; `--run-preset` / `--list-presets` work
  as in the Python version, and `backup`, `manifest`, `restore` and
  `captureone` run one script directly.
- The logs go to `%LOCALAPPDATA%\photo-backup\Logs`.
