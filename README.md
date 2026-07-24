# Android ROM Extraction and Decompilation

A two-stage pipeline for acquiring Android OEM system images and turning them into
decompilable DEX/smali output for static analysis.

**Stage 1 — Acquisition.** Either pull `/system` directly off a connected, non-rooted
device over ADB, or start from a vendor firmware archive (`.zip`, `.kdz`, `.rar`,
`payload.bin`, `UPDATE.APP`, `.pac`, sparse/`super.img`).

**Stage 2 — Decompilation.** Locate `framework/`, `app/`, `priv-app/` and `build.prop`,
de-optimize VDEX/ODEX back to DEX, disassemble to smali, reassemble to clean DEX, and
lay the results out in a per-vendor / per-version tree.

---

## Attribution

The decompilation half of this pipeline (`decompile_docker.py`,
`android{8,9,10}decompilation.py`) was written by **Zeinab El-Rewini** (University of
Waterloo, 2021). This repository adds:

- `android_file_extractor.py` — non-root, ADB-based acquisition path
- a mount-free `mount()` in `decompile_docker.py` so the decompiler can consume a
  plain directory tree instead of requiring a loop-mounted `system.img`
- `build.prop` synthesis that is compatible with the decompiler's last-wins parser

---

## Requirements

**Host (Stage 1):**
- Python 3.9+ (uses `str.removesuffix`)
- `adb` on `PATH`, device connected with USB debugging enabled and authorised

**Container / Linux box (Stage 2):**
- Python 3.9+, Java 8+ (JRE is enough)
- `mount`, `umount`, `unar`, `unzip`, `tar`, `brotli`, `rename` (perl-rename)
- Root or `--privileged` — loop-mounting `system.img` needs it

Stage 2 mounts filesystems and shells out constantly, so it is meant to run inside a
disposable Linux container. Stage 1 runs on whatever host the phone is plugged into
(macOS included).

### Tools directory

Stage 2 takes a `-t /path/to/tools` argument and expects this layout:

```
tools/
├── apktool_2.5.0.jar
├── atcmd/extract/combine_unsparse.sh
├── baksmali/
│   ├── baksmali-2.5.2.jar
│   └── smali-2.5.2.jar
├── imjtool/imjtool.ELF64
├── lpunpack_and_lpmake/bin/lpunpack
├── lz4/lz4
├── pacextractor/pacextractor
├── payload_dumper/payload_dumper.py
├── SALT/kdzmanager.sh
├── sdat2img/sdat2img.py
├── simg2img/simg2img
├── splitupdata.pl/splitupdate
└── vdexExtractor/tools/deodex/run.sh
```

`vdexExtractor` must be **built from source on Linux** — the prebuilt macOS binary will
not run in the container.

```bash
git clone https://github.com/anestisb/vdexExtractor.git tools/vdexExtractor
cd tools/vdexExtractor && ./make.sh
```

---

## Stage 1 — Extract from a live device (no root)

`/system`, `/product`, `/system_ext` and `/apex` are world-readable on retail builds, so
the ADB `shell` user can read them without root. `/data` cannot be read, which is why
runtime-DEX approaches come back empty on stock firmware.

```bash
adb devices                      # confirm the device is authorised
python3 android_file_extractor.py
```

Options:

```bash
python3 android_file_extractor.py \
    -o my_extract \      # base output directory
    --skip-apps \        # framework/ only, skip app/ and priv-app/
    --full-apps \        # whole app dirs incl. native libs (default: apk + oat only)
    --no-apex \          # don't pull /apex/*/javalib/*.jar into framework/
    --extras             # also dump dumpsys + package list (slow)
```

The output directory is auto-suffixed with manufacturer, model and Android version, and
contains a plain `/system` tree:

```
device_extract_noroot_samsung_SM-A165F_android14/
└── system/
    ├── build.prop            # synthesised from getprop, canonical block appended
    ├── framework/            # *.jar, framework-res.apk, oat/arm*/ (.vdex/.odex/.art)
    ├── app/<App>/<App>.apk   + app/<App>/oat/arm*/
    ├── priv-app/<App>/...
    └── etc/{permissions,sysconfig}
```

### A note on `build.prop`

The decompiler parses `build.prop` with substring matches in a loop that keeps the
**last** matching line, so every partition-scoped variant (`ro.system.build.version.release`,
`ro.vendor.build.version.sdk`, …) competes for the same value. The extractor therefore
dumps the full `getprop` output for reference and then appends a canonical block at the
end, so last-wins lands on the values we actually want. It also refuses to write a
malformed fingerprint, which would otherwise crash the decompiler's brand regex.

---

## Stage 2 — Decompile

```bash
mkdir -p ~/roms_to_decompile
mv device_extract_noroot_* ~/roms_to_decompile/

python3 decompile_docker.py -r ~/roms_to_decompile -t /path/to/tools
```

Or, running it in a container:

```bash
docker run --privileged -it \
    -v ~/roms_to_decompile:/roms \
    -v ~/tools:/tools \
    ubuntu:22.04 bash

# inside:
python3 decompile_docker.py -r /roms -t /tools
```

For firmware archives rather than device extracts, drop the `.zip` / `.kdz` / `.rar`
files straight into the ROMs directory. The script will unpack, chase down or synthesise
`system.img` (handling `payload.bin`, `UPDATE.APP`, `system.new.dat[.br]`, `.pac`,
sparse images, split `super.img`, `.lz4`), mount it, and proceed.

### Output

```
<roms>/ROMs/<vendor>/<version>/<model>/<archive_name>/
    ├── build.prop
    ├── etc/
    ├── framework/        # <name>.dex per framework jar, + <APK>/AndroidManifest.xml
    └── app/<App>/        # APK, AndroidManifest.xml, classes*.dex
<roms>/ToUpload/          # archives that processed successfully
<roms>/Errors/            # archives that failed
<roms>/versions.txt       # per-ROM version/vendor/model log
<roms>/errorLog.txt       # tracebacks
```

`framework/*.dex` is the payload most downstream analyses want — feed it to `jadx`,
`dex2jar`, WALA, or Soot.

```bash
jadx-gui ROMs/samsung/14/SM-A165F/*/framework/services.dex
```

---

## Version routing

`decompile_docker.py` branches on the first character of
`ro.build.version.release`:

| First char | Path taken |
|---|---|
| `8` | `android8decompilation.py` |
| `9` | `android9decompilation.py` |
| `1` | `android10decompilation.py` |

Note that `1` catches Android 10 **and** 11–19, all of which run the Android 10 path.
That has held up in practice through Android 14/15, since the VDEX/ODEX layout has not
meaningfully changed, but it is worth knowing.

If `release` doesn't start with a digit, the version is marked `Unassigned` and no
decompilation branch runs — the extractor warns about this at Stage 1.

---

## Known limitations

- App decompilation (`decompileApps10`) is commented out in the driver by default;
  framework-only runs are much faster and cover most system-service analysis. Uncomment
  the call if you need `app/` and `priv-app/` output.
- Google-signed apps and a hardcoded blacklist (Chrome, YouTube, Maps, GMS, …) are
  skipped during app decompilation.
- Stage 2 assumes a Linux environment throughout; the mount paths and `imjtool.ELF64`
  are not portable to macOS.
- Unisoc devices shipping `.pac` firmware may need `spd_dump` to obtain the archive
  before `pacextractor` can be used on it.
