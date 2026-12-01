#!/usr/bin/env python3
"""ISO/IMG to MKV: mounts DVD images (.iso/.img), makes MKV files with MakeMKV and deletes the image afterwards.

Made by Wrasko Games - Discord: https://discord.gg/nkxkg4PWa
Released under the MIT License (see LICENSE).

Usage:
  python iso_to_mkv.py                   goes through the folders in config.toml
  python iso_to_mkv.py "D:\\Folder"       goes through a specific folder (drag-and-drop onto the .bat works too)
  python iso_to_mkv.py --test ...        shows what would happen, without making MKV files or deleting anything
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import time
import tomllib
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONFIG_FILE = HERE / "config.toml"
LOG_FILE = HERE / "log.txt"
TMP_PREFIX = ".iso2mkv_tmp_"

DEFAULT_CONFIG = {
    "roots": [],
    "makemkvcon": "",
    "file_types": [".iso", ".img"],
    "min_length_minutes": 10,
    "series_if_longest_under_minutes": 45,
    "series_words": [r"\bS\d{1,2}", r"Season", r"Sesong", r"\bVol(ume|ym)?\b", r"\bEpisode"],
    "delete_original": True,
    "exclude_dirs": ["#recycle", "#snapshot", "@eaDir", "@Recycle", "@Recently-Snapshot",
                     "$RECYCLE.BIN", "System Volume Information"],
}

# Folder names that say nothing about the movie title; the parent folder is used instead.
GENERIC_DIR = re.compile(r"^(disc|disk|dvd|cd|side)[ ._-]?\w{0,2}$|^video_ts$", re.I)
YEAR = re.compile(r"^(19[2-9]\d|20[0-4]\d)$")


# ---------------------------------------------------------------- logging
def log(msg=""):
    print(msg, flush=True)
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write((f"{datetime.now():%Y-%m-%d %H:%M:%S}  {msg}" if msg else "") + "\n")
    except OSError:
        pass


def size_txt(n):
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{n} B"
        n /= 1024


def dur_txt(sec):
    return f"{sec // 3600}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


# ---------------------------------------------------------------- config
def load_config():
    cfg = dict(DEFAULT_CONFIG)
    if CONFIG_FILE.exists():
        try:
            with open(CONFIG_FILE, "rb") as f:
                cfg.update(tomllib.load(f))
        except tomllib.TOMLDecodeError as e:
            log(f"Error in config.toml: {e}")
            log("Write paths in single quotes, for example: roots = ['\\\\NAS\\Media\\Movies']")
            sys.exit(1)
    cfg["file_types"] = [x.lower() for x in cfg["file_types"]]
    return cfg


def find_makemkv(cfg):
    for c in [cfg.get("makemkvcon") or "",
              r"C:\Program Files (x86)\MakeMKV\makemkvcon64.exe",
              r"C:\Program Files\MakeMKV\makemkvcon64.exe",
              shutil.which("makemkvcon64") or "", shutil.which("makemkvcon") or ""]:
        if c and Path(c).is_file():
            return c
    return None


# ---------------------------------------------------------------- names
def clean(name):
    return re.sub(r"\s+", " ", name.replace(".", " ").replace("_", " ")).strip()


def name_folder(image):
    folder = image.parent
    while GENERIC_DIR.match(folder.name) and folder.parent != folder:
        folder = folder.parent
    return folder.name


def movie_name(image):
    """'Some.Movie.Title.2010.PAL.DVDR-GRP' -> 'Some Movie Title (2010)'. Without a year: the folder name."""
    folder = name_folder(image)
    for source in (folder, image.stem):
        tokens = re.split(r"[ ._\[\]()]+", source)
        for i in range(len(tokens) - 1, 0, -1):
            if YEAR.match(tokens[i]):
                return f"{clean(' '.join(tokens[:i]))} ({tokens[i]})"
    return folder


def safe_filename(name):
    return re.sub(r'[<>:"/\\|?*]', "", name).strip(" .")


def is_series_name(image, cfg):
    text = f"{image.parent.parent.name} {image.parent.name} {image.stem}"
    text = text.replace(".", " ").replace("_", " ")
    return any(re.search(p, text, re.I) for p in cfg["series_words"])


# ---------------------------------------------------------------- mounting (Windows)
def ps_quote(s):
    return "'" + str(s).replace("'", "''") + "'"


def powershell(script, timeout=120):
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                       capture_output=True, text=True, timeout=timeout)
    return r.returncode, r.stdout.strip(), r.stderr.strip()


def mount_image(image):
    p = ps_quote(image)
    script = f"""
$ErrorActionPreference = 'Stop'
$img = Get-DiskImage -ImagePath {p} -StorageType ISO -ErrorAction SilentlyContinue
if (-not $img -or -not $img.Attached) {{ $img = Mount-DiskImage -ImagePath {p} -StorageType ISO -PassThru }}
for ($i = 0; $i -lt 20; $i++) {{
  $l = ($img | Get-Volume -ErrorAction SilentlyContinue).DriveLetter
  if ($l) {{ Write-Output $l; break }}
  Start-Sleep -Milliseconds 500
}}
"""
    code, out, err = powershell(script)
    letter = out.strip()[-1:] if out.strip() else ""
    if code != 0 or not letter.isalpha():
        return None, (err.splitlines()[-1] if err else "got no drive letter")
    return letter.upper(), None


def unmount_image(image):
    powershell(f"Dismount-DiskImage -ImagePath {ps_quote(image)} -StorageType ISO | Out-Null")


def find_video_source(letter):
    root = Path(f"{letter}:\\")
    for sub in ("VIDEO_TS", "video_ts"):
        if (root / sub).is_dir():
            return f"file:{root / sub}"
    if (root / "BDMV").is_dir():
        return f"file:{root}"
    return None


# ---------------------------------------------------------------- MakeMKV
TINFO = re.compile(r'^TINFO:(\d+),(\d+),\d+,"(.*)"$')
MSG = re.compile(r'^MSG:\d+,\d+,\d+,"(.*?)"')


def parse_duration(s):
    parts = [int(x) for x in s.split(":") if x.isdigit()]
    sec = 0
    for p in parts:
        sec = sec * 60 + p
    return sec


def makemkv_info(makemkv, source, min_sec):
    r = subprocess.run([makemkv, "-r", f"--minlength={min_sec}", "info", source],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900)
    titles = {}
    msgs = []
    for line in r.stdout.splitlines():
        m = TINFO.match(line)
        if m:
            tid, attr, val = int(m[1]), int(m[2]), m[3]
            if attr == 9:   # duration
                titles[tid] = parse_duration(val)
            continue
        m = MSG.match(line)
        if m:
            msgs.append(m[1])
    return titles, msgs


def makemkv_rip(makemkv, source, tid, outdir, min_sec):
    cmd = [makemkv, "-r", "--progress=-same", f"--minlength={min_sec}", "mkv", source, str(tid), str(outdir)]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, encoding="utf-8", errors="replace")
    msgs, last = [], -1
    for line in proc.stdout:
        line = line.strip()
        if line.startswith("PRGV:"):
            try:
                cur, tot, mx = (int(x) for x in line[5:].split(","))
                pct = int(tot * 100 / mx) if mx else 0
                if pct != last:
                    print(f"\r    {pct} %", end="", flush=True)
                    last = pct
            except ValueError:
                pass
            continue
        m = MSG.match(line)
        if m:
            msgs.append(m[1])
    proc.wait()
    print("\r" + " " * 20 + "\r", end="", flush=True)
    return proc.returncode, msgs


# ---------------------------------------------------------------- one image
def handle_image(image, cfg, makemkv, test):
    min_sec = int(cfg["min_length_minutes"] * 60)
    size = image.stat().st_size
    log(f"[IMAGE] {image}  ({size_txt(size)})")

    letter, err = mount_image(image)
    if not letter:
        log(f"  ERROR: could not mount ({err})")
        return "fail"
    try:
        source = find_video_source(letter)
        if not source:
            log("  Skipped: not a video DVD (no VIDEO_TS or BDMV found)")
            return "skip"

        titles, msgs = makemkv_info(makemkv, source, min_sec)
        if not titles:
            log("  ERROR: MakeMKV found no titles longer than "
                f"{cfg['min_length_minutes']} min" + (f" ({msgs[-1]})" if msgs else ""))
            return "fail"

        longest = max(titles, key=titles.get)
        series = is_series_name(image, cfg) or titles[longest] < cfg["series_if_longest_under_minutes"] * 60
        folder = image.parent

        if series:
            wanted = sorted(titles)
            targets = {tid: folder / safe_filename(f"{image.stem} - {n:02d}.mkv")
                       for n, tid in enumerate(wanted, 1)}
            log(f"  Series: {len(wanted)} titles ("
                + ", ".join(dur_txt(titles[t]) for t in wanted) + ")")
        else:
            wanted = [longest]
            targets = {longest: folder / safe_filename(f"{movie_name(image)}.mkv")}
            log(f"  Movie: longest title {dur_txt(titles[longest])} of {len(titles)}")

        existing = [t for t in targets.values() if t.exists()]
        if existing:
            log(f"  Skipped: {existing[0].name} already exists")
            return "skip"

        free = shutil.disk_usage(folder).free
        if free < size * 1.05:
            log(f"  Skipped: not enough space ({size_txt(free)} free, needs about {size_txt(size)})")
            return "skip"

        if test:
            for t in targets.values():
                log(f"    -> {t.name}")
            log("  Would be made" + (", and the image deleted" if cfg["delete_original"] else ""))
            return "ok"

        tmp = folder / f"{TMP_PREFIX}{image.stem}"
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir()
        (tmp / ".plexignore").write_text("*\n", encoding="utf-8")
        try:
            done = {}
            for tid in wanted:
                before = {p.name for p in tmp.glob("*.mkv")}
                log(f"  Making {targets[tid].name}")
                code, rmsgs = makemkv_rip(makemkv, source, tid, tmp, min_sec)
                new = [p for p in tmp.glob("*.mkv") if p.name not in before]
                if code != 0 or len(new) != 1 or new[0].stat().st_size == 0:
                    log(f"  ERROR: MakeMKV failed on title {tid}" + (f" ({rmsgs[-1]})" if rmsgs else ""))
                    return "fail"
                done[tid] = new[0]
            for tid, f in done.items():
                shutil.move(str(f), str(targets[tid]))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

        log(f"  OK: {len(done)} file(s) made")
    finally:
        unmount_image(image)

    if cfg["delete_original"]:
        try:
            image.unlink()
            log(f"  {image.name} deleted")
        except OSError as e:
            log(f"  Could not delete {image.name}: {e}")
    return "ok"


# ---------------------------------------------------------------- main
def find_images(root, cfg):
    exclude = {d.lower() for d in cfg["exclude_dirs"]}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d.lower() not in exclude and not d.startswith(TMP_PREFIX))
        for f in sorted(filenames):
            if Path(f).suffix.lower() in cfg["file_types"]:
                yield Path(dirpath) / f


def main():
    ap = argparse.ArgumentParser(description="Make MKV files from DVD images with MakeMKV")
    ap.add_argument("folders", nargs="*", help="Folders to go through (otherwise roots in config.toml is used)")
    ap.add_argument("--test", action="store_true", help="Show what would happen, without making or deleting anything")
    args = ap.parse_args()

    cfg = load_config()
    roots = args.folders or cfg["roots"]
    if not roots:
        log("No folders given. Add them to roots in config.toml, or drag a folder onto start.bat.")
        return 1
    makemkv = find_makemkv(cfg)
    if not makemkv:
        log("MakeMKV not found. Install it, or put the path to makemkvcon64.exe in config.toml.")
        return 1

    count = {"ok": 0, "fail": 0, "skip": 0}
    started = time.time()
    log("")
    log(f"=== ISO/IMG to MKV {'(test, nothing is made or deleted) ' if args.test else ''}started ===")
    for root in roots:
        if not Path(root).is_dir():
            log(f"Folder not found: {root}")
            continue
        log(f"Scanning {root}")
        for image in find_images(root, cfg):
            try:
                count[handle_image(image, cfg, makemkv, args.test)] += 1
            except Exception as e:   # one error should not stop the rest
                log(f"  ERROR: {type(e).__name__}: {e}")
                count["fail"] += 1

    mins = (time.time() - started) / 60
    log(f"=== Done in {mins:.1f} min: {count['ok']} {'would be made' if args.test else 'made'}, "
        f"{count['fail']} failed, {count['skip']} skipped ===")
    return 0 if count["fail"] == 0 else 2


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        log("Aborted.")
        sys.exit(130)
