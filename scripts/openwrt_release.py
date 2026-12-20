#!/usr/bin/env python3
"""Helpers for moving the overlay to a new OpenWrt point release.

sync                  make the feed revisions in profiles/openwrt-feeds.yml
                      and the release in profiles/release.yml follow the
                      revision in openwrt.yml, from the feeds.conf.default
                      the release tag pins (framework)
release-files OLD TARGET...
                      check that downloads.openwrt.org has the release's
                      config.buildinfo and kmods repository of every
                      TARGET (target/subtarget; target/subtarget:own-kmods
                      for an overlay with its own kmods repository, which
                      needs no kmods), and diff its shared
                      options against OLD's; writes a Markdown report and
                      fails while any is missing (framework)
check-patches [OLD]   apply an overlay's patch series to the revision the
                      way build.py does, regenerate it when everything
                      applies and write a Markdown report; OLD is the
                      release the patches were made against (for "git am -3")

The framework's check.yml runs sync, an overlay's Verify (verify.yml)
check-patches; both run locally too. Renovate (renovate.json) bumps the
revision in openwrt.yml. The overlay is the directory above the framework,
or $OVERLAY.
"""

import difflib
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

framework_dir = Path(__file__).resolve().parents[1]
overlay_dir = Path(os.environ.get("OVERLAY", framework_dir.parent)).absolute()
config_file = framework_dir / "openwrt.yml"
overlay_file = overlay_dir / "overlay.yml"
feeds_file = framework_dir / "profiles" / "openwrt-feeds.yml"
release_file = framework_dir / "profiles" / "release.yml"
downloads = "https://downloads.openwrt.org/releases"
# Every target's config.buildinfo has the options release.yml is based on,
# next to the ones that select the target and its devices; sync follows
# CONFIG_VERSION_REPO itself.
target_option = re.compile(r"CONFIG_TARGET_|^CONFIG_VERSION_REPO=")

work = Path(os.environ.get("OPENWRT_WORK", overlay_dir / "ci-work"))
report_file = Path(os.environ.get("REPORT_FILE", work / "report.md"))


def die(msg):
    print(msg, file=sys.stderr)
    sys.exit(2)


def run(cmd, cwd=None, check=True):
    p = subprocess.run(cmd, cwd=cwd, text=True, capture_output=True)
    if check and p.returncode:
        die(f"{' '.join(cmd)} failed:\n{p.stdout}{p.stderr}")
    return p


def config():
    text = config_file.read_text()
    out = {}
    for key in ("repo", "branch", "revision"):
        m = re.search(rf"^{key}:\s*(\S+)\s*$", text, re.M)
        if m:
            out[key] = m.group(1)
    if overlay_file.is_file():
        m = re.search(r"^patch_folders:\s*\n((?:[ \t]+-[ \t]+\S+[ \t]*\n)+)", overlay_file.read_text(), re.M)
        if m:
            out["patch_folders"] = re.findall(r"-\s+(\S+)", m.group(1))
    return out


def fetch(url):
    with urllib.request.urlopen(url, timeout=60) as r:
        return r.read().decode()


def target_url(tag, target):
    return f"{downloads}/{tag.lstrip('v')}/targets/{target}"


def published(url):
    try:
        fetch(url)
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
        return False
    return True


def feeds_conf(tag):
    # A release tag pins every feed in feeds.conf.default, the same
    # revisions its feeds.buildinfo lists later. The tag comes days before
    # downloads.openwrt.org has the release, and Renovate bumps on the tag.
    repo = re.sub(r"\.git$", "", config()["repo"])
    m = re.match(r"https://github\.com/([^/]+/[^/]+)$", repo)
    if not m:
        die(f"can't read feeds.conf.default from {repo}")
    return fetch(f"https://raw.githubusercontent.com/{m.group(1)}/{tag}/feeds.conf.default")


def sync():
    tag = config()["revision"]
    ver = tag.lstrip("v")

    # "src-git packages https://...packages.git^<sha>"
    revs = {}
    for line in feeds_conf(tag).splitlines():
        m = re.match(r"src-git\S*\s+(\S+)\s+\S+\^([0-9a-f]{40})", line)
        if m:
            revs[m.group(1)] = m.group(2)
    text = feeds_file.read_text()
    names = re.findall(r"^\s+- name:\s*(\S+)", text, re.M)
    missing = [n for n in names if n not in revs]
    if missing:
        die(f"feeds.conf.default of {tag} pins no revision for {', '.join(missing)}")
    for n in names:
        text = re.sub(
            rf"(- name:\s*{re.escape(n)}\n(?:[ \t]+\w+:.*\n)*?[ \t]+revision:\s*)[0-9a-f]{{40}}",
            rf"\g<1>{revs[n]}",
            text,
        )
    text = re.sub(r"v[\d.]+ feeds\.(buildinfo|conf\.default)", f"v{ver} feeds.conf.default", text)
    feeds_file.write_text(text)

    text = release_file.read_text()
    text = re.sub(r'(downloads\.openwrt\.org/releases/)[\d.]+"', rf'\g<1>{ver}"', text)
    text = re.sub(r"OpenWrt [\d.]+ release", f"OpenWrt {ver} release", text)
    release_file.write_text(text)
    print(f"Feeds and release.yml follow {tag}")


def release_files(old, targets):
    # The release config may have changed in ways release.yml has to
    # follow, and an image installs kmod-* packages from its target's kmods
    # repository: wait for both for every target the overlays build.
    tag = config()["revision"]
    rows, missing, diffs = [], [], {}
    # A target one overlay needs the release's kmods of and another not:
    # check them.
    own = {t.removesuffix(":own-kmods") for t in targets if t.endswith(":own-kmods")}
    need = {t for t in targets if not t.endswith(":own-kmods")}
    for t in sorted(own | need):
        url = target_url(tag, t)
        try:
            new = fetch(f"{url}/config.buildinfo").splitlines()
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
            new = None
        kmods = published(f"{url}/kmods/") if t in need else None
        rows.append((t, url, new is not None, kmods))
        if new is None or kmods is False:
            missing.append(t)
            continue
        if old and old != tag:
            shared = [line for line in new if not target_option.search(line)]
            before = [
                line
                for line in fetch(f"{target_url(old, t)}/config.buildinfo").splitlines()
                if not target_option.search(line)
            ]
            diff = "\n".join(
                difflib.unified_diff(before, shared, f"{old} config.buildinfo", f"{tag} config.buildinfo", lineterm="")
            )
            if diff:
                diffs.setdefault(diff, []).append(t)

    ok = lambda b: "own repository" if b is None else "✅" if b else "⏳ not yet"  # noqa: E731
    lines = [
        f"### OpenWrt `{tag}` on downloads.openwrt.org",
        "",
        "| Target | config.buildinfo | kmods |",
        "|---|---|---|",
    ]
    lines += [f"| [`{t}`]({url}/) | {ok(b)} | {ok(k)} |" for t, url, b, k in rows]
    lines.append("")
    if missing:
        lines += [
            f"Not published yet for {', '.join(f'`{t}`' for t in missing)}: images of these targets couldn't "
            "install kernel modules from the release. Run Check again (Actions > Check > Run workflow on this "
            "branch) once they are; merging before then is up to you.",
            "",
        ]
    if diffs:
        lines += [
            "Options shared by the targets (`CONFIG_TARGET_*` and `CONFIG_VERSION_REPO` left out) changed; "
            "check whether `profiles/release.yml` has to follow:",
            "",
        ]
        for diff, ts in diffs.items():
            lines += [
                f"<details><summary>{', '.join(f'<code>{t}</code>' for t in ts)}</summary>",
                "",
                "```diff",
                diff,
                "```",
                "",
                "</details>",
                "",
            ]
    elif old and old != tag and not missing:
        lines += ["The options shared by the targets didn't change from `" + old + "`.", ""]
    report_file.parent.mkdir(parents=True, exist_ok=True)
    report_file.write_text("\n".join(lines))
    print("\n".join(lines))
    return 1 if missing else 0


def check_patches(old=None):
    cfg = config()
    if not cfg.get("patch_folders"):
        die(f"No patch_folders in {overlay_file}")
    tag = cfg["revision"]
    tree = work / "openwrt"
    if tree.exists():
        run(["rm", "-rf", str(tree)])
    tree.mkdir(parents=True)
    git = lambda *a, check=True: run(["git", *a], cwd=tree, check=check)  # noqa: E731

    git("init", "-q")
    git("config", "user.name", "openwrt-release-ci")
    git("config", "user.email", "ci@invalid")
    git("remote", "add", "origin", cfg["repo"])
    # Also the tag the patches were made against, so "git am -3" finds their
    # pre-image blobs like it would in build.py's full clone.
    refs = sorted({tag, old or tag})
    print(f"### Fetching {', '.join(refs)}")
    git("fetch", "-q", "--depth", "1", "--no-tags", "origin", *[f"refs/tags/{r}:refs/tags/{r}" for r in refs])
    git("checkout", "-q", "-B", cfg["branch"], tag)

    patches = []
    for folder in cfg["patch_folders"]:
        patches += sorted((overlay_dir / folder).glob("*.patch"), key=lambda p: p.name)

    rows, failed, three_way, upstream = [], [], [], []
    for p in patches:
        r = git("am", "-3", str(p), check=False)
        out = r.stdout + r.stderr
        if r.returncode == 0:
            if "3-way merge" in out:
                three_way.append(p.name)
                rows.append((p.name, "applied with 3-way merge"))
            else:
                rows.append((p.name, "clean"))
            continue
        git("am", "--skip", check=False)
        if "No changes" in out or "already applied" in out:
            upstream.append(p.name)
            rows.append((p.name, "already in upstream, drop it"))
        else:
            failed.append(p.name)
            conflicts = re.findall(r"^CONFLICT .*$|^error: .*$", out, re.M)
            rows.append((p.name, "**FAILED** " + "; ".join(conflicts[:3]).replace("|", "\\|")))

    ok = not failed and not upstream
    if ok:
        # Same as "build.py --update". A full clone abbreviates the index
        # lines to 8 digits, a shallow one to 7: keep the existing patches'.
        folder = overlay_dir / cfg["patch_folders"][0]
        for p in folder.glob("*.patch"):
            p.unlink()
        git("format-patch", "--abbrev=8", "--no-signature", "--zero-commit", "-N", f"{tag}..HEAD", "-o", str(folder))

    lines = [
        f"### Patch series on OpenWrt `{tag}`",
        "",
        f"{len(patches)} patches: {len(patches) - len(failed) - len(upstream)} applied"
        + (f" ({len(three_way)} with 3-way merge)" if three_way else "")
        + f", {len(failed)} failed, {len(upstream)} already upstream.",
        "",
    ]
    if not ok:
        lines += [
            "Some patches need manual work: run `./build.py --rebase`, resolve them in `openwrt/`, "
            "`./build.py --update` and push to this branch. Failures after the first one may only follow from it.",
            "",
        ]
    lines += ["<details><summary>Patches</summary>", "", "| Patch | Result |", "|---|---|"]
    lines += [f"| `{n}` | {s} |" for n, s in rows] + ["", "</details>"]
    report_file.parent.mkdir(parents=True, exist_ok=True)
    report_file.write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0 if ok else 1


def main():
    cmd, args = (sys.argv[1], sys.argv[2:]) if len(sys.argv) > 1 else (None, [])
    if cmd == "sync" and not args:
        sync()
    elif cmd == "release-files" and len(args) >= 2:
        sys.exit(release_files(args[0], args[1:]))
    elif cmd == "check-patches" and len(args) <= 1:
        sys.exit(check_patches(*args))
    else:
        die(__doc__)


if __name__ == "__main__":
    main()
