#!/usr/bin/env python3
"""Read an overlay repository's settings for the workflows.

overlay.py devices      the device profiles (a JSON list): the overlay's
                        profiles that set "profile"
overlay.py targets      the target/subtarget of each device profile, one
                        per line
overlay.py get KEY      a value from overlay.yml, empty when it isn't set
overlay.py inputs       the paths whose contents go into the images: the
                        framework submodule and the overlay's config,
                        patches, profiles, feeds and keys

The overlay is the directory above the framework, or $OVERLAY.
"""

import json
import os
import sys
from pathlib import Path

import yaml

framework_dir = Path(__file__).resolve().parents[1]
overlay_dir = Path(os.environ.get("OVERLAY", framework_dir.parent)).absolute()


def settings():
    f = overlay_dir / "overlay.yml"
    return (yaml.safe_load(f.read_text()) or {}) if f.is_file() else {}


def devices():
    out = []
    for f in sorted((overlay_dir / "profiles").glob("*.yml")):
        if (yaml.safe_load(f.read_text()) or {}).get("profile"):
            out.append(f.stem)
    return out


def targets():
    out = []
    for stem in devices():
        p = yaml.safe_load((overlay_dir / "profiles" / f"{stem}.yml").read_text())
        out.append(f"{p['target']}/{p['subtarget']}")
    return sorted(set(out))


def inputs():
    paths = [framework_dir.relative_to(overlay_dir).as_posix(), "overlay.yml"]
    paths += settings().get("patch_folders", [])
    paths += [p for p in ("profiles", "feeds", "keys") if (overlay_dir / p).exists()]
    return paths


def main():
    cmd, args = (sys.argv[1], sys.argv[2:]) if len(sys.argv) > 1 else (None, [])
    if cmd == "devices" and not args:
        print(json.dumps(devices()))
    elif cmd == "get" and len(args) == 1:
        v = settings().get(args[0])
        print("" if v is None else str(v).strip())
    elif cmd == "targets" and not args:
        print("\n".join(targets()))
    elif cmd == "inputs" and not args:
        print(" ".join(inputs()))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
