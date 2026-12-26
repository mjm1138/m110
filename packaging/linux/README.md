# Linux packaging (AppImage)

Builds a single-file, double-click **M110-`<version>`-`<arch>`.AppImage** — the best
fit for a mixed-distro audience (no install, no root). BETA §1 "close second" after
macOS.

## TL;DR (on a Linux host)

```bash
pip install -e ".[build]"
# one-time: get appimagetool (see below)
./packaging/linux/build_appimage.sh
chmod +x dist/M110-*.AppImage && ./dist/M110-*.AppImage
```

## Pieces

| File | Role |
|---|---|
| `M110.spec` | PyInstaller **onedir** spec → `dist/M110/` (bundled Python/Qt). Reuses the shared entry shim + astropy hook in `packaging/common/`. |
| `m110.desktop` | Desktop entry (name, icon, categories) the AppImage embeds. |
| `build_appimage.sh` | onedir build → assemble `AppDir` (AppRun + .desktop + icon) → `appimagetool`. |

## Prerequisites

- **Build on Linux** — PyInstaller is not a cross-compiler. Build on the **oldest
  glibc** you want to support (Ubuntu 22.04 LTS on x86_64, **24.04 on Arm64**, see below); the resulting
  AppImage then runs on that distro *and newer* ones, but not older.
- **appimagetool**, once (the script won't auto-download it):
  ```bash
  wget -O ~/.local/bin/appimagetool \
    https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-$(uname -m).AppImage
  chmod +x ~/.local/bin/appimagetool
  ```
  Or pass `APPIMAGETOOL=/path/to/appimagetool` to the build script.
- **Runtime:** AppImages need **libfuse2** on the *user's* machine (many modern
  distros ship only fuse3). If missing, users can run
  `./M110-*.AppImage --appimage-extract-and-run`. Document this on the download page.

## Notes & gotchas

- **Qt platform plugins.** PyInstaller bundles PySide6's Qt, including the `xcb`
  (X11) and `wayland` platform plugins. Most desktops "just work"; if the app fails
  to start with a *"could not load the Qt platform plugin"* error, the host is
  missing a base library the bundled plugin links against (commonly
  `libxcb-cursor0` on newer distros). Note it on the download page rather than
  bloating the AppImage.
- **Test on x86_64 + a desktop session**, X11 *and* Wayland (BETA §2). The Pi-5
  smoke pass proved the code is Linux-clean, but the *packaged* AppImage on a
  mainstream x86_64 distro is the real acceptance test.
- **Architecture.** The AppImage is named for `uname -m` (`x86_64` on a PC,
  `aarch64` on Arm64). Releases ship both. **Arm64 needs glibc 2.39** (Ubuntu
  24.04, Raspberry Pi OS 13 "trixie", Debian 13 or newer): PySide6's Arm64 wheels
  have required it since 6.8.1. Building on an older host doesn't fail, it
  silently picks PySide6 6.8.0, so don't lower that runner.
- **First launch** writes the data store to `~/Documents/M110` (or `$M110_DATA_ROOT`),
  same as every platform.

## CI

Built automatically by `.github/workflows/release.yml` on a version tag
(`ubuntu-22.04` for x86_64, `ubuntu-24.04-arm` for Arm64), started once headless on
each, and attached to the GitHub Release — no local Linux host needed to *produce*
the artifacts. Use a local build for the §2 interactive
acceptance test (X11 + Wayland).
