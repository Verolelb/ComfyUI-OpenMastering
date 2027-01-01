"""OpenMastering DSP engine — pure numpy/scipy, no proprietary plugins.

All processors work on float audio shaped [channels, samples] at any sample
rate. EQ is applied zero-phase in the frequency domain, dynamics use a
block-based peak detector, the limiter is a look-ahead true-peak brickwall
limiter, and loudness follows ITU-R BS.1770-4 (integrated LUFS).

No iZotope code, presets or model weights are used: every algorithm here is
an independent open-source implementation of published DSP methods.
"""

from __future__ import annotations

import math

import numpy as np
from scipy import ndimage, signal
from scipy.interpolate import PchipInterpolator

# ---------------------------------------------------------------------------
# Constants / targets
# ---------------------------------------------------------------------------

BAND_CENTERS = [31.5, 63, 125, 250, 500, 1000, 2000, 4000, 8000, 16000]

# Genre targets — the "Open Mastering genre study" (see docs/ETUDE-GENRES.md).
#
# Each target holds:
#   family        : broad family (used only for grouping/documentation)
#   bands         : long-term octave-band balance in dB relative to the 1 kHz
#                   band, for 31.5 63 125 250 500 1k 2k 4k 8k 16k Hz
#   lufs          : integrated loudness target in LUFS
#   width         : stereo width, side/mid RMS ratio (0 = mono)
#   dynamic_range : loudness range target in LU (short-term 10th..90th pct)
#
# Method (documented in docs/ETUDE-GENRES.md): loudness anchors come from a
# published analysis of 314,876 commercial tracks (Freshly Baked Studios,
# "Average LUFS by genre"), moderated toward streaming delivery where the
# measured median is a loudness-war artefact. Tonal balance, width and
# dynamic range are "voicing" values derived from mastering practice and
# genre instrumentation (per-genre measured tables do not exist publicly).
# Nothing here is copied from iZotope presets.
GENRE_TARGETS: dict[str, dict] = {
    # ---- Core -------------------------------------------------------------
    "Universal / Balanced": {"family": "Core", "bands": [4.0, 7.0, 6.0, 4.0, 2.0, 0.0, -1.0, -3.0, -4.0, -6.0], "lufs": -14.0, "width": 0.45, "dynamic_range": 6.0},
    # ---- Pop --------------------------------------------------------------
    "Pop": {"family": "Pop", "bands": [6.0, 8.0, 7.0, 4.0, 1.0, 0.0, -1.5, -3.5, -4.0, -5.5], "lufs": -9.5, "width": 0.50, "dynamic_range": 5.0},
    "Pop Ballad": {"family": "Pop", "bands": [4.0, 6.0, 5.0, 3.0, 1.0, 0.0, -1.5, -3.0, -4.5, -6.5], "lufs": -11.5, "width": 0.45, "dynamic_range": 7.0},
    "Dance-Pop": {"family": "Pop", "bands": [7.0, 9.0, 7.0, 3.5, 1.0, 0.0, -1.0, -3.2, -4.0, -5.0], "lufs": -9.0, "width": 0.55, "dynamic_range": 4.5},
    "Synth-Pop": {"family": "Pop", "bands": [6.0, 8.0, 7.0, 4.0, 1.5, 0.0, -1.5, -3.5, -4.0, -5.5], "lufs": -9.5, "width": 0.58, "dynamic_range": 5.0},
    "K-Pop": {"family": "Pop", "bands": [7.0, 9.0, 7.0, 3.5, 1.0, 0.0, -1.2, -3.2, -3.8, -5.0], "lufs": -8.8, "width": 0.56, "dynamic_range": 4.5},
    "J-Pop / Anime Pop": {"family": "Pop", "bands": [6.0, 8.0, 7.0, 3.5, 1.0, 0.0, -1.3, -3.3, -4.0, -5.5], "lufs": -9.0, "width": 0.52, "dynamic_range": 4.5},
    "Hyperpop": {"family": "Pop", "bands": [7.0, 9.0, 6.0, 2.0, 0.5, 0.0, -1.0, -2.5, -3.0, -4.0], "lufs": -8.5, "width": 0.70, "dynamic_range": 3.5},
    "Latin Pop": {"family": "Pop", "bands": [6.0, 8.0, 7.0, 4.0, 1.5, 0.0, -1.5, -3.5, -4.5, -6.0], "lufs": -9.2, "width": 0.48, "dynamic_range": 5.0},
    "Reggaeton": {"family": "Pop", "bands": [7.0, 9.5, 8.0, 4.0, 1.0, 0.0, -1.5, -3.5, -5.0, -7.0], "lufs": -9.0, "width": 0.48, "dynamic_range": 5.0},
    "Afrobeats": {"family": "Pop", "bands": [7.0, 9.5, 8.0, 4.0, 1.0, 0.0, -1.5, -3.5, -4.5, -6.5], "lufs": -9.4, "width": 0.50, "dynamic_range": 5.0},
    "Bollywood / Indian Pop": {"family": "Pop", "bands": [6.0, 8.0, 7.0, 4.0, 1.0, 0.0, -1.5, -3.0, -4.0, -5.5], "lufs": -9.5, "width": 0.50, "dynamic_range": 5.0},
    "Arabic Pop": {"family": "Pop", "bands": [6.0, 8.5, 7.5, 4.5, 1.5, 0.0, -1.5, -3.5, -4.5, -6.0], "lufs": -9.8, "width": 0.48, "dynamic_range": 5.5},
    "Chanson / Variete": {"family": "Pop", "bands": [3.0, 5.0, 4.0, 3.0, 2.0, 0.0, -1.5, -3.5, -5.0, -7.0], "lufs": -12.0, "width": 0.42, "dynamic_range": 7.5},
    # ---- Rock -------------------------------------------------------------
    "Rock": {"family": "Rock", "bands": [4.0, 6.0, 5.0, 4.0, 2.0, 0.0, -2.0, -3.5, -5.0, -8.0], "lufs": -9.2, "width": 0.55, "dynamic_range": 6.0},
    "Classic Rock": {"family": "Rock", "bands": [4.0, 6.0, 5.0, 3.5, 2.0, 0.0, -1.5, -3.0, -4.5, -7.0], "lufs": -10.5, "width": 0.52, "dynamic_range": 7.0},
    "Hard Rock": {"family": "Rock", "bands": [5.0, 7.0, 6.0, 4.0, 1.5, 0.0, -1.5, -3.0, -4.0, -6.0], "lufs": -8.9, "width": 0.54, "dynamic_range": 5.5},
    "Indie Rock": {"family": "Rock", "bands": [4.0, 6.0, 5.0, 4.0, 2.0, 0.0, -1.5, -3.5, -5.0, -7.5], "lufs": -9.6, "width": 0.52, "dynamic_range": 6.5},
    "Alternative": {"family": "Rock", "bands": [5.0, 7.0, 6.0, 4.0, 1.5, 0.0, -1.5, -3.5, -4.5, -7.0], "lufs": -9.2, "width": 0.55, "dynamic_range": 5.5},
    "Punk / Pop-Punk": {"family": "Rock", "bands": [5.0, 7.0, 6.0, 4.0, 1.5, 0.0, -1.5, -3.0, -4.0, -6.5], "lufs": -8.5, "width": 0.52, "dynamic_range": 4.5},
    "Emo / Post-Hardcore": {"family": "Rock", "bands": [5.0, 7.0, 6.0, 4.0, 1.5, 0.0, -1.5, -3.0, -4.5, -7.0], "lufs": -8.5, "width": 0.55, "dynamic_range": 4.5},
    "Garage Rock": {"family": "Rock", "bands": [3.0, 5.0, 5.0, 4.0, 2.5, 0.0, -2.0, -3.5, -6.0, -9.0], "lufs": -9.5, "width": 0.48, "dynamic_range": 6.0},
    "Blues Rock": {"family": "Rock", "bands": [3.0, 5.0, 4.0, 3.5, 2.0, 0.0, -1.5, -3.0, -4.5, -7.0], "lufs": -10.0, "width": 0.48, "dynamic_range": 7.0},
    "Psychedelic / Prog Rock": {"family": "Rock", "bands": [4.0, 6.0, 5.0, 3.5, 1.5, 0.0, -1.5, -3.0, -4.5, -7.0], "lufs": -10.0, "width": 0.60, "dynamic_range": 7.5},
    "Post-Rock": {"family": "Rock", "bands": [4.0, 6.0, 5.0, 3.0, 1.5, 0.0, -1.5, -3.0, -4.0, -6.0], "lufs": -11.5, "width": 0.58, "dynamic_range": 10.0},
    "Shoegaze / Dream Pop": {"family": "Rock", "bands": [4.0, 6.0, 4.0, 2.0, 1.0, 0.0, -2.0, -4.0, -5.5, -8.0], "lufs": -10.0, "width": 0.68, "dynamic_range": 6.5},
    "Surf Rock": {"family": "Rock", "bands": [2.0, 4.0, 4.0, 3.5, 2.5, 0.0, -2.0, -3.5, -6.0, -9.0], "lufs": -11.0, "width": 0.45, "dynamic_range": 7.0},
    # ---- Metal ------------------------------------------------------------
    "Metal": {"family": "Metal", "bands": [5.0, 7.0, 6.0, 4.0, 1.0, 0.0, -2.0, -3.5, -5.0, -7.5], "lufs": -8.4, "width": 0.52, "dynamic_range": 4.5},
    "Heavy Metal": {"family": "Metal", "bands": [5.0, 7.0, 6.0, 4.0, 1.5, 0.0, -1.5, -3.0, -4.5, -6.5], "lufs": -8.4, "width": 0.50, "dynamic_range": 4.5},
    "Thrash Metal": {"family": "Metal", "bands": [5.0, 7.0, 6.0, 3.5, 1.0, 0.0, -2.0, -3.5, -4.5, -7.0], "lufs": -8.0, "width": 0.48, "dynamic_range": 4.0},
    "Death Metal": {"family": "Metal", "bands": [6.0, 8.0, 6.0, 2.5, 0.0, 0.0, -2.5, -4.0, -5.0, -7.5], "lufs": -7.8, "width": 0.45, "dynamic_range": 3.5},
    "Black Metal": {"family": "Metal", "bands": [-1.0, 1.0, 2.0, 2.0, 1.0, 0.0, -2.0, -5.0, -7.0, -11.0], "lufs": -9.0, "width": 0.50, "dynamic_range": 4.5},
    "Doom / Sludge": {"family": "Metal", "bands": [7.0, 9.0, 8.0, 5.0, 2.0, 0.0, -2.0, -4.5, -6.5, -9.0], "lufs": -9.0, "width": 0.45, "dynamic_range": 6.0},
    "Metalcore / Deathcore": {"family": "Metal", "bands": [6.0, 8.0, 6.0, 3.0, 0.5, 0.0, -2.0, -3.5, -4.5, -7.0], "lufs": -8.0, "width": 0.48, "dynamic_range": 3.5},
    "Prog Metal / Djent": {"family": "Metal", "bands": [6.0, 8.0, 6.0, 3.0, 1.0, 0.0, -2.0, -2.5, -3.5, -6.5], "lufs": -8.5, "width": 0.52, "dynamic_range": 4.0},
    "Nu Metal": {"family": "Metal", "bands": [6.0, 8.0, 6.0, 3.5, 1.0, 0.0, -2.0, -3.5, -5.0, -7.5], "lufs": -8.6, "width": 0.48, "dynamic_range": 4.5},
    "Power / Symphonic Metal": {"family": "Metal", "bands": [4.0, 6.0, 5.0, 3.5, 1.5, 0.0, -1.5, -3.0, -4.0, -6.0], "lufs": -8.6, "width": 0.58, "dynamic_range": 5.0},
    # ---- Electronic -------------------------------------------------------
    "EDM": {"family": "Electronic", "bands": [8.0, 10.0, 8.0, 4.0, 1.0, 0.0, -1.0, -3.5, -4.0, -5.0], "lufs": -8.7, "width": 0.55, "dynamic_range": 4.0},
    "House": {"family": "Electronic", "bands": [7.0, 9.0, 8.0, 4.0, 1.0, 0.0, -1.5, -3.5, -4.5, -6.0], "lufs": -9.1, "width": 0.58, "dynamic_range": 5.0},
    "Tech House": {"family": "Electronic", "bands": [7.0, 9.0, 8.0, 4.0, 1.0, 0.0, -1.5, -3.2, -4.0, -5.5], "lufs": -9.0, "width": 0.55, "dynamic_range": 4.5},
    "Deep House": {"family": "Electronic", "bands": [7.0, 9.0, 8.0, 4.0, 1.5, 0.0, -1.5, -4.0, -5.0, -7.0], "lufs": -9.5, "width": 0.55, "dynamic_range": 6.0},
    "Progressive House": {"family": "Electronic", "bands": [7.0, 9.0, 8.0, 4.0, 1.0, 0.0, -1.0, -3.5, -4.0, -5.5], "lufs": -9.0, "width": 0.62, "dynamic_range": 5.5},
    "Big Room": {"family": "Electronic", "bands": [8.0, 10.0, 8.0, 3.5, 0.5, 0.0, -1.0, -3.0, -3.5, -4.5], "lufs": -8.5, "width": 0.64, "dynamic_range": 3.5},
    "Trance": {"family": "Electronic", "bands": [7.0, 9.0, 7.5, 3.5, 1.0, 0.0, -1.0, -3.0, -3.5, -5.0], "lufs": -9.0, "width": 0.64, "dynamic_range": 5.0},
    "Psytrance": {"family": "Electronic", "bands": [8.0, 10.0, 8.0, 3.0, 1.0, 0.0, -1.0, -2.5, -3.0, -4.5], "lufs": -8.5, "width": 0.62, "dynamic_range": 4.0},
    "Hardstyle": {"family": "Electronic", "bands": [8.0, 10.0, 8.0, 3.0, 0.5, 0.0, -1.0, -2.5, -3.5, -5.0], "lufs": -8.0, "width": 0.55, "dynamic_range": 3.0},
    "Hardcore / Gabber": {"family": "Electronic", "bands": [8.0, 10.0, 7.0, 2.0, 0.0, 0.0, -1.5, -2.5, -4.0, -6.0], "lufs": -7.5, "width": 0.48, "dynamic_range": 2.5},
    "Techno": {"family": "Electronic", "bands": [8.0, 10.0, 8.0, 4.0, 1.0, 0.0, -1.5, -3.0, -4.0, -5.5], "lufs": -8.8, "width": 0.52, "dynamic_range": 4.0},
    "Minimal Techno": {"family": "Electronic", "bands": [7.0, 9.0, 8.0, 4.5, 2.0, 0.0, -2.0, -3.5, -5.0, -7.0], "lufs": -9.4, "width": 0.48, "dynamic_range": 5.0},
    "Acid Techno": {"family": "Electronic", "bands": [7.0, 9.0, 7.5, 3.5, 1.0, 0.0, -1.0, -3.0, -4.0, -6.0], "lufs": -8.8, "width": 0.50, "dynamic_range": 4.0},
    "Electro": {"family": "Electronic", "bands": [7.0, 9.0, 8.0, 4.0, 1.0, 0.0, -1.5, -3.5, -4.5, -6.0], "lufs": -9.0, "width": 0.55, "dynamic_range": 4.5},
    "Drum & Bass": {"family": "Electronic", "bands": [8.0, 10.0, 8.5, 4.0, 0.5, 0.0, -1.5, -3.0, -3.5, -5.5], "lufs": -8.8, "width": 0.56, "dynamic_range": 4.0},
    "Jungle": {"family": "Electronic", "bands": [8.0, 10.0, 8.0, 4.0, 1.0, 0.0, -1.5, -3.5, -4.5, -7.0], "lufs": -9.2, "width": 0.52, "dynamic_range": 4.5},
    "Dubstep": {"family": "Electronic", "bands": [8.0, 10.0, 8.5, 4.0, 0.5, 0.0, -1.5, -3.0, -3.5, -5.5], "lufs": -8.8, "width": 0.58, "dynamic_range": 3.5},
    "Riddim": {"family": "Electronic", "bands": [8.0, 10.0, 8.5, 3.5, 0.0, 0.0, -2.0, -3.5, -4.0, -6.0], "lufs": -8.5, "width": 0.52, "dynamic_range": 3.0},
    "Future Bass": {"family": "Electronic", "bands": [7.0, 9.0, 7.0, 3.5, 1.0, 0.0, -1.5, -2.5, -3.0, -4.5], "lufs": -9.0, "width": 0.68, "dynamic_range": 4.0},
    "UK Garage / 2-Step": {"family": "Electronic", "bands": [7.0, 9.0, 7.5, 4.0, 1.0, 0.0, -1.5, -3.5, -4.5, -6.5], "lufs": -9.5, "width": 0.55, "dynamic_range": 5.0},
    "Jersey Club / Footwork": {"family": "Electronic", "bands": [7.0, 9.0, 8.0, 4.0, 1.0, 0.0, -1.5, -3.0, -4.0, -6.0], "lufs": -8.8, "width": 0.52, "dynamic_range": 3.5},
    "Breakcore": {"family": "Electronic", "bands": [6.0, 8.0, 6.0, 3.0, 1.5, 0.0, -1.5, -2.5, -3.5, -5.5], "lufs": -8.0, "width": 0.58, "dynamic_range": 2.5},
    "Synthwave / Retrowave": {"family": "Electronic", "bands": [5.0, 7.0, 6.0, 3.5, 1.5, 0.0, -1.5, -3.5, -4.5, -6.5], "lufs": -10.0, "width": 0.60, "dynamic_range": 6.0},
    "Vaporwave": {"family": "Electronic", "bands": [4.0, 6.0, 5.0, 3.5, 2.0, 0.0, -2.0, -4.5, -6.5, -10.0], "lufs": -11.5, "width": 0.55, "dynamic_range": 7.0},
    "Lo-Fi": {"family": "Electronic", "bands": [5.0, 7.0, 6.0, 4.0, 2.0, 0.0, -2.0, -5.0, -8.0, -14.0], "lufs": -12.5, "width": 0.40, "dynamic_range": 6.0},
    "Downtempo / Chillout": {"family": "Electronic", "bands": [5.0, 7.0, 6.0, 4.0, 2.0, 0.0, -1.5, -3.5, -5.0, -8.0], "lufs": -11.5, "width": 0.55, "dynamic_range": 7.0},
    "Trip-Hop": {"family": "Electronic", "bands": [6.0, 8.0, 7.0, 4.5, 1.5, 0.0, -2.0, -4.0, -5.5, -9.0], "lufs": -10.5, "width": 0.52, "dynamic_range": 6.5},
    "Ambient": {"family": "Electronic", "bands": [2.0, 4.0, 4.0, 3.0, 2.0, 0.0, -2.0, -5.0, -8.0, -12.0], "lufs": -14.8, "width": 0.62, "dynamic_range": 9.0},
    "Drone": {"family": "Electronic", "bands": [1.0, 3.0, 3.0, 3.0, 2.0, 0.0, -2.0, -5.0, -9.0, -13.0], "lufs": -16.0, "width": 0.58, "dynamic_range": 10.0},
    "IDM / Glitch": {"family": "Electronic", "bands": [4.0, 6.0, 5.0, 3.0, 1.5, 0.0, -2.0, -4.0, -5.5, -8.0], "lufs": -11.0, "width": 0.60, "dynamic_range": 7.0},
    "Chiptune / 8-bit": {"family": "Electronic", "bands": [3.0, 5.0, 5.0, 3.0, 2.0, 0.0, -1.5, -4.5, -9.0, -16.0], "lufs": -10.5, "width": 0.42, "dynamic_range": 6.0},
    # ---- Hip-Hop / R&B ---------------------------------------------------
    "Hip-Hop": {"family": "Hip-Hop / R&B", "bands": [8.0, 10.0, 9.0, 5.0, 1.0, 0.0, -2.0, -4.0, -5.5, -8.0], "lufs": -9.7, "width": 0.40, "dynamic_range": 5.0},
    "Boom Bap": {"family": "Hip-Hop / R&B", "bands": [6.0, 8.0, 7.0, 4.5, 1.5, 0.0, -2.0, -4.5, -6.5, -10.0], "lufs": -10.5, "width": 0.38, "dynamic_range": 6.5},
    "Trap": {"family": "Hip-Hop / R&B", "bands": [8.0, 10.0, 9.0, 4.5, 0.5, 0.0, -2.0, -3.5, -4.5, -6.5], "lufs": -8.8, "width": 0.50, "dynamic_range": 4.0},
    "Drill": {"family": "Hip-Hop / R&B", "bands": [8.0, 10.0, 8.5, 4.0, 0.5, 0.0, -2.0, -4.0, -5.0, -7.5], "lufs": -9.0, "width": 0.45, "dynamic_range": 4.5},
    "Phonk": {"family": "Hip-Hop / R&B", "bands": [8.0, 10.0, 9.0, 4.5, 0.5, 0.0, -2.0, -4.0, -5.5, -8.0], "lufs": -8.5, "width": 0.45, "dynamic_range": 3.5},
    "Grime": {"family": "Hip-Hop / R&B", "bands": [7.0, 9.0, 8.0, 4.0, 0.5, 0.0, -1.5, -3.0, -4.0, -6.0], "lufs": -9.0, "width": 0.48, "dynamic_range": 4.0},
    "R&B / Soul": {"family": "Hip-Hop / R&B", "bands": [6.0, 8.0, 7.0, 4.5, 1.5, 0.0, -1.5, -3.5, -4.5, -6.5], "lufs": -9.6, "width": 0.48, "dynamic_range": 5.5},
    "Neo-Soul": {"family": "Hip-Hop / R&B", "bands": [5.0, 7.0, 6.0, 4.5, 2.0, 0.0, -1.5, -3.5, -5.0, -7.5], "lufs": -10.5, "width": 0.46, "dynamic_range": 6.5},
    "Funk": {"family": "Hip-Hop / R&B", "bands": [5.0, 7.0, 6.0, 4.0, 2.0, 0.0, -1.5, -3.5, -4.5, -7.0], "lufs": -10.0, "width": 0.48, "dynamic_range": 6.0},
    "Disco": {"family": "Hip-Hop / R&B", "bands": [6.0, 8.0, 7.0, 4.0, 1.5, 0.0, -1.5, -3.0, -4.0, -6.0], "lufs": -9.8, "width": 0.56, "dynamic_range": 5.5},
    "Motown / Vintage Soul": {"family": "Hip-Hop / R&B", "bands": [3.0, 5.0, 5.0, 4.0, 2.5, 0.0, -2.0, -4.0, -6.0, -10.0], "lufs": -11.0, "width": 0.45, "dynamic_range": 7.5},
    "Gospel": {"family": "Hip-Hop / R&B", "bands": [5.0, 7.0, 6.0, 4.0, 2.0, 0.0, -1.5, -2.5, -3.5, -6.0], "lufs": -9.9, "width": 0.50, "dynamic_range": 5.5},
    # ---- Caribbean / Latin / African -------------------------------------
    "Reggae": {"family": "Caribbean / Latin / African", "bands": [7.0, 9.0, 8.0, 4.5, 1.0, 0.0, -2.0, -4.0, -5.5, -8.0], "lufs": -10.1, "width": 0.48, "dynamic_range": 6.0},
    "Dancehall": {"family": "Caribbean / Latin / African", "bands": [7.0, 9.0, 8.0, 4.0, 1.0, 0.0, -2.0, -3.5, -5.0, -7.0], "lufs": -9.6, "width": 0.50, "dynamic_range": 5.0},
    "Dub": {"family": "Caribbean / Latin / African", "bands": [8.0, 10.0, 9.0, 5.0, 1.5, 0.0, -2.0, -4.5, -6.5, -10.0], "lufs": -10.8, "width": 0.60, "dynamic_range": 7.0},
    "Ska": {"family": "Caribbean / Latin / African", "bands": [3.0, 5.0, 5.0, 4.0, 2.5, 0.0, -1.5, -3.0, -4.5, -7.0], "lufs": -10.0, "width": 0.48, "dynamic_range": 6.0},
    "Salsa / Afro-Cuban": {"family": "Caribbean / Latin / African", "bands": [5.0, 7.0, 6.0, 4.0, 2.0, 0.0, -1.5, -3.0, -4.0, -6.5], "lufs": -10.0, "width": 0.48, "dynamic_range": 6.5},
    "Cumbia": {"family": "Caribbean / Latin / African", "bands": [6.0, 8.0, 7.0, 4.0, 2.0, 0.0, -1.5, -3.5, -5.0, -8.0], "lufs": -10.0, "width": 0.45, "dynamic_range": 6.0},
    "Bachata / Merengue": {"family": "Caribbean / Latin / African", "bands": [6.0, 8.0, 7.0, 4.0, 1.5, 0.0, -1.5, -3.5, -5.0, -7.5], "lufs": -9.8, "width": 0.45, "dynamic_range": 5.5},
    "Zouk / Kompa": {"family": "Caribbean / Latin / African", "bands": [6.0, 8.0, 7.0, 4.0, 1.5, 0.0, -1.5, -3.5, -4.5, -6.5], "lufs": -9.5, "width": 0.48, "dynamic_range": 5.5},
    "Amapiano": {"family": "Caribbean / Latin / African", "bands": [7.0, 9.0, 8.0, 4.0, 1.5, 0.0, -1.5, -3.5, -5.0, -7.5], "lufs": -9.3, "width": 0.50, "dynamic_range": 5.5},
    "Kuduro / Coupe-Decale": {"family": "Caribbean / Latin / African", "bands": [7.0, 9.0, 8.0, 4.0, 1.0, 0.0, -1.5, -3.5, -5.0, -7.5], "lufs": -9.3, "width": 0.48, "dynamic_range": 4.5},
    "Highlife / Classic Afrobeat": {"family": "Caribbean / Latin / African", "bands": [4.0, 6.0, 5.0, 4.0, 2.0, 0.0, -1.5, -3.0, -4.5, -7.0], "lufs": -10.5, "width": 0.50, "dynamic_range": 6.5},
    # ---- Acoustic / Roots -------------------------------------------------
    "Acoustic / Folk": {"family": "Acoustic / Roots", "bands": [0.0, 2.0, 3.0, 3.0, 2.0, 0.0, -1.5, -3.0, -5.0, -8.0], "lufs": -11.5, "width": 0.35, "dynamic_range": 8.0},
    "Singer-Songwriter": {"family": "Acoustic / Roots", "bands": [1.0, 3.0, 4.0, 3.5, 2.0, 0.0, -1.5, -3.0, -4.5, -7.0], "lufs": -10.6, "width": 0.38, "dynamic_range": 7.5},
    "Country": {"family": "Acoustic / Roots", "bands": [4.0, 6.0, 5.0, 4.0, 2.0, 0.0, -1.5, -3.0, -4.0, -6.5], "lufs": -9.6, "width": 0.48, "dynamic_range": 6.0},
    "Bluegrass": {"family": "Acoustic / Roots", "bands": [1.0, 3.0, 4.0, 3.5, 2.0, 0.0, -1.5, -3.0, -4.5, -7.0], "lufs": -11.0, "width": 0.45, "dynamic_range": 7.0},
    "Blues": {"family": "Acoustic / Roots", "bands": [3.0, 5.0, 4.0, 4.0, 2.5, 0.0, -2.0, -3.5, -5.0, -8.0], "lufs": -10.5, "width": 0.45, "dynamic_range": 7.0},
    "Celtic / Nordic Folk": {"family": "Acoustic / Roots", "bands": [2.0, 4.0, 4.0, 3.5, 2.0, 0.0, -1.5, -3.0, -4.5, -7.0], "lufs": -11.5, "width": 0.45, "dynamic_range": 8.0},
    "Flamenco": {"family": "Acoustic / Roots", "bands": [3.0, 5.0, 4.0, 3.5, 2.0, 0.0, -1.5, -3.0, -4.5, -7.0], "lufs": -10.5, "width": 0.42, "dynamic_range": 7.0},
    "Bossa Nova": {"family": "Acoustic / Roots", "bands": [2.0, 4.0, 4.0, 3.5, 2.0, 0.0, -1.5, -3.0, -4.5, -7.0], "lufs": -13.0, "width": 0.42, "dynamic_range": 8.5},
    # ---- Jazz & Classical -------------------------------------------------
    "Jazz": {"family": "Jazz & Classical", "bands": [2.0, 4.0, 3.0, 3.0, 1.5, 0.0, -1.5, -3.5, -5.5, -9.0], "lufs": -12.8, "width": 0.42, "dynamic_range": 9.0},
    "Modern Jazz / Fusion": {"family": "Jazz & Classical", "bands": [3.0, 5.0, 4.0, 3.5, 1.5, 0.0, -1.5, -3.0, -4.5, -7.0], "lufs": -11.0, "width": 0.48, "dynamic_range": 8.0},
    "Big Band / Swing": {"family": "Jazz & Classical", "bands": [2.0, 4.0, 4.0, 3.5, 2.0, 0.0, -1.5, -3.0, -4.5, -7.0], "lufs": -11.0, "width": 0.50, "dynamic_range": 8.0},
    "Jazz / Classical": {"family": "Jazz & Classical", "bands": [-2.0, 0.0, 1.0, 2.0, 1.0, 0.0, -1.5, -3.5, -6.0, -10.0], "lufs": -18.0, "width": 0.40, "dynamic_range": 12.0},
    "Classical": {"family": "Jazz & Classical", "bands": [-2.0, 0.0, 1.0, 2.0, 1.0, 0.0, -1.5, -3.5, -6.0, -10.0], "lufs": -18.0, "width": 0.42, "dynamic_range": 13.0},
    "Baroque / Chamber": {"family": "Jazz & Classical", "bands": [-3.0, -1.0, 0.0, 1.5, 1.0, 0.0, -1.5, -3.5, -6.0, -10.5], "lufs": -18.5, "width": 0.40, "dynamic_range": 14.0},
    "Orchestral / Film Score": {"family": "Jazz & Classical", "bands": [-1.0, 1.0, 2.0, 2.5, 1.0, 0.0, -1.5, -3.5, -5.5, -9.0], "lufs": -15.5, "width": 0.52, "dynamic_range": 12.0},
    "Epic Trailer": {"family": "Jazz & Classical", "bands": [5.0, 7.0, 6.0, 4.0, 1.0, 0.0, -1.5, -3.0, -4.0, -6.0], "lufs": -13.0, "width": 0.60, "dynamic_range": 8.0},
    "Opera": {"family": "Jazz & Classical", "bands": [-2.0, 0.0, 1.0, 2.0, 1.0, 0.0, -1.0, -3.0, -5.5, -9.5], "lufs": -17.0, "width": 0.38, "dynamic_range": 13.0},
    "Choral": {"family": "Jazz & Classical", "bands": [-3.0, -1.0, 0.0, 1.5, 1.0, 0.0, -1.5, -3.5, -6.0, -10.0], "lufs": -17.0, "width": 0.48, "dynamic_range": 12.0},
    # ---- World ------------------------------------------------------------
    "Gamelan": {"family": "World", "bands": [1.0, 3.0, 3.0, 3.0, 1.5, 0.0, -1.5, -4.0, -7.0, -12.0], "lufs": -14.0, "width": 0.42, "dynamic_range": 9.0},
    "Indian Classical": {"family": "World", "bands": [0.0, 2.0, 3.0, 3.0, 1.5, 0.0, -1.5, -3.5, -6.0, -10.0], "lufs": -15.0, "width": 0.38, "dynamic_range": 11.0},
    "Taiko / Percussion": {"family": "World", "bands": [6.0, 8.0, 7.0, 4.0, 1.0, 0.0, -1.5, -3.0, -4.5, -7.0], "lufs": -11.0, "width": 0.52, "dynamic_range": 8.0},
    "Desert Blues / Rai": {"family": "World", "bands": [3.0, 5.0, 4.0, 4.0, 2.0, 0.0, -1.5, -3.5, -5.0, -7.5], "lufs": -10.5, "width": 0.45, "dynamic_range": 6.5},
    "Balkan Brass": {"family": "World", "bands": [4.0, 6.0, 5.0, 4.0, 2.0, 0.0, -1.5, -3.0, -4.0, -6.0], "lufs": -10.5, "width": 0.50, "dynamic_range": 6.5},
    # ---- Industrial / Dark ------------------------------------------------
    "Industrial / EBM": {"family": "Industrial / Dark", "bands": [7.0, 9.0, 8.0, 4.0, 1.0, 0.0, -1.5, -3.0, -3.5, -5.5], "lufs": -9.0, "width": 0.48, "dynamic_range": 4.0},
    "Darkwave / Goth": {"family": "Industrial / Dark", "bands": [4.0, 6.0, 5.0, 4.0, 2.0, 0.0, -1.5, -3.5, -5.0, -8.0], "lufs": -10.0, "width": 0.52, "dynamic_range": 6.0},
    # ---- Screen / Stage / Special ----------------------------------------
    "Video Game OST": {"family": "Screen / Stage", "bands": [5.0, 7.0, 6.0, 4.0, 1.5, 0.0, -1.5, -3.0, -4.0, -6.0], "lufs": -13.5, "width": 0.55, "dynamic_range": 8.0},
    "Anime OST": {"family": "Screen / Stage", "bands": [5.0, 7.0, 6.0, 3.5, 1.5, 0.0, -1.5, -3.0, -4.0, -5.5], "lufs": -10.5, "width": 0.56, "dynamic_range": 6.5},
    "Marching Band": {"family": "Screen / Stage", "bands": [4.0, 6.0, 5.0, 4.0, 2.0, 0.0, -1.5, -3.0, -4.0, -6.5], "lufs": -11.0, "width": 0.48, "dynamic_range": 7.0},
    "Kids / Lullaby": {"family": "Screen / Stage", "bands": [2.0, 4.0, 4.0, 3.5, 2.0, 0.0, -1.5, -3.5, -5.5, -8.5], "lufs": -14.0, "width": 0.40, "dynamic_range": 7.0},
    "Karaoke / Backing Track": {"family": "Screen / Stage", "bands": [4.0, 6.0, 5.0, 4.0, 2.0, 0.0, -1.5, -3.5, -4.5, -7.0], "lufs": -11.0, "width": 0.45, "dynamic_range": 5.0},
    # ---- Spoken -----------------------------------------------------------
    "Spoken Word / Poetry": {"family": "Spoken", "bands": [-4.0, 0.0, 2.0, 3.0, 2.5, 0.0, -1.0, -3.0, -6.0, -10.0], "lufs": -16.0, "width": 0.20, "dynamic_range": 6.0},
    "Podcast / Speech": {"family": "Spoken", "bands": [-8.0, -3.0, 0.0, 3.0, 3.0, 0.0, -1.0, -3.0, -8.0, -14.0], "lufs": -16.0, "width": 0.10, "dynamic_range": 5.0},
    "Radio / Broadcast": {"family": "Spoken", "bands": [-10.0, -4.0, 0.0, 3.0, 3.0, 0.0, -1.0, -3.0, -8.0, -14.0], "lufs": -16.0, "width": 0.10, "dynamic_range": 4.0},
    "Audiobook": {"family": "Spoken", "bands": [-10.0, -4.0, 0.0, 3.0, 3.0, 0.0, -1.0, -3.5, -9.0, -15.0], "lufs": -18.0, "width": 0.05, "dynamic_range": 5.0},
    "ASMR": {"family": "Spoken", "bands": [-12.0, -6.0, 0.0, 3.0, 3.0, 0.0, -1.5, -4.0, -10.0, -16.0], "lufs": -22.0, "width": 0.55, "dynamic_range": 4.0},
}

# Targets sorted by family, for documentation and tooling.
def genre_families() -> dict[str, list[str]]:
    families: dict[str, list[str]] = {}
    for name, target in GENRE_TARGETS.items():
        families.setdefault(target.get("family", "Other"), []).append(name)
    return families


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def as_2d(audio: np.ndarray) -> np.ndarray:
    a = np.asarray(audio, dtype=np.float64)
    if a.ndim == 1:
        a = a[None, :]
    return a


def db_to_lin(db: float) -> float:
    return float(10.0 ** (db / 20.0))


def lin_to_db(v: float) -> float:
    return 20.0 * math.log10(max(float(v), 1e-12))


def rms_db(x: np.ndarray) -> float:
    x = np.asarray(x, dtype=np.float64)
    if x.size == 0:
        return -120.0
    return lin_to_db(math.sqrt(float(np.mean(np.square(x)))))


def peak_db(x: np.ndarray) -> float:
    x = np.asarray(x, dtype=np.float64)
    if x.size == 0:
        return -120.0
    return lin_to_db(float(np.max(np.abs(x))))


def crest_db(x: np.ndarray) -> float:
    return peak_db(x) - rms_db(x)


# ---------------------------------------------------------------------------
# ITU-R BS.1770-4 loudness
# ---------------------------------------------------------------------------


def _k_weight_coeffs(fs: int):
    """K-weighting: high-shelf pre-filter + RLB high-pass (BS.1770)."""
    g = 3.999843853973347
    q1 = 0.7071752369554196
    fc1 = 1681.974450955533
    k1 = math.tan(math.pi * fc1 / fs)
    vh = 10.0 ** (g / 20.0)
    vb = vh ** 0.4996667741545416
    a0 = 1.0 + k1 / q1 + k1 * k1
    b1 = [
        (vh + vb * k1 / q1 + k1 * k1) / a0,
        2.0 * (k1 * k1 - vh) / a0,
        (vh - vb * k1 / q1 + k1 * k1) / a0,
    ]
    a1 = [
        1.0,
        2.0 * (k1 * k1 - 1.0) / a0,
        (1.0 - k1 / q1 + k1 * k1) / a0,
    ]

    q2 = 0.5003270373238773
    fc2 = 38.13547087602444
    k2 = math.tan(math.pi * fc2 / fs)
    a0 = 1.0 + k2 / q2 + k2 * k2
    b2 = [1.0, -2.0, 1.0]
    a2 = [
        1.0,
        2.0 * (k2 * k2 - 1.0) / a0,
        (1.0 - k2 / q2 + k2 * k2) / a0,
    ]
    return (np.array(b1), np.array(a1)), (np.array(b2), np.array(a2))


def lufs(audio: np.ndarray, sample_rate: int) -> float:
    """Integrated loudness (LUFS) with 400 ms blocks / 75 % overlap and gating."""
    x = as_2d(audio)
    if x.shape[-1] == 0:
        return -120.0
    (b1, a1), (b2, a2) = _k_weight_coeffs(sample_rate)
    y = signal.lfilter(b1, a1, x, axis=-1)
    y = signal.lfilter(b2, a2, y, axis=-1)
    block = int(round(0.4 * sample_rate))
    hop = max(1, int(round(0.1 * sample_rate)))
    n = y.shape[-1]
    if n < block:
        y = np.pad(y, ((0, 0), (0, block - n)))
        n = block
    starts = np.arange(0, n - block + 1, hop)
    sq = y * y
    csum = np.concatenate(
        [np.zeros((y.shape[0], 1)), np.cumsum(sq, axis=1)], axis=1
    )
    energies = (csum[:, starts + block] - csum[:, starts]) / block  # [C, B]
    weights = np.ones(y.shape[0])
    if y.shape[0] > 2:
        weights[2:] = 1.41
    e = (energies * weights[:, None]).sum(axis=0)
    with np.errstate(divide="ignore"):
        loud = -0.691 + 10.0 * np.log10(np.maximum(e, 1e-20))
    keep = loud > -70.0
    if not np.any(keep):
        return -120.0
    e1 = e[keep]
    loud1 = -0.691 + 10.0 * np.log10(e1)
    rel_gate = -0.691 + 10.0 * np.log10(float(np.mean(e1))) - 10.0
    keep2 = loud1 > rel_gate
    if not np.any(keep2):
        return float(-0.691 + 10.0 * np.log10(float(np.mean(e1))))
    return float(-0.691 + 10.0 * np.log10(float(np.mean(e1[keep2]))))


def true_peak_db(audio: np.ndarray, sample_rate: int, factor: int = 4) -> float:
    """Inter-sample true peak in dBTP using 4x oversampling."""
    x = as_2d(audio)
    peak = 0.0
    for ch in x:
        if ch.size == 0:
            continue
        up = signal.resample_poly(ch, factor, 1)
        peak = max(peak, float(np.max(np.abs(up))))
    return lin_to_db(peak)


# ---------------------------------------------------------------------------
# Analysis
# ---------------------------------------------------------------------------


def band_levels_db(audio: np.ndarray, sample_rate: int) -> np.ndarray:
    """Octave-band long-term spectrum in dB relative to the 1 kHz band."""
    x = as_2d(audio)
    mono = x.mean(axis=0)
    n = mono.shape[-1]
    if n < 256:
        return np.zeros(len(BAND_CENTERS))
    nperseg = min(8192, 2 ** int(math.floor(math.log2(max(256, n // 2)))))
    freqs, pxx = signal.welch(mono, fs=sample_rate, nperseg=nperseg)
    df = freqs[1] - freqs[0] if len(freqs) > 1 else 1.0
    nyq = sample_rate / 2.0
    levels = []
    for fc in BAND_CENTERS:
        lo = fc / math.sqrt(2.0)
        hi = fc * math.sqrt(2.0)
        if lo >= nyq:
            levels.append(-120.0)
            continue
        mask = (freqs >= lo) & (freqs <= min(hi, nyq))
        if not np.any(mask):
            levels.append(-120.0)
            continue
        p = float(pxx[mask].sum()) * df
        levels.append(10.0 * math.log10(max(p, 1e-20)))
    levels = np.array(levels)
    levels = levels - levels[5]  # relative to 1 kHz
    return levels


def stereo_stats(audio: np.ndarray) -> dict:
    x = as_2d(audio)
    if x.shape[0] < 2 or x.shape[-1] == 0:
        return {"correlation": 1.0, "side_mid_db": -120.0, "width": 0.0}
    left, right = x[0], x[1]
    l2 = float(np.mean(left * left))
    r2 = float(np.mean(right * right))
    denom = math.sqrt(max(l2 * r2, 1e-24))
    corr = float(np.mean(left * right)) / denom
    mid = 0.5 * (left + right)
    side = 0.5 * (left - right)
    rm = math.sqrt(float(np.mean(mid * mid)))
    rs = math.sqrt(float(np.mean(side * side)))
    if rm < 1e-9:
        return {"correlation": float(np.clip(corr, -1.0, 1.0)), "side_mid_db": -120.0, "width": 0.0}
    return {
        "correlation": float(np.clip(corr, -1.0, 1.0)),
        "side_mid_db": round(lin_to_db(rs / rm), 2),
        "width": round(rs / rm, 4),
    }


def loudness_range(audio: np.ndarray, sample_rate: int) -> float:
    """Short-term loudness range in LU (p95 - p10 of 3 s windows)."""
    x = as_2d(audio)
    n = x.shape[-1]
    dur = n / float(sample_rate)
    win_sec = 3.0 if dur >= 9.0 else max(0.4, dur / 3.0)
    win = int(win_sec * sample_rate)
    hop = max(1, win // 4)
    if n <= win * 2:
        return 0.0
    vals = [
        lufs(x[..., s : s + win], sample_rate)
        for s in range(0, n - win + 1, hop)
    ]
    vals = np.array([v for v in vals if v > -70.0])
    if len(vals) < 2:
        return 0.0
    return round(max(0.0, float(np.percentile(vals, 95) - np.percentile(vals, 10))), 2)


def analyze(audio: np.ndarray, sample_rate: int) -> dict:
    """Full sonic profile of a track (the basis of the auto-mastering plan)."""
    x = as_2d(audio)
    bands = band_levels_db(x, sample_rate)
    st = stereo_stats(x)
    dc = float(np.mean(x)) if x.size else 0.0
    return {
        "lufs": round(lufs(x, sample_rate), 2),
        "true_peak_db": round(true_peak_db(x, sample_rate), 2),
        "peak_db": round(peak_db(x), 2),
        "rms_db": round(rms_db(x), 2),
        "crest_db": round(crest_db(x), 2),
        "loudness_range": loudness_range(x, sample_rate),
        "bands_db": {
            str(fc): round(float(v), 2) for fc, v in zip(BAND_CENTERS, bands)
        },
        "stereo": st,
        "dc_offset": round(dc, 6),
    }


# ---------------------------------------------------------------------------
# EQ (zero-phase, magnitude only)
# ---------------------------------------------------------------------------


def _biquad_response(freqs: np.ndarray, sample_rate: int, b, a) -> np.ndarray:
    w = 2.0 * np.pi * freqs / sample_rate
    z1 = np.exp(-1j * w)
    z2 = z1 * z1
    return np.abs(
        (b[0] + b[1] * z1 + b[2] * z2) / (a[0] + a[1] * z1 + a[2] * z2)
    )


def _peak_coeffs(fs: int, freq: float, gain_db: float, q: float):
    a = 10.0 ** (gain_db / 40.0)
    w0 = 2.0 * math.pi * min(freq, fs * 0.49) / fs
    alpha = math.sin(w0) / (2.0 * max(q, 0.1))
    cw = math.cos(w0)
    b = [1.0 + alpha * a, -2.0 * cw, 1.0 - alpha * a]
    a_ = [1.0 + alpha / a, -2.0 * cw, 1.0 - alpha / a]
    return b, a_


def _shelf_coeffs(fs: int, freq: float, gain_db: float, high: bool):
    a = 10.0 ** (gain_db / 40.0)
    w0 = 2.0 * math.pi * min(freq, fs * 0.49) / fs
    cw = math.cos(w0)
    sw = math.sin(w0)
    alpha = sw / (2.0 * 0.7071067811865476)
    two_sqrt_a_alpha = 2.0 * math.sqrt(a) * alpha
    if high:
        b = [
            a * ((a + 1) + (a - 1) * cw + two_sqrt_a_alpha),
            -2 * a * ((a - 1) + (a + 1) * cw),
            a * ((a + 1) + (a - 1) * cw - two_sqrt_a_alpha),
        ]
        a_ = [
            (a + 1) - (a - 1) * cw + two_sqrt_a_alpha,
            2 * ((a - 1) - (a + 1) * cw),
            (a + 1) - (a - 1) * cw - two_sqrt_a_alpha,
        ]
    else:
        b = [
            a * ((a + 1) - (a - 1) * cw + two_sqrt_a_alpha),
            2 * a * ((a - 1) - (a + 1) * cw),
            a * ((a + 1) - (a - 1) * cw - two_sqrt_a_alpha),
        ]
        a_ = [
            (a + 1) + (a - 1) * cw + two_sqrt_a_alpha,
            -2 * ((a - 1) + (a + 1) * cw),
            (a + 1) + (a - 1) * cw - two_sqrt_a_alpha,
        ]
    return [v / a_[0] for v in b], [v / a_[0] for v in a_]


def _apply_frequency_gain(x: np.ndarray, gain_lin: np.ndarray) -> np.ndarray:
    """Zero-phase FFT gain application on [C, n] (no latency, no time shift)."""
    n = x.shape[-1]
    spec = np.fft.rfft(x, axis=-1)
    return np.fft.irfft(spec * gain_lin, n=n, axis=-1)


def highpass(audio: np.ndarray, sample_rate: int, freq: float, order: int = 2) -> np.ndarray:
    x = as_2d(audio)
    if freq <= 0 or freq >= sample_rate * 0.45 or x.shape[-1] < 32:
        return x
    sos = signal.butter(order, freq, "highpass", fs=sample_rate, output="sos")
    padlen = min(x.shape[-1] - 1, 3 * (2 * sos.shape[0] + 1))
    return signal.sosfiltfilt(sos, x, axis=-1, padlen=padlen)


def process_eq(audio: np.ndarray, sample_rate: int, params: dict) -> np.ndarray:
    """Parametric EQ: HPF + low shelf + 2 bells + high shelf (zero-phase)."""
    x = as_2d(audio)
    hp = float(params.get("hpf_hz", 20.0) or 0.0)
    if hp > 0:
        x = highpass(x, sample_rate, hp, order=2)
    n = x.shape[-1]
    if n == 0:
        return x
    freqs = np.fft.rfftfreq(n, 1.0 / sample_rate)
    resp = np.ones_like(freqs)
    for key_f, key_db, key_q, shelf in (
        ("low_shelf_hz", "low_shelf_db", None, "low"),
        ("bell1_hz", "bell1_db", "bell1_q", None),
        ("bell2_hz", "bell2_db", "bell2_q", None),
        ("high_shelf_hz", "high_shelf_db", None, "high"),
    ):
        gdb = float(params.get(key_db, 0.0) or 0.0)
        if abs(gdb) < 0.01:
            continue
        f = float(params.get(key_f, 1000.0) or 1000.0)
        if shelf == "low":
            b, a = _shelf_coeffs(sample_rate, f, gdb, high=False)
        elif shelf == "high":
            b, a = _shelf_coeffs(sample_rate, f, gdb, high=True)
        else:
            q = float(params.get(key_q, 1.0) or 1.0)
            b, a = _peak_coeffs(sample_rate, f, gdb, q)
        resp *= _biquad_response(freqs, sample_rate, b, a)
    return _apply_frequency_gain(x, resp)


def apply_match_eq(audio: np.ndarray, sample_rate: int, band_gains_db: np.ndarray) -> np.ndarray:
    """Apply an octave-band matching curve (smoothly interpolated, zero-phase)."""
    x = as_2d(audio)
    n = x.shape[-1]
    if n == 0 or not np.any(np.abs(band_gains_db) > 0.01):
        return x
    freqs = np.fft.rfftfreq(n, 1.0 / sample_rate)
    lf = np.log10(np.array(BAND_CENTERS, dtype=np.float64))
    lfreq = np.log10(np.maximum(freqs, 1.0))
    interp = PchipInterpolator(lf, np.asarray(band_gains_db, dtype=np.float64), extrapolate=True)
    g = interp(np.clip(lfreq, lf[0], lf[-1]))
    # Gentle roll-off below 20 Hz and above 20 kHz so corrections stay musical.
    low_taper = np.clip((freqs - 8.0) / 12.0, 0.0, 1.0)
    g = g * low_taper
    return _apply_frequency_gain(x, 10.0 ** (g / 20.0))


# ---------------------------------------------------------------------------
# Dynamics
# ---------------------------------------------------------------------------


def compressor(
    audio: np.ndarray,
    sample_rate: int,
    threshold_db: float = -18.0,
    ratio: float = 2.0,
    attack_ms: float = 15.0,
    release_ms: float = 150.0,
    makeup_db: float = 0.0,
    mix: float = 1.0,
) -> np.ndarray:
    """Feed-forward stereo-linked compressor with smooth gain interpolation."""
    x = as_2d(audio)
    if x.shape[-1] == 0 or ratio <= 1.001 or mix <= 0.0:
        return x
    n = x.shape[-1]
    block = 128
    n_blocks = int(math.ceil(n / block))
    ca = math.exp(-block / max(1.0, attack_ms * 0.001 * sample_rate))
    cr = math.exp(-block / max(1.0, release_ms * 0.001 * sample_rate))
    env = 0.0
    gr_db = np.empty(n_blocks, dtype=np.float64)
    x64 = x
    slope = 1.0 - 1.0 / max(ratio, 1.0)
    for bi in range(n_blocks):
        seg = x64[:, bi * block : (bi + 1) * block]
        peak = float(np.max(np.abs(seg))) if seg.size else 0.0
        coef = ca if peak > env else cr
        env = coef * env + (1.0 - coef) * peak
        lvl = 20.0 * math.log10(max(env, 1e-9))
        gr_db[bi] = -max(0.0, lvl - threshold_db) * slope
    centers = (np.arange(n_blocks) + 0.5) * block
    gain_curve = np.interp(np.arange(n), centers, gr_db, left=gr_db[0], right=gr_db[-1])
    gain = 10.0 ** ((gain_curve + makeup_db) / 20.0)
    wet = x * gain
    if mix < 1.0:
        return x * (1.0 - mix) + wet * mix
    return wet


# ---------------------------------------------------------------------------
# Stereo imager
# ---------------------------------------------------------------------------


def process_imager(
    audio: np.ndarray,
    sample_rate: int,
    width: float = 100.0,
    bass_mono_hz: float = 0.0,
) -> np.ndarray:
    """Mid/side width (percent, 100 = unchanged) + optional mono bass."""
    x = as_2d(audio)
    if x.shape[0] < 2 or x.shape[-1] == 0:
        return x
    mid = 0.5 * (x[0] + x[1])
    side = 0.5 * (x[0] - x[1])
    side = side * (float(width) / 100.0)
    if bass_mono_hz and bass_mono_hz > 0:
        sos = signal.butter(2, bass_mono_hz, "highpass", fs=sample_rate, output="sos")
        padlen = min(len(side) - 1, 3 * (2 * sos.shape[0] + 1))
        if padlen > 0:
            side = signal.sosfiltfilt(sos, side, padlen=padlen)
    out = np.empty_like(x)
    out[0] = mid + side
    out[1] = mid - side
    return out


# ---------------------------------------------------------------------------
# Exciter (harmonic saturation on the high band)
# ---------------------------------------------------------------------------


def process_exciter(
    audio: np.ndarray,
    sample_rate: int,
    drive_db: float = 0.0,
    mix: float = 0.0,
    focus_hz: float = 2500.0,
) -> np.ndarray:
    """Adds harmonics by saturating a high-passed copy of the signal."""
    x = as_2d(audio)
    if x.shape[-1] == 0 or mix <= 0.0 or drive_db <= 0.01:
        return x
    sos = signal.butter(1, min(focus_hz, sample_rate * 0.4), "highpass", fs=sample_rate, output="sos")
    padlen = min(x.shape[-1] - 1, 3 * (2 * sos.shape[0] + 1))
    high = signal.sosfiltfilt(sos, x, axis=-1, padlen=padlen) if padlen > 0 else x
    g = db_to_lin(drive_db)
    saturated = np.tanh(high * g) / g
    wet = saturated - high
    return x + wet * mix


# ---------------------------------------------------------------------------
# Look-ahead true-peak limiter
# ---------------------------------------------------------------------------


def limiter(
    audio: np.ndarray,
    sample_rate: int,
    ceiling_db: float = -1.0,
    lookahead_ms: float = 5.0,
    release_ms: float = 80.0,
    gain_db: float = 0.0,
) -> np.ndarray:
    """Look-ahead brickwall limiter with 4x oversampled true-peak detection.

    Guarantees the output true peak does not exceed ceiling_db (last-resort
    trim if a residual intersample overshoot remains).
    """
    x = as_2d(audio)
    n = x.shape[-1]
    if n == 0:
        return x
    y = x * db_to_lin(gain_db)
    ceiling = db_to_lin(ceiling_db)

    # True-peak envelope mapped back to base samples.
    env = np.zeros(n, dtype=np.float64)
    for ch in y:
        up = np.abs(signal.resample_poly(ch, 4, 1))
        m = n * 4
        if len(up) < m:
            up = np.pad(up, (0, m - len(up)))
        e = up[:m].reshape(n, 4).max(axis=1)
        e = ndimage.maximum_filter1d(e, size=3, mode="nearest")
        env = np.maximum(env, e)

    g_req = np.minimum(1.0, ceiling / np.maximum(env, 1e-12))
    if np.all(g_req >= 1.0):
        return y

    # Look-ahead: minimum required gain over [i, i+L-1].
    L = max(1, int(round(sample_rate * lookahead_ms / 1000.0)))
    if L % 2 == 0:
        L += 1
    half = L // 2
    g_ext = np.concatenate([g_req, np.ones(L, dtype=np.float64)])
    m = ndimage.minimum_filter1d(g_ext, size=L, mode="nearest")
    g_att = m[half : half + n]

    # Causal release smoothing (average of the last L pre-ducked gains).
    g_pad = np.concatenate([np.ones(L - 1, dtype=np.float64), g_att])
    g_smooth = signal.lfilter(np.ones(L) / L, [1.0], g_pad)[L - 1 :]
    g_smooth = np.minimum(g_smooth, g_req)

    out = y * g_smooth
    tp = true_peak_db(out, sample_rate)
    if tp > ceiling_db:
        out = out * db_to_lin(ceiling_db - tp)
    return out


# ---------------------------------------------------------------------------
# Module presets (open-source equivalents of the Ozone modules)
# ---------------------------------------------------------------------------

EQ_WIDGETS = [
    ("hpf_hz", 20.0, 0.0, 200.0, 1.0),
    ("low_shelf_db", 0.0, -12.0, 12.0, 0.1),
    ("low_shelf_hz", 100.0, 30.0, 500.0, 1.0),
    ("bell1_hz", 300.0, 60.0, 2000.0, 1.0),
    ("bell1_db", 0.0, -12.0, 12.0, 0.1),
    ("bell1_q", 1.0, 0.2, 6.0, 0.05),
    ("bell2_hz", 3000.0, 500.0, 12000.0, 1.0),
    ("bell2_db", 0.0, -12.0, 12.0, 0.1),
    ("bell2_q", 1.0, 0.2, 6.0, 0.05),
    ("high_shelf_db", 0.0, -12.0, 12.0, 0.1),
    ("high_shelf_hz", 8000.0, 2000.0, 16000.0, 1.0),
]
EQ_PRESETS = {
    "Flat": {},
    "De-Rumble": {"hpf_hz": 35.0},
    "De-Mud": {"hpf_hz": 30.0, "bell1_hz": 250.0, "bell1_db": -2.5, "bell1_q": 1.0},
    "Warm": {"low_shelf_db": 2.0, "low_shelf_hz": 100.0, "bell1_db": -1.0, "bell1_hz": 300.0, "high_shelf_db": -1.5, "high_shelf_hz": 8000.0},
    "Airy": {"low_shelf_db": 1.0, "bell1_db": -1.0, "high_shelf_db": 3.0, "high_shelf_hz": 10000.0},
    "Club": {"low_shelf_db": 3.0, "low_shelf_hz": 80.0, "bell1_db": -2.0, "bell1_hz": 400.0, "high_shelf_db": 1.5, "high_shelf_hz": 9000.0},
    "Vocal Clarity": {"hpf_hz": 80.0, "bell1_hz": 250.0, "bell1_db": -1.5, "bell2_hz": 3000.0, "bell2_db": 2.0, "high_shelf_db": 1.5, "high_shelf_hz": 9000.0},
    "Smile": {"low_shelf_db": 3.0, "low_shelf_hz": 90.0, "high_shelf_db": 2.5, "high_shelf_hz": 9000.0},
    # Genre-voiced presets (see docs/ETUDE-GENRES.md)
    "Pop Polish": {"hpf_hz": 28.0, "low_shelf_db": 1.5, "low_shelf_hz": 90.0, "bell1_hz": 300.0, "bell1_db": -1.0, "bell2_hz": 3000.0, "bell2_db": 1.5, "high_shelf_db": 2.0, "high_shelf_hz": 10000.0},
    "Trap Sub": {"hpf_hz": 25.0, "low_shelf_db": 4.0, "low_shelf_hz": 60.0, "bell1_hz": 250.0, "bell1_db": -2.0, "bell2_hz": 4000.0, "bell2_db": 1.0, "high_shelf_db": 1.5, "high_shelf_hz": 10000.0},
    "Boom Bap Warm": {"hpf_hz": 25.0, "low_shelf_db": 3.0, "low_shelf_hz": 80.0, "bell1_hz": 300.0, "bell1_db": -1.5, "high_shelf_db": -3.0, "high_shelf_hz": 7000.0},
    "EDM Club": {"hpf_hz": 25.0, "low_shelf_db": 3.5, "low_shelf_hz": 70.0, "bell1_hz": 350.0, "bell1_db": -2.0, "bell2_hz": 2500.0, "bell2_db": 1.0, "high_shelf_db": 2.0, "high_shelf_hz": 9500.0},
    "Trance Air": {"hpf_hz": 25.0, "low_shelf_db": 2.0, "low_shelf_hz": 80.0, "bell1_hz": 300.0, "bell1_db": -1.5, "bell2_hz": 2500.0, "bell2_db": 1.0, "high_shelf_db": 2.5, "high_shelf_hz": 10000.0},
    "Rock Classic": {"hpf_hz": 30.0, "low_shelf_db": 2.0, "low_shelf_hz": 90.0, "bell1_hz": 350.0, "bell1_db": -1.5, "bell2_hz": 3000.0, "bell2_db": 1.0, "high_shelf_db": 1.0, "high_shelf_hz": 9000.0},
    "Metal Scoop": {"hpf_hz": 30.0, "low_shelf_db": 2.5, "low_shelf_hz": 85.0, "bell1_hz": 400.0, "bell1_db": -3.0, "bell1_q": 0.8, "bell2_hz": 3000.0, "bell2_db": 1.5, "high_shelf_db": 2.0, "high_shelf_hz": 8000.0},
    "Death Metal Grind": {"hpf_hz": 32.0, "low_shelf_db": 3.0, "low_shelf_hz": 80.0, "bell1_hz": 450.0, "bell1_db": -3.5, "bell1_q": 0.8, "bell2_hz": 3500.0, "bell2_db": 2.0, "high_shelf_db": 2.0, "high_shelf_hz": 8500.0},
    "Black Metal Cold": {"hpf_hz": 40.0, "low_shelf_db": -3.0, "low_shelf_hz": 100.0, "bell1_hz": 250.0, "bell1_db": -2.0, "bell2_hz": 3500.0, "bell2_db": 1.5, "high_shelf_db": 1.0, "high_shelf_hz": 9000.0},
    "Djent Tight": {"hpf_hz": 35.0, "low_shelf_db": 2.0, "low_shelf_hz": 75.0, "bell1_hz": 300.0, "bell1_db": -1.5, "bell2_hz": 4000.0, "bell2_db": 1.5, "high_shelf_db": 1.5, "high_shelf_hz": 9000.0},
    "Doom Heavy": {"hpf_hz": 25.0, "low_shelf_db": 4.5, "low_shelf_hz": 70.0, "bell1_hz": 350.0, "bell1_db": -2.0, "high_shelf_db": -2.0, "high_shelf_hz": 7500.0},
    "Acoustic Natural": {"hpf_hz": 30.0, "bell1_hz": 250.0, "bell1_db": -1.5, "bell2_hz": 3000.0, "bell2_db": 1.5, "high_shelf_db": 1.0, "high_shelf_hz": 9000.0},
    "Lo-Fi Tape": {"hpf_hz": 40.0, "low_shelf_db": 2.0, "low_shelf_hz": 120.0, "bell1_hz": 250.0, "bell1_db": 0.8, "high_shelf_db": -4.0, "high_shelf_hz": 6000.0},
    "Jazz Smooth": {"hpf_hz": 30.0, "low_shelf_db": 1.0, "low_shelf_hz": 110.0, "bell1_hz": 300.0, "bell1_db": -1.0, "bell2_hz": 2500.0, "bell2_db": 1.0, "high_shelf_db": 0.5, "high_shelf_hz": 8500.0},
    "Classical Open": {"hpf_hz": 20.0, "bell1_hz": 250.0, "bell1_db": -1.0, "high_shelf_db": 0.5, "high_shelf_hz": 10000.0},
    "Cinematic Wide": {"hpf_hz": 20.0, "low_shelf_db": 2.0, "low_shelf_hz": 60.0, "bell1_hz": 250.0, "bell1_db": -1.0, "high_shelf_db": 1.5, "high_shelf_hz": 10000.0},
    "Reggae Roots": {"hpf_hz": 28.0, "low_shelf_db": 3.0, "low_shelf_hz": 80.0, "bell1_hz": 350.0, "bell1_db": -1.5, "high_shelf_db": -1.5, "high_shelf_hz": 8000.0},
    "Vocal Bright": {"hpf_hz": 70.0, "bell1_hz": 300.0, "bell1_db": -2.0, "bell2_hz": 3500.0, "bell2_db": 2.0, "high_shelf_db": 2.5, "high_shelf_hz": 10000.0},
    "Broadcast Voice": {"hpf_hz": 80.0, "bell1_hz": 200.0, "bell1_db": -1.0, "bell2_hz": 3000.0, "bell2_db": 2.0, "high_shelf_db": 1.0, "high_shelf_hz": 8000.0},
    "Bass Boost": {"hpf_hz": 22.0, "low_shelf_db": 5.0, "low_shelf_hz": 70.0, "bell1_hz": 400.0, "bell1_db": -1.5},
    "Sub Cut": {"hpf_hz": 60.0, "bell1_hz": 250.0, "bell1_db": -1.5, "bell2_hz": 3000.0, "bell2_db": 1.0},
}

DYN_WIDGETS = [
    ("threshold_db", -18.0, -48.0, 0.0, 0.5),
    ("ratio", 2.0, 1.0, 10.0, 0.1),
    ("attack_ms", 15.0, 0.5, 100.0, 0.5),
    ("release_ms", 150.0, 10.0, 800.0, 1.0),
    ("makeup_db", 0.0, 0.0, 12.0, 0.1),
    ("mix", 100.0, 0.0, 100.0, 1.0),
]
DYN_PRESETS = {
    "Off": {"ratio": 1.0, "mix": 0.0},
    "Gentle Glue": {"threshold_db": -14.0, "ratio": 2.0, "attack_ms": 20.0, "release_ms": 180.0, "makeup_db": 0.0, "mix": 100.0},
    "Punchy": {"threshold_db": -16.0, "ratio": 3.0, "attack_ms": 10.0, "release_ms": 90.0, "makeup_db": 2.0, "mix": 100.0},
    "Broadcast": {"threshold_db": -20.0, "ratio": 3.5, "attack_ms": 8.0, "release_ms": 120.0, "makeup_db": 4.0, "mix": 100.0},
    # Genre-voiced presets (see docs/ETUDE-GENRES.md)
    "Pop Glue": {"threshold_db": -16.0, "ratio": 2.5, "attack_ms": 15.0, "release_ms": 140.0, "makeup_db": 1.5, "mix": 100.0},
    "Rock Glue": {"threshold_db": -16.0, "ratio": 2.5, "attack_ms": 20.0, "release_ms": 150.0, "makeup_db": 2.0, "mix": 100.0},
    "EDM Pump": {"threshold_db": -14.0, "ratio": 4.0, "attack_ms": 5.0, "release_ms": 100.0, "makeup_db": 3.0, "mix": 100.0},
    "Trap Punch": {"threshold_db": -18.0, "ratio": 3.0, "attack_ms": 5.0, "release_ms": 60.0, "makeup_db": 2.0, "mix": 100.0},
    "Metal Tight": {"threshold_db": -15.0, "ratio": 3.5, "attack_ms": 8.0, "release_ms": 80.0, "makeup_db": 2.5, "mix": 100.0},
    "Drum Bus": {"threshold_db": -12.0, "ratio": 4.0, "attack_ms": 10.0, "release_ms": 80.0, "makeup_db": 2.0, "mix": 100.0},
    "Parallel Smash": {"threshold_db": -30.0, "ratio": 8.0, "attack_ms": 10.0, "release_ms": 100.0, "makeup_db": 6.0, "mix": 50.0},
    "Vocal Level": {"threshold_db": -22.0, "ratio": 3.0, "attack_ms": 5.0, "release_ms": 80.0, "makeup_db": 3.0, "mix": 100.0},
    "Podcast Level": {"threshold_db": -24.0, "ratio": 4.0, "attack_ms": 5.0, "release_ms": 80.0, "makeup_db": 5.0, "mix": 100.0},
    "Classical Gentle": {"threshold_db": -12.0, "ratio": 1.5, "attack_ms": 40.0, "release_ms": 300.0, "makeup_db": 0.0, "mix": 100.0},
    "Ambient Slow": {"threshold_db": -14.0, "ratio": 1.8, "attack_ms": 60.0, "release_ms": 400.0, "makeup_db": 0.5, "mix": 100.0},
}

LIMITER_WIDGETS = [
    ("gain_db", 0.0, 0.0, 18.0, 0.1),
    ("ceiling_db", -1.0, -6.0, 0.0, 0.1),
    ("lookahead_ms", 5.0, 1.0, 20.0, 0.5),
    ("release_ms", 80.0, 10.0, 500.0, 1.0),
]
LIMITER_PRESETS = {
    "Limit -1 dBTP": {"gain_db": 0.0, "ceiling_db": -1.0},
    "Safe -2 dBTP": {"gain_db": 0.0, "ceiling_db": -2.0},
    "Push +3 dB": {"gain_db": 3.0, "ceiling_db": -1.0},
    "Push +6 dB": {"gain_db": 6.0, "ceiling_db": -1.0},
    "Push +9 dB": {"gain_db": 9.0, "ceiling_db": -1.0},
    "CD -0.3 dBTP": {"gain_db": 0.0, "ceiling_db": -0.3},
    # Genre-voiced presets (see docs/ETUDE-GENRES.md)
    "Transparent -1 dBTP": {"gain_db": 0.0, "ceiling_db": -1.0, "lookahead_ms": 10.0, "release_ms": 150.0},
    "Streaming -1 dBTP": {"gain_db": 0.0, "ceiling_db": -1.0, "lookahead_ms": 5.0, "release_ms": 100.0},
    "Fast EDM": {"gain_db": 0.0, "ceiling_db": -1.0, "lookahead_ms": 3.0, "release_ms": 40.0},
    "Rock Punch": {"gain_db": 0.0, "ceiling_db": -1.0, "lookahead_ms": 4.0, "release_ms": 60.0},
    "Slow Classical": {"gain_db": 0.0, "ceiling_db": -2.0, "lookahead_ms": 10.0, "release_ms": 250.0},
    "Vinyl Safety -3 dBTP": {"gain_db": 0.0, "ceiling_db": -3.0, "lookahead_ms": 7.0, "release_ms": 120.0},
}

IMAGER_WIDGETS = [
    ("width", 100.0, 0.0, 200.0, 1.0),
    ("bass_mono_hz", 0.0, 0.0, 400.0, 1.0),
]
IMAGER_PRESETS = {
    "Natural": {"width": 100.0},
    "Narrow": {"width": 70.0},
    "Wide": {"width": 140.0},
    "Wide + Mono Bass": {"width": 140.0, "bass_mono_hz": 120.0},
    "Mono": {"width": 0.0},
    # Genre-voiced presets (see docs/ETUDE-GENRES.md)
    "Bass Mono 100 Hz": {"width": 100.0, "bass_mono_hz": 100.0},
    "Club Wide": {"width": 125.0, "bass_mono_hz": 100.0},
    "Vocal Focus": {"width": 90.0, "bass_mono_hz": 80.0},
    "Retro Narrow": {"width": 80.0, "bass_mono_hz": 150.0},
    "Ambient Ultra Wide": {"width": 180.0},
    "Ear Wide": {"width": 160.0},
    "Mono Bass 150 Hz": {"width": 100.0, "bass_mono_hz": 150.0},
}

EXCITER_WIDGETS = [
    ("drive_db", 4.0, 0.0, 18.0, 0.1),
    ("mix", 0.0, 0.0, 100.0, 1.0),
    ("focus_hz", 2500.0, 800.0, 12000.0, 10.0),
]
EXCITER_PRESETS = {
    "Off": {"mix": 0.0},
    "Subtle Air": {"drive_db": 4.0, "mix": 15.0, "focus_hz": 3000.0},
    "Bright": {"drive_db": 8.0, "mix": 25.0, "focus_hz": 5000.0},
    "Warm Tape": {"drive_db": 6.0, "mix": 20.0, "focus_hz": 1500.0},
    # Genre-voiced presets (see docs/ETUDE-GENRES.md)
    "Metal Grit": {"drive_db": 10.0, "mix": 20.0, "focus_hz": 4000.0},
    "Vocal Presence": {"drive_db": 6.0, "mix": 15.0, "focus_hz": 3500.0},
    "Lo-Fi Crush": {"drive_db": 14.0, "mix": 30.0, "focus_hz": 1200.0},
    "Cinematic Shimmer": {"drive_db": 5.0, "mix": 18.0, "focus_hz": 8000.0},
    "808 Bite": {"drive_db": 8.0, "mix": 12.0, "focus_hz": 2000.0},
    "Pop Sparkle": {"drive_db": 5.0, "mix": 16.0, "focus_hz": 6500.0},
}


def apply_dynamics(audio: np.ndarray, sample_rate: int, params: dict) -> np.ndarray:
    return compressor(
        audio,
        sample_rate,
        threshold_db=float(params.get("threshold_db", -18.0)),
        ratio=float(params.get("ratio", 2.0)),
        attack_ms=float(params.get("attack_ms", 15.0)),
        release_ms=float(params.get("release_ms", 150.0)),
        makeup_db=float(params.get("makeup_db", 0.0)),
        mix=float(params.get("mix", 100.0)) / 100.0,
    )


def apply_limiter(audio: np.ndarray, sample_rate: int, params: dict) -> np.ndarray:
    return limiter(
        audio,
        sample_rate,
        ceiling_db=float(params.get("ceiling_db", -1.0)),
        lookahead_ms=float(params.get("lookahead_ms", 5.0)),
        release_ms=float(params.get("release_ms", 80.0)),
        gain_db=float(params.get("gain_db", 0.0)),
    )


def apply_imager(audio: np.ndarray, sample_rate: int, params: dict) -> np.ndarray:
    return process_imager(
        audio,
        sample_rate,
        width=float(params.get("width", 100.0)),
        bass_mono_hz=float(params.get("bass_mono_hz", 0.0)),
    )


def apply_exciter(audio: np.ndarray, sample_rate: int, params: dict) -> np.ndarray:
    return process_exciter(
        audio,
        sample_rate,
        drive_db=float(params.get("drive_db", 0.0)),
        mix=float(params.get("mix", 0.0)) / 100.0,
        focus_hz=float(params.get("focus_hz", 2500.0)),
    )


# ---------------------------------------------------------------------------
# Loudness normalization through the limiter
# ---------------------------------------------------------------------------


def limit_to_loudness(
    audio: np.ndarray,
    sample_rate: int,
    target_lufs: float,
    ceiling_db: float = -1.0,
    lookahead_ms: float = 5.0,
    release_ms: float = 80.0,
    max_gain_db: float = 24.0,
) -> tuple[np.ndarray, dict]:
    """Drive a limiter until integrated loudness reaches target_lufs."""
    y = as_2d(audio)
    gain_total = 0.0
    out = y
    for _ in range(6):
        out = limiter(
            y,
            sample_rate,
            ceiling_db=ceiling_db,
            lookahead_ms=lookahead_ms,
            release_ms=release_ms,
            gain_db=gain_total,
        )
        cur = lufs(out, sample_rate)
        err = target_lufs - cur
        if abs(err) < 0.08:
            break
        new_gain = min(max_gain_db, gain_total + err)
        if abs(new_gain - gain_total) < 1e-4:
            break
        gain_total = new_gain
    return out, {
        "gain_db": round(gain_total, 2),
        "achieved_lufs": round(lufs(out, sample_rate), 2),
        "true_peak_db": round(true_peak_db(out, sample_rate), 2),
    }


# ---------------------------------------------------------------------------
# Target helpers
# ---------------------------------------------------------------------------


def profile_from_reference(audio: np.ndarray, sample_rate: int) -> dict:
    """Build a custom mastering target from a reference track."""
    x = as_2d(audio)
    bands = band_levels_db(x, sample_rate)
    st = stereo_stats(x)
    dyn = loudness_range(x, sample_rate)
    return {
        "bands": [float(v) for v in bands],
        "lufs": round(lufs(x, sample_rate), 2),
        "width": float(st["width"]),
        "dynamic_range": float(dyn),
    }


def target_from_name(name: str) -> dict:
    t = GENRE_TARGETS.get(name, GENRE_TARGETS["Universal / Balanced"])
    return {
        "bands": [float(v) for v in t["bands"]],
        "lufs": float(t["lufs"]),
        "width": float(t["width"]),
        "dynamic_range": float(t["dynamic_range"]),
    }
