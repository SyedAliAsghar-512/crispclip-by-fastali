<p align="center"><img src="assets/icon.png" width="112" alt="CrispClip icon"></p>

<h1 align="center">CrispClip By FastAli</h1>
<p align="center"><b>Software developed by Syed Ali Asghar</b></p>
<p align="center">Export gameplay for TikTok in full quality: 1080p, up to 60 fps, without the quality drop after upload.</p>
<p align="center"><a href="https://syedaliasghar-512.github.io/crispclip/">Website and downloads</a></p>

---

## What it does

Open a video and CrispClip:

1. **Analyzes it**: resolution, frame rate and frame timing (stutter), bitrate, codec, HDR, sound and real detail.
2. **Explains anything that lowers quality** after upload, with a tip to avoid it.
3. **Exports Max Quality**: 1080p, steady 60 fps (30 fps sources stay 30), two-pass H.264 at 20 Mbps
   (12 Mbps at 30 fps), AAC 192 kbps 48 kHz stereo.
4. **Applies the HD upload patch**, so TikTok plays the uploaded file instead of re-compressing it.
5. **Verifies the result**: same frame count, picture bit-for-bit untouched by the patch, patch present.

Files are saved as `output.mp4`, then `output1.mp4`, `output2.mp4` and so on, so nothing is overwritten.

## Selling (free licensing)

- **3 free exports per computer**, then **Monthly Rs 1,000** (30 days) or **Lifetime Rs 10,000**.
- Buyers pay by bank transfer (NayaPay, Raast, any bank) to the IBAN shown in **Buy License**, then send the order
  from the app. Orders land in your **Google Sheet** and email you.
- **CrispClip Key Maker** (`python -m keymaker`, your computer only) approves an order: it signs a key locked to the
  buyer's Machine ID and the sheet emails it. The app picks it up automatically, or the buyer pastes it.
- Keys are Ed25519-signed and checked **offline**. Monthly keys carry their end date; renewals add 30 days to the
  time left. Cancelled keys are listed in the website's `revoked.json`, which apps check daily when online.
- Cost: nothing. Setup: [server/SETUP.md](server/SETUP.md).

## Analysis checks

| Check | Level | Why it matters |
|---|---|---|
| Resolution below 1080p | Warning | Never upscaled. Stretching adds size, not detail. |
| Uneven frame timing, dropped frames | Warning | Looks like lag. Fixed to a constant frame rate; missing frames can't be restored. |
| Low source bitrate | Warning | Blocks from an earlier squeeze are baked in. |
| HDR video | Warning / Problem | Looks washed out on TikTok. Converted to SDR when FFmpeg supports it. |
| Interlaced video | Warning | Comb lines in motion. Removed automatically. |
| Large output | Warning | Long upload, and the patch needs memory. |
| Already re-encoded by CapCut or the TikTok editor | Note | Each re-encode loses detail. |
| Softer than true 1080p | Note | Upscaled or over-sharpened sources can't gain detail. |
| Under 50 fps | Note | Output stays 30 fps. No fake 60. |
| Viewer bandwidth | Note | TikTok serves the exact file; very slow connections may pause. |
| No sound, mono, low audio quality | Note | Silent track added (the patch needs one) or converted to stereo. |
| Landscape | Note | Black bars in the feed; 9:16 fills the screen. |

## DLSS check and Veyra (Windows)

CrispClip shows each computer's graphics card and its NVIDIA DLSS level (DLSS 5 needs an RTX 50 card).
Two qualities: **Max Quality** (20 Mbps, sharpest) and **Smooth Playback** (1080p 60 fps, 8 Mbps, plays without pausing on normal 4G and Wi-Fi).

Every computer shows the **DLSS 5 Look in Veyra…** button; it works on Windows PCs with an NVIDIA RTX 30-series or
newer card (others see why it's unavailable). It opens the clip in [Veyra](https://github.com/Likely7/Veyra-NRVideo/releases),
a free, open-source third-party app (NVIDIA RTX cards only). CrispClip doesn't bundle Veyra or any NVIDIA files; it
launches Veyra if you've installed it, then watches for the export and loads it automatically. Download Veyra only from
its GitHub Releases page.

## Built for everyone

- **Windows 10/11 (64-bit), Macs with Apple chips and Intel Macs.** FFmpeg is built in, so there's nothing else to install.
- **Uses what's already there.** CrispClip uses its built-in FFmpeg first, then a working FFmpeg already installed on
  the computer (Homebrew, MacPorts, Chocolatey, Scoop, winget or `C:\ffmpeg`). It never downloads or reinstalls tools.
- **Keyboard friendly.** `Ctrl/⌘+O` open, `Ctrl/⌘+Enter` export, `Esc` cancel, `Ctrl/⌘+N` new export, `Tab` moves
  between controls with a visible focus ring. Status icons and rows have screen-reader labels.
- **Updates itself.** Checks for a new version at most once a day (turn it off in the update window). On Windows the
  update installs and reopens CrispClip; on Mac the new disk image opens. Downloads are checked against GitHub's
  SHA-256 before opening. **About → Check for Updates** checks right away.

## Install

Download from the [website](https://syedaliasghar-512.github.io/crispclip/) or the
[Releases page](https://github.com/SyedAliAsghar-512/crispclip/releases/latest).

- **Windows:** run `CrispClip-Windows-Setup.exe`. If "Windows protected your PC" appears, click **More info → Run anyway**.
- **Mac:** open `CrispClip-macOS-Apple-Silicon.dmg` (M1 and newer) or `CrispClip-macOS-Intel.dmg`, and drag the app
  into Applications. If macOS blocks the first launch, open **System Settings → Privacy & Security → Open Anyway**.

These prompts appear because the apps aren't signed with paid Apple/Microsoft developer certificates yet.

## Notes

- Not affiliated with, endorsed by, or connected to TikTok.
- The HD patch changes the file so TikTok skips its own compression, which may break TikTok's Terms of Service.
  TikTok can change upload processing at any time.
- Patched files carry a note from the open-source patcher, and the last 0.1 s of audio is replaced (the method needs it).

## For developers

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-build.txt
python run_crispclip.py              # uses ./bin, or an installed FFmpeg with libx264
python -m pytest -q                  # rules, updater and end-to-end exports of generated clips
```

Build locally:

```bash
python scripts/fetch_ffmpeg.py macos-arm64   # or macos-x64 / windows-x64; skips if ./bin already works
python scripts/make_icons.py                 # only after changing the icon
python -m PyInstaller --noconfirm crispclip.spec
python scripts/smoke_test.py
```

### Releasing

1. Bump `VERSION` in `crispclip/__init__.py`, commit, and push a tag such as `v1.1.0`.
2. In the public [crispclip](https://github.com/SyedAliAsghar-512/crispclip) repo, open **Actions → Release → Run workflow**
   and enter `v1.1.0`. It builds the Windows installer and both macOS apps from this repo and publishes them there,
   where the website and the in-app updater find them. Both repos are public, so no token is needed.

Download file names stay fixed (`CrispClip-Windows-Setup.exe`, `CrispClip-macOS-Apple-Silicon.dmg`,
`CrispClip-macOS-Intel.dmg`), so links like `releases/latest/download/<name>` always point at the newest version.

### Layout

```
crispclip/core/    probing, preset, analysis rules, encoder, HD patch, verification, pipeline, updates, tools
crispclip/ui/      window, animated widgets, theme
crispclip/vendor/  unmodified tiktok-lossless-upload patcher (MIT)
scripts/           FFmpeg download, icons, packaging, smoke test, screenshots
packaging/         Windows installer script, release notes
```

## Credits

Software developed by **Syed Ali Asghar**. Uses FFmpeg (GPL), tiktok-lossless-upload (MIT) and
Qt for Python (LGPL). See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

© 2026 Syed Ali Asghar. All rights reserved.
