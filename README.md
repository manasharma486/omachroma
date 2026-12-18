# Omachroma for Motion Wallpaper

Pick a video in [Motion Wallpaper](https://github.com/28allday/Motion-Wallpaper-Omarchy). Omachroma samples its frames and builds a matching palette for your Omarchy desktop, terminal, editors and Fastfetch. All processing stays on your machine.

![Omachroma showing the extracted swatches from Evening Tide in Cinematic mode](preview.webp)

## Install

Tested on Omarchy 4.6.1 with Quickshell and Motion Wallpaper 0.4.1. Requires Python 3.11+, FFmpeg with FFprobe, coreutils and wl-clipboard. Fastfetch is optional. No Python packages or API keys are needed.

If you already use Motion Wallpaper, skip the first command.

```sh
omarchy plugin add https://github.com/28allday/Motion-Wallpaper-Omarchy.git --enable
omarchy plugin add https://github.com/manasharma486/omachroma.git --enable
```

Start a video and click the palette icon. **New installs start in preview mode.** Choose **Apply now** for one change or **Apply automatically** to follow new clips. Applying a palette invokes Omarchy’s theme switcher, updates enabled app configurations and saves your previous theme for restoration. Review the **Sync** tab to exclude individual apps before applying.

| White appearance | Color controls | App integration |
| --- | --- | --- |
| ![Pastel theme on a white background](docs/white.webp) | ![Color sliders and HEX overrides](docs/colors.webp) | ![Monitor, schedule and app settings](docs/sync.webp) |

The screenshots show the actual plugin panel in an isolated Quickshell session using an original AI-generated sunset landscape as a demo clip.

## Use the panel

**Appearance** on the Theme tab has three choices. Auto follows the selected style and optional schedule. Dark uses a dark canvas, including pure black with AMOLED. White uses pure white with dark text. Both overrides keep wallpaper-derived accents and persist across clips. Auto restores the original style, schedule and any temporarily suspended text or background pins. Unlock a fixed palette before changing appearance. A forced appearance generates a full palette even with Accent only selected.

- **Theme** shows the current clip and extracted colors. Click a swatch to choose an accent. Right-click to copy HEX or Shift + right-click for RGB. Auto accent returns to automatic selection. Regenerate cycles through ranked swatches. A manually selected accent or a locked color takes precedence.
- **Colors** previews the generated theme and adjusts brightness, saturation, contrast and warmth. Right-click a slider to reset it. Set & lock pins one color. Explicit overrides take precedence over contrast correction.
- **Sync** sets the source monitor, day and night hours, smooth transitions, power saving and component exclusions. The daytime palette uses Light. Night uses your dark style with lower saturation. Primary uses the first active video reported by Motion Wallpaper. Blend combines matching swatches in OKLab. If a selected monitor disconnects, the first available video takes over.
- **Library** saves favorites, recent themes, independent Omarchy themes and portable palette JSON. Enter a name before saving. Import expects the full file path. Loading a palette locks it until you unlock it on Theme. The library retains 30 recent palettes and up to 200 favorites.
- **Save clip profile** associates style, color adjustments, accent, variation and individual locks with the current video path. Update the profile after editing. When using Blend, the first contributing video identifies the profile.

Turn off **Apply automatically** to preview changes, then use **Apply now**. The main switch pauses syncing and leaves the current theme in place. **Restore original** returns to the saved Omarchy theme and turns off sync. Selecting another theme through Omarchy also pauses syncing. Apply now starts again from that theme.

## How synchronization works

Omachroma reads Motion Wallpaper's public status through local shell IPC. The runtime state file triggers refreshes. Rotation checks playback every 2.5 seconds. Dynamic modes check playback state every five seconds. Static mode without rotation or a schedule uses event notifications and no recurring polling. No modifications to Motion Wallpaper are required.

| Mode | Desktop behavior |
| --- | --- |
| Static | Sample up to 16 frames, then apply a full theme when the palette changes. |
| Scene | Check sampled accents every two seconds. Ignore small changes and optionally fade between distinct accents. |
| Live | Interpolate the sampled timeline and check for an accent change every second. |

Scene and Live update only shell accents and active Hyprland borders between full theme changes. They use up to 96 samples. Motion Wallpaper 0.4.1 reports speed and pause state but no playback timestamp, so timing is estimated from the observed clip change. Joining a clip in progress, seeking, or a shell reload can introduce drift. Videos longer than 90 seconds use approximate keyframe seeks. The focused-monitor option follows focus for the shared shell and active border. Hyprland has one global active border.

Choose Adaptive, AMOLED, Dark, Light, Vibrant, Pastel, Monochrome, Accent only or Cinematic. Accent only starts from the saved original palette. App coverage follows Omarchy's native templates and installed integrations. Some apps require a reload. Exclusions preserve the current component config where available. Apps that directly consume the shared palette may change after restarting. Browser integration is off by default. Browser policy and boot splash updates require existing passwordless Omarchy grants. No permissions are installed.

## Fastfetch and resource use

Fastfetch uses the Omarchy system layout with the current palette baked into a local config. The logo and hardware keys use the accent, software and uptime labels use the theme blue and magenta, and the dots show the applied palette. Run `ff` or `fastfetch` again to see changes. Previously printed terminal output stays as it was. There is no per-terminal Omachroma script or background daemon. The integration creates a managed symlink at `~/.config/fastfetch/config.jsonc` only when a personal config is absent. Turning off Fastfetch in Sync, restoring, or switching themes removes only this link.

For the lowest overhead, leave Static selected. A new clip uses low-priority FFmpeg with one decoding thread, one filter thread and one output thread. Cached palettes skip decoding. Dynamic modes precompute accent samples on single-source setups and skip worker launches for small changes. With power saving enabled, dynamic updates pause in the power-saver profile. The runtime status includes cumulative probe and worker counts since the service loaded.

## CLI

The CLI is optional. To put it on your path, run these commands once.

```sh
mkdir -p ~/.local/bin
ln -s "$HOME/.config/omarchy/plugins/madn.omachroma/scripts/omachroma" ~/.local/bin/omachroma
```

The CLI prints JSON. Use a JSON value for booleans, numbers, arrays and color locks.

```sh
omachroma status
omachroma set appearance white
omachroma set appearance dark
omachroma set appearance auto
omachroma set style cinematic
omachroma set sync scene
omachroma set accent '#54bde0'
omachroma set locks '{"background":"#000000"}'
omachroma set accent auto
omachroma set locks '{}'
omachroma profile
omachroma favorite "Blue hour"
omachroma share "Blue hour"
omachroma export "Blue hour"
omachroma restore
```

Use `omachroma --help` for the other commands. `omarchy-shell omachroma status` reports runtime activity and estimated playheads. `omarchy-shell omachroma refresh` requests a synchronization pass.

## Update and removal

Run `omarchy plugin update madn.omachroma` to update.

To uninstall, first click **Restore original** in the panel. Remove the optional CLI link if you created it, then run `omarchy plugin remove madn.omachroma`. This leaves Motion Wallpaper installed and preserves your saved profiles and favorites.

## Files and recovery

| Location | Contents |
| --- | --- |
| ~/.config/omachroma/ | Preferences and clip profiles |
| ~/.config/omarchy/themes/omachroma/ | Managed theme. Export a copy for hand editing. |
| ~/.cache/omachroma/ | Rebuildable swatches, sampled timelines and previews |
| ~/.local/state/omachroma/ | Original theme record, recent palettes and synchronization state |
| ~/.local/share/omachroma/ | Favorites and exported JSON under exports/ |

The original theme stays in its own directory. Omachroma refuses to overwrite an unmanaged or manually edited theme. A failed extraction leaves the last applied theme in place. If the panel cannot start, use `~/.config/omarchy/plugins/madn.omachroma/scripts/omachroma restore`. For manual recovery, disable the plugin and use Omarchy's picker to select the name recorded in `~/.local/state/omachroma/original-theme.json`.

Run `python -B -m unittest discover -s tests` from this directory. Native switching tests use a temporary home and headless Omarchy.

## License

[MIT](LICENSE) · MadN. Motion Wallpaper is a separate project by Gavin Nugent.
