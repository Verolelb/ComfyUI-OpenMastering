# ComfyUI-OpenMastering

[![Ko-fi](https://img.shields.io/badge/Buy%20me%20a%20Ko--fi-orange?logo=kofi&logoColor=white)](https://ko-fi.com/Y1S32DARR7)

If this project helps you, you can support me on Ko-fi: https://ko-fi.com/Y1S32DARR7

An **open-source, 100 % local** replacement for Ozone 12 in ComfyUI: the same
node types as `ComfyUI-Ozone12` (per-module nodes with real controls and
presets, automatic "AI" mastering, analyzer, live level meter, A/B player),
but **no iZotope plugin** is used. All DSP is re-implemented in numpy/scipy
and the mastering assistant runs locally.

## Nodes (category `audio/vst/openmastering`)

| Node | Role |
|---|---|
| `Open Mastering Auto (AI)` | **Local automatic mastering**: analyzes the track, compares it to a target (126 genre profiles or a reference track), then runs the full chain: high-pass → matching EQ → glue compression → stereo width → true-peak limiter toward the target loudness. |
| `Open Mastering Analyzer` | Measures LUFS (ITU-R BS.1770-4), true peak, crest, loudness range, per-octave spectral balance, stereo width. Outputs a JSON profile and a readable report. |
| `Open Mastering EQ` | Zero-phase parametric EQ: high-pass, low shelf, 2 bells, high shelf. 29 presets (Flat, De-Rumble, De-Mud, Warm, Airy, Club, Vocal Clarity, Smile, Pop Polish, Trap Sub, Boom Bap Warm, EDM Club, Trance Air, Rock Classic, Metal Scoop, Death Metal Grind, Black Metal Cold, Djent Tight, Doom Heavy, Acoustic Natural, Lo-Fi Tape, Jazz Smooth, Classical Open, Cinematic Wide, Reggae Roots, Vocal Bright, Broadcast Voice, Bass Boost, Sub Cut…). |
| `Open Mastering Dynamics` | Stereo-linked bus compressor (threshold, ratio, attack, release, makeup, mix). 15 presets (Off, Gentle Glue, Punchy, Broadcast, Pop Glue, Rock Glue, EDM Pump, Trap Punch, Metal Tight, Drum Bus, Parallel Smash, Vocal Level, Podcast Level, Classical Gentle, Ambient Slow). |
| `Open Mastering Limiter` | Brickwall limiter with look-ahead and 4× oversampling true-peak detection (gain, ceiling dBTP, look-ahead, release). 12 presets (Limit -1 dBTP, Safe -2 dBTP, Push +3/+6/+9 dB, CD -0.3 dBTP, Transparent, Streaming, Fast EDM, Rock Punch, Slow Classical, Vinyl Safety -3 dBTP). |
| `Open Mastering Imager` | Mid/side stereo width + optional mono bass. 12 presets (Natural, Narrow, Wide, Wide + Mono Bass, Mono, Bass Mono 100 Hz, Club Wide, Vocal Focus, Retro Narrow, Ambient Ultra Wide, Ear Wide, Mono Bass 150 Hz). |
| `Open Mastering Exciter` | Harmonic exciter (gentle saturation of a high-passed copy). 10 presets (Off, Subtle Air, Bright, Warm Tape, Metal Grit, Vocal Presence, Lo-Fi Crush, Cinematic Shimmer, 808 Bite, Pop Sparkle). |
| `Open Mastering Level Meter` | Peak/RMS meter rendered as an image + live player built into the node. |
| `Open Mastering A/B Compare` | Built-in A/B player: switches between dry and master during playback. |

Each module node has a `preset` menu and a `Preset On` switch:
- `Preset On` = ON → the selected preset replaces the manual settings.
- `Preset On` = OFF → the manual settings apply.

## Automatic mastering ("AI")

`Open Mastering Auto (AI)` reproduces the idea of the Ozone 12 Master
Assistant with open methods, without a proprietary neural network:

1. **Analysis**: integrated loudness LUFS (BS.1770-4), true peak (4×
   oversampling), crest factor, loudness range (3 s windows), long-term
   spectrum per octave band (31.5 Hz → 16 kHz), correlation and stereo width.
2. **Target**: **126 built-in genre profiles**, split into 13 families
   (Core, Pop, Rock, Metal, Electronic, Hip-Hop / R&B, Caribbean / Latin /
   African, Acoustic / Roots, Jazz & Classical, World, Industrial / Dark,
   Screen / Stage, Spoken) — for example Pop, K-Pop, Trap, Drill, Hardstyle,
   Death Metal, Black Metal, Djent, Tech House, Drum & Bass, Ambient, Lo-Fi,
   Reggae, Afrobeats, Amapiano, Salsa, Bossa Nova, Jazz, Classical, Epic
   Trailer, Podcast, ASMR… — or **your own target** created from a reference
   track connected to the `reference` input. The method and sources are in
   [`docs/GENRE-STUDY.md`](docs/GENRE-STUDY.md).
3. **Plan**: EQ curve = target − source difference (clamped to ±5 dB ×
   intensity), compression ratio derived from excess loudness range, side gain
   to match the target width.
4. **Processing**: 24 Hz high-pass, zero-phase matching EQ, compressor,
   imager, then a true-peak limiter driven iteratively to reach the exact
   target loudness.

Node settings: `target` (the genre), `target_lufs` (0 = loudness of the genre
profile; otherwise −14 streaming, −9 loud… to force a value),
`reference_loudness` (copy the loudness of the reference), `ceiling_db`
(−1 dBTP by default), `intensity` (correction strength) and `amount`
(parallel wet/dry mix).

## Genre study

See [`docs/GENRE-STUDY.md`](docs/GENRE-STUDY.md): method, sources, tables of
the 126 profiles (loudness, dynamics, width, tonal balance) and limits.

## Module presets

Each module has a `preset` menu + `Preset On`. In addition to generic presets,
there are genre-voiced presets (Metal Scoop, Trap Sub, EDM Pump, Lo-Fi Tape,
Classical Gentle, Podcast Level, Club Wide, Warm Tape, Fast EDM, Vinyl
Safety…).

Honest limit: Ozone 12 also uses trained neural networks (Stabilizer,
Unlimiter, Master Assistant). Here the equivalent is a deterministic analysis
+ target-matching engine, with no trained model and no proprietary weights.
The result is controlled, reproducible and editable.

## Example workflow

![OpenMastering workflow example](docs/workflow-example.webp)

`workflows/OpenMastering_Auto_Mastering_AB.json`: `LoadAudio` → dry to
`Open Mastering A/B Compare` and `SaveAudio`, wet via `Open Mastering Auto`
(master) → A/B compare, two `Open Mastering Level Meter` + `Preview Image`,
and saving of the master. Pick your audio file in `LoadAudio`.

## Notes

- Dependencies: `numpy`, `scipy`, `pillow`, `torch` (already included in the
  embedded Python of ComfyUI).
- Everything is offline: no account, no license, no network call.
- EQ and analysis work by FFT on the whole track (no latency, no time shift
  for the dry/wet mix).

## License

This project is licensed under the GNU General Public License v3.0. See the
[LICENSE](LICENSE) file for details.

## Support

If you like this project: https://ko-fi.com/Y1S32DARR7
