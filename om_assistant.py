"""OpenMastering Master Assistant — local automatic mastering.

The assistant analyses the input audio (loudness, true peak, octave-band
tonal balance, stereo width, short-term loudness range), compares it with a
target (a built-in genre profile or a reference track) and builds a mastering
chain automatically:

    high-pass -> matching EQ -> glue compression -> stereo width -> limiter

The loudness target is reached through the limiter (iterative gain). Every
step is deterministic, local and open source: no plugin, no network, no
proprietary model.
"""

from __future__ import annotations

import numpy as np

try:
    from . import om_engine as eng
except ImportError:  # standalone test
    import om_engine as eng

REFERENCE_TARGET = "Reference audio (use reference input)"

MODULE_LABELS = {
    "eq": "EQ",
    "dynamics": "Dynamics",
    "imager": "Imager",
    "limiter": "Limiter",
}


def _record(modules, section, enabled, params, before, after):
    modules.append(
        {
            "section": section,
            "enabled": bool(enabled),
            "params": int(params),
            "rms": round(eng.rms_db(after) - eng.rms_db(before), 2),
            "crest": round(eng.crest_db(after) - eng.crest_db(before), 2),
        }
    )


def analyze_report(profile: dict) -> str:
    """Human-readable summary of an analysis profile."""
    st = profile.get("stereo", {})
    lines = [
        f"Integrated loudness : {profile['lufs']:.1f} LUFS",
        f"True peak          : {profile['true_peak_db']:.2f} dBTP",
        f"Peak / RMS / crest : {profile['peak_db']:.2f} / {profile['rms_db']:.2f} / {profile['crest_db']:.2f} dB",
        f"Loudness range     : {profile['loudness_range']:.1f} LU",
        f"Stereo             : corr {st.get('correlation', 1.0):+.2f}, "
        f"width {st.get('width', 0.0):.2f} (S/M {st.get('side_mid_db', -120.0):+.1f} dB)",
        "Octave bands (dB rel. 1 kHz): "
        + "  ".join(f"{k}:{v:+.1f}" for k, v in profile.get("bands_db", {}).items()),
    ]
    return "\n".join(lines)


def auto_master(
    audio: np.ndarray,
    sample_rate: int,
    target_name: str = "Universal / Balanced",
    reference: np.ndarray | None = None,
    target_lufs: float | None = None,
    ceiling_db: float = -1.0,
    intensity: float = 100.0,
    amount: float = 100.0,
    use_reference_loudness: bool = False,
) -> tuple[np.ndarray, dict]:
    """Run the full local auto-mastering chain. Returns (audio [C, S], info)."""
    x = eng.as_2d(audio)
    n = x.shape[-1]
    warnings: list[str] = []
    intensity01 = float(np.clip(intensity / 100.0, 0.0, 1.0))
    amount01 = float(np.clip(amount / 100.0, 0.0, 1.0))

    if x.size == 0:
        raise ValueError("OpenMastering: input audio is empty")

    src = eng.analyze(x, sample_rate)

    # ---- Target selection -------------------------------------------------
    using_reference = target_name == REFERENCE_TARGET
    if using_reference:
        if reference is None:
            warnings.append(
                "Reference target selected but no reference audio is connected "
                "-> fallback to 'Universal / Balanced'."
            )
            using_reference = False
            target_name = "Universal / Balanced"
    if using_reference:
        ref = eng.as_2d(reference)
        target = eng.profile_from_reference(ref, sample_rate)
    else:
        target = eng.target_from_name(target_name)

    if using_reference and use_reference_loudness:
        target_lufs = target["lufs"]
    if target_lufs is not None:
        target["lufs"] = float(np.clip(target_lufs, -30.0, -5.0))

    # ---- Plan -------------------------------------------------------------
    src_bands = np.array([src["bands_db"][str(fc)] for fc in eng.BAND_CENTERS])
    tgt_bands = np.array(target["bands"], dtype=np.float64)
    max_eq = 5.0 * intensity01
    eq_curve = np.clip(tgt_bands - src_bands, -max_eq, max_eq)
    # Bands above Nyquist (e.g. 16 kHz at 22.05 kHz sample rate) are not corrected.
    nyq = sample_rate / 2.0
    for i, fc in enumerate(eng.BAND_CENTERS):
        if fc / np.sqrt(2.0) >= nyq:
            eq_curve[i] = 0.0
    eq_count = int(np.sum(np.abs(eq_curve) > 0.25)) + 1  # +1 for the high-pass

    # Dynamics: compress only when the mix is more dynamic than the target.
    excess_dyn = max(0.0, src["loudness_range"] - target["dynamic_range"])
    ratio = 1.0 + min(1.8, 0.4 * excess_dyn) * intensity01
    dyn_enabled = ratio > 1.06 and intensity01 > 0.0
    threshold_db = src["rms_db"] + 3.0
    attack_ms = 20.0
    release_ms = 180.0

    # Stereo width: move the side/mid ratio toward the target.
    stereo_ok = x.shape[0] >= 2
    cur_width = src["stereo"]["width"]
    tgt_width = float(target["width"])
    if stereo_ok and cur_width > 1e-3 and tgt_width > 0.0 and intensity01 > 0.0:
        ratio_w = float(np.clip(tgt_width / cur_width, 0.5, 1.8))
        side_gain = 1.0 + (ratio_w - 1.0) * intensity01
    else:
        side_gain = 1.0
    imager_enabled = abs(side_gain - 1.0) > 0.03

    # ---- Processing -------------------------------------------------------
    modules: list[dict] = []
    cur = x.copy()

    # 1. EQ (high-pass + matching curve)
    before = cur
    y = eng.highpass(cur, sample_rate, 24.0, order=2)
    y = eng.apply_match_eq(y, sample_rate, eq_curve)
    _record(modules, "eq", True, eq_count, before, y)
    cur = y

    # 2. Dynamics
    before = cur
    if dyn_enabled:
        cur = eng.compressor(
            cur,
            sample_rate,
            threshold_db=threshold_db,
            ratio=ratio,
            attack_ms=attack_ms,
            release_ms=release_ms,
            makeup_db=0.0,
            mix=1.0,
        )
    _record(modules, "dynamics", dyn_enabled, 4 if dyn_enabled else 0, before, cur)

    # 3. Imager
    before = cur
    if imager_enabled:
        cur = eng.process_imager(cur, sample_rate, width=side_gain * 100.0)
    _record(modules, "imager", imager_enabled, 2 if imager_enabled else 0, before, cur)

    # 4. Limiter + loudness target
    before = cur
    cur, lim_info = eng.limit_to_loudness(
        cur, sample_rate, target["lufs"], ceiling_db=float(ceiling_db)
    )
    _record(modules, "limiter", True, 3, before, cur)

    # ---- Parallel wet/dry amount -----------------------------------------
    if amount01 < 1.0:
        m = min(cur.shape[-1], n)
        out = x.copy()
        out[:, :m] = (1.0 - amount01) * x[:, :m] + amount01 * cur[:, :m]
    else:
        out = cur

    out_profile = eng.analyze(out, sample_rate)

    info = {
        "engine": "OpenMastering (open source, local)",
        "target": target_name,
        "preset": target_name,
        "loudness_target": round(float(target["lufs"]), 2),
        "ceiling_db": float(ceiling_db),
        "intensity": float(intensity),
        "amount": float(amount),
        "sample_rate": sample_rate,
        "analysis_in": src,
        "analysis_target": target,
        "analysis_out": out_profile,
        "eq_gains_db": {
            str(fc): round(float(g), 2)
            for fc, g in zip(eng.BAND_CENTERS, eq_curve)
        },
        "dynamics": {
            "enabled": dyn_enabled,
            "threshold_db": round(threshold_db, 2) if dyn_enabled else None,
            "ratio": round(ratio, 2) if dyn_enabled else 1.0,
            "attack_ms": attack_ms if dyn_enabled else None,
            "release_ms": release_ms if dyn_enabled else None,
        },
        "imager": {
            "enabled": imager_enabled,
            "side_gain": round(side_gain, 3),
            "width_pct": round(side_gain * 100.0, 1),
            "target_width": round(tgt_width, 3),
            "input_width": round(cur_width, 3),
        },
        "limiter": lim_info,
        "modules": modules,
        "warnings": warnings,
    }
    return out.astype(np.float32), info
