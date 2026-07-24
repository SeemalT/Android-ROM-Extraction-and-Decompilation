#!/usr/bin/env python3
"""
Android System Files Extractor (Non-Root Version)

Pulls the framework / app / priv-app payload from a connected Android device
over ADB (no root) and lays it out so the (updated, mount-free) decompile_docker.py
can consume it directly.

The updated decompile_docker.py no longer mounts a system image. Its mount()
now just runs `find <folder> -name framework/app/priv-app/etc -type d` and copies
the contents, plus the build.prop whose path contains "system/build.prop". So all
this script has to do is reproduce a normal /system tree on disk:

    <output_dir>/system/
        build.prop            <- synthesised from getprop, decompiler-compatible
        framework/            <- *.jar, framework-res.apk, oat/arm*/ (.vdex/.odex/.art)
        app/<App>/<App>.apk   + app/<App>/oat/arm*/*.vdex,*.odex
        priv-app/<App>/...
        etc/permissions, etc/sysconfig

Because /system (and /product, /system_ext, /apex) are world-readable on retail
builds, the adb 'shell' user can read them without root. /data is NOT readable
without root, which is why the old runtime-dex approach pulled nothing useful.

To decompile, drop the produced folder into a ROMs directory and run
decompile_docker.py against that directory (see the printed instructions).

Usage:
    python3 android_file_extractor.py [-o OUTPUT_DIR] [options]

Options:
    -o, --output      Base output directory
    --skip-apps       Only pull framework (skip app/ and priv-app/)
    --full-apps       Pull entire app dirs incl. native libs (default: apk + oat only)
    --no-apex         Do not pull /apex/*/javalib/*.jar into framework/
    --extras          Also dump dumpsys/manifests/package info (slow, optional)

Requirements:
    - ADB installed and on PATH
    - Device connected, authorised, USB debugging on
"""

import os
import argparse
import subprocess
import sys
import re
import json
from pathlib import Path

# ---------------------------------------------------------------------------
# Low-level adb helpers
# ---------------------------------------------------------------------------

def adb(args, timeout=300, text=True):
    """Run an adb command. Returns CompletedProcess. Never raises on non-zero."""
    try:
        return subprocess.run(['adb'] + args, capture_output=True, text=text,
                              timeout=timeout)
    except subprocess.TimeoutExpired:
        print(f"  ! adb {' '.join(args[:3])}... timed out")
        return subprocess.CompletedProcess(args, 1, '', 'timeout')
    except Exception as e:
        print(f"  ! adb error: {e}")
        return subprocess.CompletedProcess(args, 1, '', str(e))


def adb_shell(cmd, timeout=120):
    """Run a shell command on device, return stdout (stripped)."""
    r = adb(['shell', cmd], timeout=timeout)
    return (r.stdout or '').strip()


def getprop(name):
    """getprop a single property (reliable, permission-free)."""
    return adb_shell(f'getprop {name}')


def dev_isdir(path):
    return adb_shell(f'[ -d "{path}" ] && echo YES || echo NO') == 'YES'


def dev_ls(path):
    """List immediate entry names under a device directory (empty list on failure)."""
    out = adb_shell(f'ls -1 "{path}" 2>/dev/null')
    if not out:
        return []
    return [line.strip() for line in out.split('\n') if line.strip()]


def pull(remote, local, timeout=1200):
    """adb pull remote -> local. Creates parent dir. Non-fatal on failure."""
    os.makedirs(os.path.dirname(local) or '.', exist_ok=True)
    r = adb(['pull', remote, local], timeout=timeout)
    ok = r.returncode == 0 or os.path.exists(local)
    if not ok:
        err = (r.stderr or '').strip().split('\n')[-1] if r.stderr else ''
        print(f"  - could not pull {remote}  ({err})")
    return ok


# ---------------------------------------------------------------------------
# Device info
# ---------------------------------------------------------------------------

def check_adb():
    r = adb(['devices'], timeout=30)
    if r.returncode != 0 or 'not found' in (r.stderr or '').lower():
        print("Error: ADB not found. Install it and put it on your PATH.")
        return False
    devices = [ln for ln in (r.stdout or '').split('\n') if '\tdevice' in ln]
    if not devices:
        print("Error: No authorised device. Connect a device and accept the RSA prompt.")
        return False
    return True


def get_device_info():
    info = {
        'android_version': getprop('ro.build.version.release'),
        'sdk_version':     getprop('ro.build.version.sdk'),
        'model':           getprop('ro.product.model'),
        'manufacturer':    getprop('ro.product.manufacturer'),
    }
    if not info['android_version']:
        info['android_version'] = getprop('ro.build.version.release_or_codename')
    print("Device info:")
    print(f"  Manufacturer:    {info['manufacturer']}")
    print(f"  Model:           {info['model']}")
    print(f"  Android version: {info['android_version']} (SDK {info['sdk_version']})")
    return info


# ---------------------------------------------------------------------------
# build.prop  (decompile_docker.py-compatible)
# ---------------------------------------------------------------------------
#
# decompile_docker.py main() parses build.prop like this (simplified):
#
#   if "build.version.release" in line:   vNum   = line.split("=")[1].strip()
#   elif "ro.build.fingerprint" in line:  vendor = <brand from fingerprint>
#   elif "ro.product.system.manufacturer" in line: vendor = line.split("=")[1]
#   elif "ro.product.model" in line:      romName = line.split("=")[1].strip()
#   elif "ro.product.system.model" in line: romName = line.split("=")[1].strip()
#   elif ".sdk=" in line:                 sdk    = line.split("=")[1].strip()
#
# The checks are *substring* matches and the loop keeps the LAST matching line,
# so every partition-scoped variant getprop emits
# (ro.system.build.version.release, ro.vendor.build.version.sdk, ...) competes
# for the value. vNum[0] then selects the decompilation branch (10.x -> "1") and
# sdk is passed straight to the decompile functions.
#
# To make the result deterministic we dump everything (useful for reference) and
# then APPEND a canonical block at the very end so last-wins lands on our values.

def _first_nonempty(*keys):
    for k in keys:
        v = getprop(k)
        if v:
            return v
    return ''


def extract_build_prop(system_root):
    print("\n** Synthesising decompiler-compatible build.prop **")
    os.makedirs(system_root, exist_ok=True)
    out_path = os.path.join(system_root, 'build.prop')

    # Full getprop dump, converted to key=value.
    dump = adb(['shell', 'getprop'], timeout=60).stdout or ''
    lines = []
    for line in dump.split('\n'):
        m = re.match(r'\[([^\]]+)\]:\s*\[([^\]]*)\]', line)
        if m:
            lines.append(f"{m.group(1)}={m.group(2)}")

    # Canonical values fetched directly (with sensible partition fallbacks).
    release = _first_nonempty('ro.build.version.release',
                              'ro.build.version.release_or_codename',
                              'ro.system.build.version.release')
    sdk = _first_nonempty('ro.build.version.sdk',
                          'ro.system.build.version.sdk')
    model = _first_nonempty('ro.product.model',
                            'ro.product.system.model',
                            'ro.product.vendor.model')
    fingerprint = _first_nonempty('ro.build.fingerprint',
                                  'ro.system.build.fingerprint',
                                  'ro.vendor.build.fingerprint',
                                  'ro.product.build.fingerprint',
                                  'ro.bootimage.build.fingerprint')
    manufacturer = _first_nonempty('ro.product.manufacturer',
                                   'ro.product.system.manufacturer')

    canonical = [
        '',
        '# ---- canonical keys appended for decompile_docker.py (last-wins parse) ----',
    ]
    if release:
        canonical.append(f'ro.build.version.release={release}')
    if sdk:
        # matches the parser's ".sdk=" branch; not a substring of any other key here
        canonical.append(f'ro.build.version.sdk={sdk}')
    if model:
        # ro.product.model is NOT a substring of ro.product.system.model, so
        # this cleanly sets romName without clashing with the system.model elif.
        canonical.append(f'ro.product.model={model}')
    # Vendor line MUST be the last vendor-relevant line so it wins. Prefer the
    # fingerprint (decompiler derives brand from it); fall back to manufacturer.
    # Guard against an empty/odd fingerprint, which would crash the decompiler's
    # regex (match.group(1) on None).
    if fingerprint and re.match(r'^[A-Za-z]', fingerprint):
        canonical.append(f'ro.build.fingerprint={fingerprint}')
    elif manufacturer:
        canonical.append(f'ro.product.system.manufacturer={manufacturer}')

    with open(out_path, 'w') as f:
        f.write('\n'.join(lines))
        f.write('\n')
        f.write('\n'.join(canonical))
        f.write('\n')

    print(f"  build.prop -> {out_path}")
    print(f"  release={release!r}  sdk={sdk!r}  model={model!r}  "
          f"vendor<-{'fingerprint' if fingerprint else 'manufacturer'}")
    if not release or not release[:1].isdigit():
        print("  ! WARNING: release does not start with a digit; decompile_docker.py "
              "will treat vNum as 'Unassigned' and run no branch.")
    return release


# ---------------------------------------------------------------------------
# Framework: the core of what the decompiler consumes
# ---------------------------------------------------------------------------

FRAMEWORK_CANDIDATES = [
    '/system/framework',
    '/system/system/framework',   # some super-partition layouts nest system/system
]


def extract_framework(system_root, pull_apex=True):
    print("\n** Pulling /system/framework (jars, oat/arm*/ vdex+odex+art, apks) **")
    src = next((c for c in FRAMEWORK_CANDIDATES
                if dev_isdir(c) and dev_ls(c)), None)
    if not src:
        print("  ! No readable framework directory found on device.")
        return

    dst = os.path.join(system_root, 'framework')
    print(f"  source: {src}")
    # Whole-directory pull is the most complete: it brings *.jar, framework-res.apk,
    # arm*/ and oat/arm*/ with their .vdex/.odex/.art in one shot.
    pull(src, dst, timeout=3600)

    jars = len(list(Path(dst).glob('*.jar'))) if os.path.isdir(dst) else 0
    vdex = len(list(Path(dst).rglob('*.vdex'))) if os.path.isdir(dst) else 0
    odex = len(list(Path(dst).rglob('*.odex'))) if os.path.isdir(dst) else 0
    print(f"  got {jars} jars, {vdex} vdex, {odex} odex")

    if pull_apex:
        _pull_apex_jars(dst)


def _pull_apex_jars(framework_dst):
    """Android 10+ moved several framework jars into APEX modules
    (/apex/<module>/javalib/*.jar). They're deodexed and decompilable, so add any
    that aren't already present. decompiler only globs framework/*jar (flat), so
    place them flat, without overwriting the real /system/framework jars."""
    if not dev_isdir('/apex'):
        return
    print("  scanning /apex for extra framework jars...")
    modules = dev_ls('/apex')
    added = 0
    for mod in modules:
        # skip the @version duplicate mount points apex creates
        if '@' in mod:
            continue
        javalib = f'/apex/{mod}/javalib'
        if not dev_isdir(javalib):
            continue
        for name in dev_ls(javalib):
            if not name.endswith('.jar'):
                continue
            local = os.path.join(framework_dst, name)
            if os.path.exists(local):
                continue  # /system/framework version wins
            if pull(f'{javalib}/{name}', local, timeout=600):
                added += 1
    if added:
        print(f"  added {added} apex jars")


# ---------------------------------------------------------------------------
# Apps: app/ and priv-app/  (also merges product / system_ext partitions)
# ---------------------------------------------------------------------------

APP_SOURCES = [
    ('/system/app',            'app'),
    ('/system/priv-app',       'priv-app'),
    ('/system/product/app',    'app'),
    ('/system/product/priv-app', 'priv-app'),
    ('/product/app',           'app'),
    ('/product/priv-app',      'priv-app'),
    ('/system/system_ext/app', 'app'),
    ('/system/system_ext/priv-app', 'priv-app'),
    ('/system_ext/app',        'app'),
    ('/system_ext/priv-app',   'priv-app'),
]


def extract_apps(system_root, full=False):
    print("\n** Pulling app/ and priv-app/ (apk + oat per app) **")
    total = 0
    for remote_root, bucket in APP_SOURCES:
        if not dev_isdir(remote_root):
            continue
        target_root = os.path.join(system_root, bucket)
        os.makedirs(target_root, exist_ok=True)
        entries = dev_ls(remote_root)
        if entries:
            print(f"  {remote_root} -> {bucket}/  ({len(entries)} entries)")
        for name in entries:
            remote = f'{remote_root}/{name}'
            if dev_isdir(remote):
                if full:
                    # everything incl. lib/ native code
                    if pull(remote, os.path.join(target_root, name), timeout=1800):
                        total += 1
                else:
                    # lean: just the apk(s) + oat dir, which is all the decompiler needs
                    pulled_any = False
                    for apk in dev_ls(remote):
                        if apk.endswith('.apk'):
                            if pull(f'{remote}/{apk}',
                                    os.path.join(target_root, name, apk), timeout=900):
                                pulled_any = True
                    if dev_isdir(f'{remote}/oat'):
                        pull(f'{remote}/oat',
                             os.path.join(target_root, name, 'oat'), timeout=900)
                        pulled_any = True
                    if pulled_any:
                        total += 1
            elif name.endswith('.apk'):
                # older flat layout: <root>/Foo.apk
                base = name[:-4]
                if pull(remote, os.path.join(target_root, base, name), timeout=900):
                    total += 1
    print(f"  pulled {total} app packages")


# ---------------------------------------------------------------------------
# etc/  (permission / sysconfig xml — relevant to permission-gating analysis)
# ---------------------------------------------------------------------------

def extract_etc(system_root):
    print("\n** Pulling etc/permissions and etc/sysconfig **")
    etc_dst = os.path.join(system_root, 'etc')
    os.makedirs(etc_dst, exist_ok=True)
    for sub in ('permissions', 'sysconfig'):
        for base in ('/system/etc', '/system/system/etc'):
            remote = f'{base}/{sub}'
            if dev_isdir(remote):
                pull(remote, os.path.join(etc_dst, sub), timeout=600)
                break


# ---------------------------------------------------------------------------
# Optional extras (not needed by the decompiler)
# ---------------------------------------------------------------------------

def extract_extras(output_dir):
    print("\n** Extras: dumpsys / package info **")
    extras = os.path.join(output_dir, 'extras')
    os.makedirs(extras, exist_ok=True)

    pkgs = adb_shell('pm list packages -f', timeout=120)
    packages = []
    for line in pkgs.split('\n'):
        if line.startswith('package:'):
            parts = line[8:].split('=')
            if len(parts) == 2:
                packages.append({'path': parts[0], 'package': parts[1]})
    with open(os.path.join(extras, 'package_list.json'), 'w') as f:
        json.dump(packages, f, indent=2)
    print(f"  {len(packages)} packages listed")

    ds = os.path.join(extras, 'dumpsys')
    os.makedirs(ds, exist_ok=True)
    for svc in ('package', 'permission', 'activity', 'window'):
        out = adb_shell(f'dumpsys {svc}', timeout=120)
        if out:
            with open(os.path.join(ds, f'{svc}.txt'), 'w') as f:
                f.write(out)


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description='Extract framework/app payload from a non-rooted Android device '
                    'into a folder the (mount-free) decompile_docker.py can consume.')
    parser.add_argument('-o', '--output', dest='output_dir',
                        default='device_extract_noroot',
                        help='Base output directory')
    parser.add_argument('--skip-apps', action='store_true',
                        help='Only pull framework (skip app/ and priv-app/)')
    parser.add_argument('--full-apps', action='store_true',
                        help='Pull whole app dirs incl. native libs (default: apk+oat)')
    parser.add_argument('--no-apex', action='store_true',
                        help='Do not pull apex javalib jars into framework/')
    parser.add_argument('--extras', action='store_true',
                        help='Also dump dumpsys/package info (optional, slow)')
    args = parser.parse_args()

    print("Android System Files Extractor (Non-Root Version)")
    print("=================================================")

    if not check_adb():
        sys.exit(1)

    info = get_device_info()

    output_dir = f"{args.output_dir}_{info['manufacturer']}_{info['model']}_android{info['android_version']}"
    output_dir = re.sub(r'[^\w\-_.]', '_', output_dir)
    output_dir = os.path.abspath(output_dir)
    # decompile_docker.py's mount() finds framework/app/etc by name and the
    # build.prop whose path contains "system/build.prop", so a plain /system tree
    # is exactly what it wants.
    system_root = os.path.join(output_dir, 'system')
    os.makedirs(system_root, exist_ok=True)
    print(f"\nExtracting to: {output_dir}")
    print(f"  (decompiler tree at {os.path.join(os.path.basename(output_dir), 'system')}/)")

    extract_build_prop(system_root)
    extract_framework(system_root, pull_apex=not args.no_apex)
    if not args.skip_apps:
        extract_apps(system_root, full=args.full_apps)
    extract_etc(system_root)
    if args.extras:
        extract_extras(output_dir)

    print("\nExtraction complete.")
    print(f"Tree: {system_root}")
    print("  (framework/, app/, priv-app/, etc/, build.prop)")
    print("\nThe updated decompile_docker.py works on folders directly (no mounting).")
    print("Put this extract folder inside a ROMs directory and point the decompiler at it:")
    print(f"  mkdir -p ~/roms_to_decompile")
    print(f"  mv {output_dir} ~/roms_to_decompile/")
    print(f"  python3 decompile_docker.py -r ~/roms_to_decompile -t /path/to/tools")
    print("  # results land in ~/roms_to_decompile/ROMs/<vendor>/<version>/...")


if __name__ == '__main__':
    main()
