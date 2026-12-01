# Mirada

**A teleprompter for Linux.** Mirada shows your script in a strip at the top edge of the screen, right under the webcam, so you can read while keeping eye contact. The text scrolls while you speak and stops when you pause.

[Español](README.md) · [MIT](LICENSE) license

![Mirada under the webcam](docs/img/hero.png)

![Demo: the text scrolls while you talk and waits when you pause](docs/img/demo.gif)

## Features

- **Notch mode:** a strip centered under the webcam, always on top of other windows.
- **Floating mode:** a window you can move and resize.
- **Voice tracking:** scrolls only while you speak — by volume (default) or offline word recognition (`sherpa-onnx`), never sending audio anywhere.
- **Sections:** lines starting with `#` become sections you can jump to.
- **Remote control** from your phone on the same Wi-Fi (optional, off by default).
- **Language:** Spanish and English interface (configurable in **Settings**).
- Mirror mode, countdown, text color and size, background opacity.

## Install

### .deb or AppImage (recommended)

Download the file from the [latest release](https://github.com/jleiva831/mirada/releases/latest) (once one is published). Both ship their own Python and Qt, so no `pip` is needed. Tested on Debian 12 and 13 and Ubuntu 22.04 and 24.04 (the AppImage should run on any distribution with a recent glibc). `apt` only fetches missing system libraries (e.g. `libxcb-cursor0`), so it needs access to your distribution's package mirrors.

```bash
# Debian 12+ / Ubuntu 22.04+ / Mint / Pop!_OS
sudo apt install ./mirada_VERSION_amd64.deb

# any x86_64 distribution
chmod +x Mirada-VERSION-x86_64.AppImage
./Mirada-VERSION-x86_64.AppImage
```

The `.deb` installs to `/opt/mirada` and provides the `mirada` command; remove it with `sudo apt remove mirada`. The AppImage already contains `xcb-cursor` and PortAudio; voice tracking additionally needs ALSA on the system (`libasound2`, plus `libjack-jackd2-0` on minimal systems), which any regular desktop already has; without FUSE run it with `--appimage-extract-and-run`. To update the AppImage without downloading it all again, use [AppImageUpdate](https://github.com/AppImageCommunity/AppImageUpdate) or [Gear Lever](https://flathub.org/apps/it.mijorus.gearlever) (for versions after 0.4.1). To verify a download: `sha256sum --check --ignore-missing SHA256SUMS`, with the `SHA256SUMS` from the same release. To build them yourself: `bash packaging/build-deb.sh` and `bash packaging/build-appimage.sh` (output in `dist/`, see `packaging/`).

### From source

```bash
git clone https://github.com/jleiva831/mirada.git
cd mirada
bash install.sh
```

The installer puts everything in `~/.local` (no sudo) and adds Mirada to your app menu. You can also run `pipx install git+https://github.com/jleiva831/mirada.git`.

For optional offline word tracking (`sherpa-onnx`), install with the `speech` extra:

```bash
bash install.sh --speech
# or with pip:
pip install 'mirada[speech]'
```

Then open **Settings → Voice mode**, select *By words (offline)*, and download the English or Spanish model directly in Settings (models are stored on demand in `~/.local/share/mirada/models/`).

System libraries: PortAudio (for voice tracking) and `xcb-cursor` (for Qt).

- Debian/Ubuntu: `sudo apt install python3-venv libportaudio2 libxcb-cursor0`
- Fedora: `sudo dnf install portaudio xcb-util-cursor`
- Arch: `sudo pacman -S portaudio xcb-util-cursor`

Uninstall with `bash uninstall.sh`. Add `--purge` to also delete `~/.config/mirada`.

## Usage

Open **Mirada** from the menu or run `mirada`. Write or paste your script, then press **▶ Start prompter** (Ctrl+Enter).

| Key | Action |
|---|---|
| Space | Pause / resume |
| ↑ / ↓ | Faster / slower |
| PgUp / PgDn | Previous / next section |
| 1-9 | Jump to section N |
| Home | Back to the start |
| V | Toggle voice tracking |
| N | Toggle notch / floating mode |
| ← / → | Move the notch to line it up with the camera (Shift: faster) |
| M | Mirror mode |
| + / − | Font size |
| Esc | Close the prompter |

The interface is available in Spanish and English (switch in **Settings → Language**). Additional translations are welcome.

### Screens, camera and panels

In **Settings** you can pick the interface language, which monitor the prompter uses, where your camera is (center, left, right or an exact percentage) and whether the notch goes below a top panel (default) or over it (for auto-hiding panels). The notch width is a percentage of the screen, so it looks right on a 1366 px laptop and on a 4K monitor. Mirada repositions itself when the resolution, panel or monitors change, and redraws less often while paused to save battery.

## Limitations on Linux

- **Wayland:** Mirada runs through XWayland so it can stay pinned on top. Set `MIRADA_WAYLAND=1` to force native Wayland, which may lose always-on-top.
- **Screen sharing:** Linux has no standard way to hide a window from captures. Share a single window instead of the whole screen.
- **Voice:** **By volume** mode (default) detects speech from microphone loudness; in a noisy room, use **Settings → Calibrate with 3 s of silence** or a headset. With the optional `speech` extra and **By words (offline)** mode, Mirada follows your actual spoken words in English or Spanish using local models stored in `~/.local/share/mirada/models/` so background noise and off-script chatter won't advance the script.

## Development

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -e '.[dev]'
ruff check . && pytest
python -m mirada
```

## License

[MIT](LICENSE). Mirada uses [Qt for Python (PySide6)](https://doc.qt.io/qtforpython/), which is licensed under the LGPL-3.0.
