# ISO/IMG to MKV

**Turns your DVD images (.iso / .img) into MKV files that Plex can play — automatically, folder by folder.**

Made by **Wrasko Games** · [Join the Wrasko Games Discord](https://discord.gg/nkxkg4PWa) for updates, feedback and bug reports.

---

Many DVD images won't open directly in MakeMKV. The usual workaround is to mount the image, open the `VIDEO_TS` folder and pick the right title by hand. This tool does exactly that for every image in a folder tree:

1. Mounts the image (like right-click → Mount in Windows).
2. Looks for `VIDEO_TS`. No `VIDEO_TS` means it's not a video DVD (e.g. a software disc), and it is skipped.
3. Asks MakeMKV which titles are longer than 10 minutes.
4. **Movie:** keeps only the longest title and names it `Movie Title (Year).mkv`, based on the folder name.
   If the folder name has no year, the folder name is used as it is.
   **Series:** keeps all titles and names them `<image name> - 01.mkv`, `- 02.mkv` and so on.
   A disc counts as a series if its name contains e.g. `S01`, `Season` or `Vol`, or if the longest title is under 45 minutes.
5. Makes the MKV files in a temporary folder (with a `.plexignore`, so Plex doesn't pick up half-finished files) and moves them into place when everything is done.
6. Unmounts the image and deletes it — but only if every title was made without errors.

MakeMKV copies the video and audio **bit for bit** — nothing is re-encoded, so the MKV has exactly the same quality as the DVD.

Images that are never deleted:
- images without `VIDEO_TS` (not a video DVD)
- images where MakeMKV fails
- images whose MKV file already exists

## Getting started

Windows only (it uses Windows' built-in image mounting).

1. Install Python 3.11 or newer (tick **Add to PATH**).
2. Install [MakeMKV](https://www.makemkv.com/). DVD support is free.
3. **Drag a folder onto `test.bat`.** Each image is mounted and read, and you see whether it's treated as a movie or a series and what the files will be called. Nothing is made or deleted.
4. If that looks right, **drag the same folder onto `start.bat`**.

You can also double-click `start.bat` to go through the folders listed under `roots` in `config.toml`.

From the command line:

```
python iso_to_mkv.py "D:\Movies"          make MKV files
python iso_to_mkv.py --test "D:\Movies"   show what would happen
```

Everything is also written to `log.txt`.

## Settings (`config.toml`)

All settings are explained in `config.toml` itself. In short:

| Key | Meaning |
|---|---|
| `roots` | Folders used when you double-click `start.bat` |
| `makemkvcon` | Path to `makemkvcon64.exe`. Empty = find it automatically |
| `file_types` | File types treated as DVD images (`.iso`, `.img`) |
| `min_length_minutes` | Titles shorter than this are skipped (menus, trailers) |
| `series_if_longest_under_minutes` | If the longest title is shorter than this, the disc is treated as a series |
| `series_words` | Words in the name that mark a series (regular expressions) |
| `delete_original` | `true` = delete the image after a successful conversion, `false` = keep it |
| `exclude_dirs` | Folder names that are skipped |

In TOML, paths in single quotes (`'D:\Movies'`) don't need doubled backslashes.

## Good to know

- **Series with a "play all" title:** many series DVDs have one long title that plays every episode in a row. It is kept as an extra, long file. Delete it if you don't want it.
- **DVD is low resolution.** A PAL DVD is 720×576. On a big modern TV it will look soft — that's the DVD, not the conversion.
- **Speed:** each image is read and written over the network if it lives on a NAS. Expect roughly 3–5 minutes per DVD.
- **Cloud backup:** if the same folders are backed up to the cloud, pause the backup while converting, so you don't upload both the images and the MKV files.

## Files

| File | Contents |
|---|---|
| `iso_to_mkv.py` | The program |
| `config.toml` | Settings, with comments |
| `start.bat` | Convert (double-click, or drag a folder onto it) |
| `test.bat` | Test run — nothing is made or deleted |

## Community

Questions, ideas or bugs? Come say hi on the **[Wrasko Games Discord](https://discord.gg/nkxkg4PWa)**.

## License

Released under the [MIT License](LICENSE). You are free to use, modify and share it — just keep the copyright notice.

© 2026 Wrasko Games
