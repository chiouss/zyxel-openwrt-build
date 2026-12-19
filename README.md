# Zyxel OpenWrt overlay framework

The build framework shared by the Zyxel OpenWrt overlays:

- [zyxel-openwrt](https://github.com/chiouss/zyxel-openwrt): Zyxel access points
- [zyxel-openwrt-nxc2500](https://github.com/chiouss/zyxel-openwrt-nxc2500): the Zyxel NXC2500,
  which publishes its own kernel module repository

The layout follows TIP OpenWiFi's
[wlan-ap](https://github.com/Telecominfraproject/wlan-ap): a pinned OpenWrt
release, a patch series on top, extra package feeds and per-device profiles.
This repository holds the parts every overlay shares; each overlay holds its
patches, devices and feeds and has this repository as a submodule in
`build/`.

## Layout

- `openwrt.yml`: OpenWrt repository and the release tag every overlay builds on
- `profiles/`: the profiles device profiles include, `release` (the
  configuration of the official release images) and `openwrt-feeds` (the
  standard feeds, pinned to the release)
- `build.py`: clones OpenWrt and applies an overlay's patches, regenerates
  them, configures the tree for a profile (`feeds.conf`, feeds, `.config`)
  and builds it
- `scripts/`: the scripts the workflows run
- `actions/`, `.github/workflows/`: what the overlays' workflows call
  (see the comments at the top of each file)
- `default.json`: the Renovate preset of the overlays

## An overlay

```
build/            this repository, as a submodule
build.py          symbolic link to build/build.py
overlay.yml       see below
patches-25.12/    git am series applied on top of the release
profiles/         one profile per device (sets profile, target, subtarget)
feeds/            optional: package feeds of the overlay
keys/             optional: apk keys the images trust
```

`overlay.yml`:

```yaml
# git am series, applied in this order; --update regenerates the first
patch_folders:
  - patches-25.12
# The download page and release notes
title: Zyxel OpenWrt images
for: Zyxel access points
install: Flash a sysupgrade image from OpenWrt, or a factory image from the stock firmware.
# Optional: publish the kernel modules as an apk repository on GitHub Pages,
# signed with the APK_SIGNING_KEY secret, whose public key this is
kmods_key: keys/example.pem
```

`build.py` looks for a profile in the overlay's `profiles/` first, then in
the framework's. It takes the overlay to be the directory above it, or the
one `--overlay` or `$OVERLAY` names. Every option is in `./build.py --help`.

## Image configuration

The `release` profile reproduces the configuration of the official OpenWrt
release images, taken from the release's `config.buildinfo` and
`feeds.buildinfo` (for example
<https://downloads.openwrt.org/releases/25.12.6/targets/mediatek/filogic/>):
the same packages (LuCI over HTTPS, package manager), version settings and
all five feeds. The build also selects all kernel modules, so the kernel gets
the same vermagic as the release and the image installs `kmod-*` and other
packages from the official repositories with `apk`.

Options that only add build outputs (SDK, ImageBuilder, toolchain, SBOM,
all target-specific packages) are disabled to save build time.

Attended sysupgrade and `owut` request images for the device from the
upstream sysupgrade server, which doesn't know these devices, so they are
left out; upgrade by flashing a sysupgrade image from the overlay instead.

## Moving to a newer release

Change `revision` in `openwrt.yml` and run `scripts/openwrt_release.py
sync`, which updates the feed revisions in `profiles/openwrt-feeds.yml` to
the tag's `feeds.conf.default` and the release in `profiles/release.yml`.
Compare `profiles/release.yml` with the release's `config.buildinfo`. Then, in each overlay, move `build/` to that commit,
run `./build.py --rebase`, resolve any conflicts in `openwrt/` and run
`./build.py --update`.

## License

`build.py` is derived from wlan-ap's `setup.py` and `gen_config.py` and
stays under its BSD-3-Clause license (see `LICENSE.wlan-ap`).
