<p align="center"><img src="assets/icon.png" width="120" alt="CrispClip icon"></p>

<h1 align="center">CrispClip By FastAli</h1>
<p align="center"><b>Software developed by Syed Ali Asghar</b></p>
<p align="center">Upload gameplay to TikTok in full HD: 1080p, up to 60 fps, without the quality drop.</p>

---

## What it does

Drop in a clip and CrispClip:

1. **Checks it**: resolution, frame rate, frame timing (stutter), bitrate, codec, HDR, sound, and real detail.
2. **Warns you** about anything that will lower quality after upload, and says how to avoid it.
3. **Makes the HD file**: steady 60 fps (or 30), 1080p, two-pass H.264 + AAC 48 kHz stereo.
4. **Applies the HD upload patch**, so TikTok plays your exact file instead of re-compressing it.
5. **Verifies the result**: same frame count, picture bit-for-bit untouched by the patch, patch present.

| Preset | Recipe | Viewers need | Best for |
|---|---|---|---|
| **Max Quality** (default) | 1080p · 60 fps · 20 Mbps (30 fps clips: 12 Mbps) | ~24 Mbps | Sharpest, smoothest. Same as the tested "check 2" upload. |
| **Balanced** | 1080p · 30 fps · 6 Mbps | ~7 Mbps | Viewers on mobile data. Same as "check 3". |

Tested on TikTok (December 2026): uploads made this way came back marked `original`, at 1080p 60 fps,
with TikTok serving the exact uploaded file.

## Warnings it shows

| Check | Level | Why it matters |
|---|---|---|
| Resolution below 1080p | Warning | Never upscaled. Stretching adds size, not detail. |
| Uneven frame timing / dropped frames | Warning | Looks like lag. Fixed to a steady frame rate; missing frames can't be restored. |
| Low source bitrate | Warning | Blocks from an earlier squeeze are baked in. |
| HDR video | Warning / Problem | Looks washed out on TikTok. Converted to SDR when possible. |
| Interlaced video | Warning | Comb lines in motion. Removed automatically. |
| High viewer bandwidth | Warning | TikTok makes no smaller copies of a patched file. Slow connections buffer. |
| Large output | Warning | Long upload, and the patch needs memory. |
| Already re-encoded by CapCut/TikTok editor | Note | Each re-encode loses detail. |
| Softer than true 1080p | Note | Upscaled or over-sharpened sources can't gain detail. |
| Under 50 fps | Note | Output stays 30 fps; no fake 60. |
| No sound / mono / low audio quality | Note | Silent track added (needed for the patch) or converted to stereo. |
| Landscape | Note | Black bars in the feed; 9:16 fills the screen. |

After processing, it lists the upload steps that keep quality (upload from a computer in TikTok Studio,
don't re-save the file, don't add TikTok sounds or filters, send files without messaging apps)
and the risks below.

## Install

Download the latest build from the **Releases** page (or the **Actions** tab → latest run → Artifacts).

- **Windows 10/11:** run `CrispClip-By-FastAli-…-Windows-Setup.exe`. If "Windows protected your PC" appears,
  click **More info → Run anyway**. A portable ZIP is also provided.
- **Mac (Apple chip or Intel):** open the matching `.dmg` and drag the app into Applications. On first open,
  if macOS blocks it, open **System Settings → Privacy & Security** and click **Open Anyway**.

These warnings appear because the apps aren't signed with paid Apple/Microsoft developer certificates.
FFmpeg is included; nothing else to install.

## Risks: please read

- Not affiliated with, endorsed by, or connected to TikTok.
- The HD patch changes the file so TikTok skips its own compression. This may break TikTok's Terms of
  Service. Test on a second account first. You use it at your own risk.
- TikTok can change its upload processing at any time, and the patch may stop working.
- Patched files carry a note from the open-source patcher ("Patched by tiktok-lossless-upload").
- The last 0.1 s of audio is replaced. The patch method needs this.

## For developers

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-build.txt
python run_crispclip.py              # needs ffmpeg/ffprobe on PATH or in ./bin
python -m pytest -q                  # rule tests + end-to-end tests on generated clips
```

Build locally:

```bash
python scripts/fetch_ffmpeg.py macos-arm64   # or macos-x64 / windows-x64
python scripts/make_icons.py                 # only after changing the icon
python -m PyInstaller --noconfirm crispclip.spec
python scripts/smoke_test.py
```

GitHub Actions (`.github/workflows/build.yml`) builds the Windows installer and both macOS apps.
Run it from the Actions tab, or push a tag such as `v1.0.0` to publish a Release.

### Layout

```
crispclip/core/    media probing, presets, warning rules, encoder, HD patch, verification, pipeline
crispclip/ui/      Qt window, widgets, theme
crispclip/vendor/  unmodified tiktok-lossless-upload patcher (MIT)
scripts/           FFmpeg download, icon, packaging, smoke test, screenshot tools
packaging/         Windows installer script, release notes
```

## Credits

Software developed by **Syed Ali Asghar**. Uses FFmpeg (GPL), tiktok-lossless-upload (MIT) and
Qt for Python (LGPL). See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

© 2026 Syed Ali Asghar. All rights reserved.
