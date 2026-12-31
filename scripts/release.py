#!/usr/bin/env python3
"""Build this platform's MoonOceans release locally and publish it to GitHub.

Releases are built on the machine that owns the signing identity instead of on
a hosted runner: macOS builds are signed with the local Developer ID and can be
notarized, and GitHub's macOS runners have repeatedly failed to be provisioned
at all. Linux and Windows cannot be cross-compiled by PyInstaller, so their
binaries come from the on-demand ``build-other-platforms`` workflow and are
attached with ``--attach-ci``.

What it does, in order:

1. checks the release preconditions (clean tree, tag ``v<version>`` on HEAD,
   ``pyproject.toml`` and ``moonoceans/__init__.py`` agreeing);
2. builds the single-file app (``scripts/build_app.py``);
3. packages the desktop bundle for this platform
   (``scripts/package_desktop.py`` -- on macOS that signs with the Developer ID
   identity, and notarizes + staples when notary credentials are configured);
4. stages the single-file binary under its release asset name;
5. writes ``SHA256SUMS.txt`` over everything that will be uploaded;
6. creates (or updates) the GitHub release, marked latest.

Everything it shells out to is what the docs describe, so ``--dry-run`` prints
the equivalent commands. Standard library only, like the other scripts here.

Usage::

    python3 scripts/release.py                 # build, package, publish
    python3 scripts/release.py --dry-run       # show the plan, upload nothing
    python3 scripts/release.py --no-build      # reuse an existing dist/
    python3 scripts/release.py --attach-ci     # also pull Linux/Windows artifacts
"""

from __future__ import annotations

import argparse
import hashlib
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
DESKTOP = DIST / "desktop"
OTHER_WORKFLOW = "build-other-platforms.yml"

REPO = "ai-nikolai/MoonOceansAgent"


def run(command, *, check=True, capture=False, dry=False):
    if dry:
        print("  $ " + " ".join(str(part) for part in command))
        return ""
    result = subprocess.run(
        [str(part) for part in command],
        cwd=ROOT, text=True, capture_output=capture)
    if check and result.returncode != 0:
        sys.exit(f"command failed ({result.returncode}): {' '.join(map(str, command))}")
    return (result.stdout or "").strip() if capture else ""


def read_version():
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    match = re.search(r'(?m)^version = "([^"]+)"', text)
    if not match:
        sys.exit("could not find a static version in pyproject.toml")
    return match.group(1)


def read_package_version():
    text = (ROOT / "moonoceans" / "__init__.py").read_text(encoding="utf-8")
    match = re.search(r'__version__ = "([^"]+)"', text)
    return match.group(1) if match else ""


def host_platform():
    system = platform.system().lower()
    machine = platform.machine().lower()
    if system == "darwin":
        arch = "arm64" if machine in ("arm64", "aarch64") else "x86_64"
        return "macos", arch, DIST / "moonoceans", f"moonoceans-macos-{arch}"
    if system == "linux":
        arch = "arm64" if machine in ("arm64", "aarch64") else "x86_64"
        return "linux", arch, DIST / "moonoceans", f"moonoceans-linux-{arch}"
    if os.name == "nt":
        return "windows", "x64", DIST / "moonoceans.exe", "moonoceans-windows-x64.exe"
    sys.exit(f"unsupported build platform: {system} {machine}")


def host_arches(plat, default_arch):
    """Which architectures to build.

    macOS ships two: a native ``arm64`` (smaller, no Rosetta on Apple silicon)
    and a ``universal`` build that covers Intel. Select with
    ``MOONOCEANS_ARCH="arm64 universal"`` (space or comma separated); other
    platforms build their single host architecture.
    """
    spec = os.environ.get("MOONOCEANS_ARCH", "").strip()
    if plat != "macos" or not spec:
        return [default_arch]
    arches = [part for part in spec.replace(",", " ").split() if part]
    return arches or [default_arch]


def python_for_arch(arch):
    """Interpreter to build this architecture with.

    A universal2 binary can only be produced by a universal2 CPython, so
    MOONOCEANS_UNIVERSAL_PYTHON points at one (the python.org framework);
    every other architecture uses the interpreter running this script.
    """
    if arch == "universal":
        return os.environ.get("MOONOCEANS_UNIVERSAL_PYTHON") or sys.executable
    return sys.executable


def preflight(version, dry):
    """Fail before doing any work if the release would be wrong."""
    problems = []
    package_version = read_package_version()
    if package_version != version:
        problems.append(
            f"moonoceans/__init__.py says {package_version!r} but pyproject.toml "
            f"says {version!r} -- bump both")
    status = run(["git", "status", "--porcelain"], capture=True, dry=dry, check=False)
    if status and not dry:
        problems.append(f"working tree is dirty:\n{status}")
    tag = f"v{version}"
    tag_commit = run(["git", "rev-list", "-n", "1", tag], capture=True,
                     dry=dry, check=False)
    head = run(["git", "rev-parse", "HEAD"], capture=True, dry=dry, check=False)
    if tag_commit and head and tag_commit != head:
        problems.append(
            f"tag {tag} points at {tag_commit[:7]}, not HEAD ({head[:7]})")
    if not tag_commit and not dry:
        problems.append(f"tag {tag} does not exist yet -- "
                        f"run: git tag -a {tag} -m 'release {version}' && git push origin {tag}")
    if problems:
        sys.exit("release preflight failed:\n  - " + "\n  - ".join(problems))


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def collect_uploads(version, staged_binaries, attach_ci, dry):
    """Every file that goes into the release, as (path, asset name) pairs."""
    uploads = list(staged_binaries)
    for staged in uploads:
        if not staged.is_file():
            sys.exit(f"missing built binary: {staged} (run without --no-build)")

    if DESKTOP.is_dir():
        uploads.extend(sorted(p for p in DESKTOP.iterdir() if p.is_file()))

    # Artifacts built on another machine (Linux/Windows bundles, an Intel macOS
    # build) are staged here by hand or by --attach-ci.
    other = DIST / "other"
    if other.is_dir():
        uploads.extend(sorted(p for p in other.iterdir() if p.is_file()))

    if attach_ci:
        ci_dir = DIST / "ci"
        # `gh run download` has no --workflow selector, so resolve the run id
        # of the most recent build-other-platforms dispatch first.
        run_id = run(["gh", "run", "list", "-R", REPO, "--workflow",
                      OTHER_WORKFLOW, "--limit", "1", "--json", "databaseId",
                      "--jq", ".[0].databaseId"], capture=True, dry=dry, check=False)
        if run_id:
            run(["gh", "run", "download", run_id, "-R", REPO, "-D", str(ci_dir)],
                dry=dry, check=False)
        if ci_dir.is_dir():
            for path in sorted(ci_dir.rglob("*")):
                if path.is_file():
                    target = DIST / path.name
                    if not dry:
                        shutil.copy2(path, target)
                    uploads.append(target)
            if not dry:
                shutil.rmtree(ci_dir, ignore_errors=True)
        elif not dry:
            print("  (no build-other-platforms artifacts found)")
    return uploads


def write_checksums(uploads, dry):
    lines = [f"{sha256(path)}  {path.name}" for path in uploads]
    checksum_file = DIST / "SHA256SUMS.txt"
    if dry:
        print(f"  would write {checksum_file.name} with {len(lines)} entries")
    else:
        checksum_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return checksum_file


def publish(version, assets, dry):
    tag = f"v{version}"
    exists = run(["gh", "release", "view", tag, "-R", REPO],
                 capture=True, dry=dry, check=False)
    if not exists and not dry:
        run(["gh", "release", "create", tag, *assets, "-R", REPO,
             "--title", f"MoonOceans {version}", "--generate-notes", "--latest"])
    else:
        run(["gh", "release", "upload", tag, *assets, "-R", REPO, "--clobber"],
            dry=dry)
    print(f"published {tag} with {len(assets)} asset(s)")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true",
                        help="print what would run, build and upload nothing")
    parser.add_argument("--no-build", action="store_true",
                        help="reuse the existing dist/ artifacts")
    parser.add_argument("--attach-ci", action="store_true",
                        help="also attach the Linux/Windows artifacts from the "
                             "build-other-platforms workflow")
    args = parser.parse_args(argv)

    version = read_version()
    plat, arch, binary, asset_name = host_platform()
    arches = host_arches(plat, arch)
    print(f"MoonOceans {version} -> {plat}/{' + '.join(arches)}")

    preflight(version, args.dry_run)

    staged = []
    if not args.no_build:
        # dist/desktop is a scratch directory: a leftover bundle from an earlier
        # version would otherwise be shipped alongside this release.
        if not args.dry_run and DESKTOP.is_dir():
            for stale in DESKTOP.iterdir():
                if stale.is_file():
                    stale.unlink()
        for variant in arches:
            python = python_for_arch(variant)
            build = [python, "scripts/build_app.py"]
            if plat == "macos" and variant == "universal":
                # Needs a universal2 CPython (the python.org framework):
                # PyInstaller merges the two slices.
                build += ["--target-arch", "universal2"]
            run(build, dry=args.dry_run)
            package = [python, "scripts/package_desktop.py",
                       "--binary", str(binary), "--version", version,
                       "--platform", plat, "--arch", variant]
            if plat == "macos":
                # The curl installer fetches the bare executable, so it is
                # signed separately from the .app bundle.
                package.append("--sign-binary")
            run(package, dry=args.dry_run)
            # Copy the executable only *after* packaging: on macOS
            # --sign-binary signs ``binary`` in place, so a copy taken before
            # this point ships an ad-hoc signed executable to the curl
            # installer.
            name = (f"moonoceans-macos-{variant}" if plat == "macos"
                    else asset_name)
            target = DIST / name
            if args.dry_run:
                print(f"  $ cp {binary} {target}")
            else:
                shutil.copy2(binary, target)
                target.chmod(0o755)
            staged.append(target)
    else:
        print("skipping build and packaging (--no-build); reusing dist/")
        staged = [DIST / (f"moonoceans-macos-{variant}" if plat == "macos"
                          else asset_name) for variant in arches]

    uploads = collect_uploads(version, staged, args.attach_ci, args.dry_run)
    checksum_file = write_checksums(uploads, args.dry_run)
    assets = [str(path) for path in uploads] + [str(checksum_file)]
    publish(version, assets, args.dry_run)

    print("\nNext:")
    print("  - upload to PyPI (mini-code-cli first): see docs/RELEASING.md")
    print("  - sync install.sh / install.ps1 into ai-nikolai.github.io if they changed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
