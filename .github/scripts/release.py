"""Validate an edition against its changelog and stage only its Linux packages."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tomllib

EDITIONS = {"native": "Native", "cli": "CLI", "web-desktop": "Web and Electron"}


def version_for(edition):
    if edition == "native":
        return tomllib.loads(Path("native/Cargo.toml").read_text())["package"]["version"]
    if edition == "cli":
        return subprocess.check_output(["./cli/vibegateway-cli", "--version"], text=True).strip()
    return json.loads(Path("package.json").read_text())["version"]


def packages(edition, version):
    if edition == "cli":
        return [f"VibeGateway-CLI-{version}-linux-x86_64.tar.gz"]
    if edition == "native":
        base = f"VibeGateway-Native-{version}-linux-x86_64"
        return [base + ".AppImage", base + ".tar.gz", f"vibegateway-native_{version}_amd64.deb"]
    return [f"VibeGateway-{version}.AppImage", f"vibegateway_{version}_amd64.deb"]


def release_notes(edition, version, changelog, repo):
    heading = f"{EDITIONS[edition]} {version}"
    sections = [part.split("\n", 1)[1].strip() for part in changelog.split("\n## ")[1:]
                if part.startswith(heading + "\n")]
    if len(sections) != 1 or not sections[0]:
        raise ValueError(f"Expected one nonempty changelog entry for {heading}")
    root = f"https://github.com/{repo}/blob/main/"
    body = re.sub(r"\]\((?=(?:cli/|native/|docs/|package.json))", f"]({root}", sections[0])
    guide = {"native": "native/README.md", "cli": "cli/README.md",
             "web-desktop": "docs/web-desktop.md"}[edition]
    install = {
        "native": "Install the Debian package, make the AppImage executable, or extract the tarball and run `./AppRun`.",
        "cli": "Extract the tarball, keep the directory together and run `./vibegateway-cli` inside it.",
        "web-desktop": "Install the Debian package or make the AppImage executable. For the web server, use the source archive.",
    }[edition]
    return (f"## What changed\n\n{body}\n\n## Linux x86-64\n\n{install}\n\n"
            "Download `SHA256SUMS` next to your package and run "
            "`sha256sum --check --ignore-missing SHA256SUMS`. Confirm that the package is listed as `OK`.\n\n"
            f"[Installation and usage guide]({root}{guide})\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("edition", choices=EDITIONS)
    parser.add_argument("--tag")
    parser.add_argument("--stage", type=Path)
    parser.add_argument("--repo", default="Luziberto/VibeGateway")
    args = parser.parse_args()
    version = version_for(args.edition)
    tag = f"{args.edition}-v{version}"
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version) or args.tag not in (None, tag):
        parser.error(f"Expected {tag}, got {args.tag}")
    notes = release_notes(args.edition, version, Path("CHANGELOG.md").read_text(), args.repo)
    print(tag)
    if not args.stage:
        return
    dest = args.stage
    assets = dest / "assets"
    assets.mkdir(parents=True, exist_ok=False)
    (dest / "notes.md").write_text(notes)
    (dest / "title.txt").write_text(f"VibeGateway {EDITIONS[args.edition]} {version}\n")
    with (assets / "SHA256SUMS").open("w") as sums:
        for name in packages(args.edition, version):
            src = Path("release") / name
            if src.is_symlink() or not src.is_file() or not src.stat().st_size:
                raise ValueError(f"Missing or invalid package: {src}")
            shutil.copy(src, assets)
            with (assets / name).open("rb") as package:
                print(hashlib.file_digest(package, "sha256").hexdigest(), "  ", name, sep="", file=sums)


if __name__ == "__main__":
    main()
