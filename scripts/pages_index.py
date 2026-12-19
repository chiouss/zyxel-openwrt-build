#!/usr/bin/env python3
"""Write the GitHub Pages download page from the repository's releases.

pages_index.py OUTDIR

The newest release gets a section per device with its images and SHA-256
sums; older releases are listed below it. Images stay on the releases (Pages
isn't meant for large files), the page only links to them. Reads the
releases with "gh api", so GH_TOKEN and GITHUB_REPOSITORY must be set.
The title, the devices and how to install them come from the overlay's
overlay.yml (overlay.py); the overlay is the directory above the framework,
or $OVERLAY.
"""

import html
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import overlay

base_dir = overlay.overlay_dir
repo = os.environ["GITHUB_REPOSITORY"]
settings = overlay.settings()


def readme_models():
    """Map each model in the README's list to how it names it, e.g.
    "nwa1123acv3" to "NWA1123ACv3/WAC500"."""
    text = (base_dir / "README.md").read_text()
    m = re.search(r"supported models:\n((?:- .*\n)+)", text)
    names = {}
    for line in (m.group(1).splitlines() if m else []):
        for name in line.split(":", 1)[-1].split(","):
            name = name.strip()
            names[name.split("/")[0].lower()] = name
    return names


def devices():
    names = readme_models()
    out = []
    for stem in overlay.devices():
        f = base_dir / "profiles" / f"{stem}.yml"
        model = stem.removeprefix("zyxel_")
        if model not in names:
            m = re.search(r"^description: Build image for the (?:Zyxel )?(.+)$", f.read_text(), re.M)
            names[model] = m.group(1) if m else model
        out.append((f.stem, names[model]))
    return out


def releases():
    out = subprocess.run(
        ["gh", "api", f"repos/{repo}/releases?per_page=30"], check=True, capture_output=True, text=True
    ).stdout
    return [r for r in json.loads(out) if not r["draft"]]


def kind(name):
    # initramfs-factory.bin is an initramfs image, not the factory image.
    for k in ("sysupgrade", "initramfs", "factory"):
        if k in name:
            return k
    return "other"


def size(n):
    return f"{n / 1048576:.1f} MB"


def page(rels):
    e = html.escape
    parts = []
    if not rels:
        parts.append("<p>No release yet.</p>")
    else:
        latest = rels[0]
        parts.append(
            f'<h2>Latest: <a href="{e(latest["html_url"])}">{e(latest["name"] or latest["tag_name"])}</a></h2>'
        )
        parts.append(f'<p class="meta">Published {e(latest["published_at"][:10])}</p>')
        for profile, model in devices():
            assets = sorted(
                (a for a in latest["assets"] if profile in a["name"]),
                key=lambda a: (["sysupgrade", "factory", "initramfs", "other"].index(kind(a["name"])), a["name"]),
            )
            if not assets:
                continue
            rows = []
            for a in assets:
                digest = (a.get("digest") or "").removeprefix("sha256:")
                rows.append(
                    f'<tr><td><span class="tag">{kind(a["name"])}</span></td>'
                    f'<td><a href="{e(a["browser_download_url"])}">{e(a["name"])}</a></td>'
                    f'<td class="num">{size(a["size"])}</td>'
                    f'<td><code>{e(digest)}</code></td></tr>'
                )
            parts.append(
                f'<section><h3>{e(model)}</h3><table><thead><tr><th>Type</th><th>File</th>'
                f'<th class="num">Size</th><th>SHA-256</th></tr></thead>'
                f'<tbody>{"".join(rows)}</tbody></table></section>'
            )
        if len(rels) > 1:
            items = "".join(
                f'<li><a href="{e(r["html_url"])}">{e(r["name"] or r["tag_name"])}</a></li>' for r in rels[1:]
            )
            parts.append(f"<h2>Earlier releases</h2><ul>{items}</ul>")

    title = settings.get("title", "OpenWrt images")
    kmods = ""
    if settings.get("kmods_key"):
        key = Path(settings["kmods_key"]).name
        kmods = (
            '<p class="lead">The images install kernel modules (<code>kmod-*</code>) from the apk repository on\n'
            f'this site under <code>targets/</code>, signed with\n<a href="{e(key)}">this key</a>, '
            "and everything else from the OpenWrt\nrelease.</p>\n"
        )
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(title)}</title>
<style>
:root {{ --bg: #ffffff; --fg: #1f2328; --muted: #59636e; --line: #d1d9e0; --accent: #0969da; --chip: #eef1f4; }}
@media (prefers-color-scheme: dark) {{
  :root {{ --bg: #0d1117; --fg: #e6edf3; --muted: #9198a1; --line: #30363d; --accent: #4493f8; --chip: #21262d; }}
}}
* {{ box-sizing: border-box; }}
body {{ margin: 0 auto; max-width: 1000px; padding: 24px 16px 48px; background: var(--bg); color: var(--fg);
  font: 15px/1.5 -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif; }}
a {{ color: var(--accent); }}
h1 {{ font-size: 1.6em; margin: 0 0 4px; }}
h2 {{ margin-top: 32px; font-size: 1.25em; }}
h3 {{ margin: 24px 0 8px; font-size: 1.05em; }}
.meta, .lead {{ color: var(--muted); }}
section {{ overflow-x: auto; }}
table {{ border-collapse: collapse; width: 100%; font-size: 14px; }}
th, td {{ text-align: left; padding: 6px 8px; border-bottom: 1px solid var(--line); vertical-align: top; }}
td a {{ word-break: break-all; }}
.num {{ text-align: right; white-space: nowrap; }}
code {{ font-size: 12px; word-break: break-all; color: var(--muted); }}
.tag {{ background: var(--chip); border-radius: 4px; padding: 1px 6px; font-size: 12px; white-space: nowrap; }}
</style>
</head>
<body>
<h1>{e(title)}</h1>
<p class="lead">OpenWrt builds for {e(settings.get("for", "these devices"))} from
<a href="https://github.com/{e(repo)}">{e(repo)}</a>. {e(settings.get("install", ""))}</p>
{kmods}{"".join(parts)}
</body>
</html>
"""


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    (out / "index.html").write_text(page(releases()))
    print(f"Wrote {out / 'index.html'}")


if __name__ == "__main__":
    main()
