"""ComfyUI nodes for OpenMastering — an open-source, local mastering suite.

Node layout mirrors the reference ComfyUI-Ozone12 pack (per-module nodes with
real widgets + presets, a global mastering node, a level meter with live
player, an A/B compare player, an analyzer) but every processor is implemented
locally with open-source DSP (numpy/scipy) — no iZotope plugin is required.
"""

from __future__ import annotations

import json
import math
import os
import uuid
import wave as pywave

import numpy as np
import torch
from PIL import Image, ImageDraw, ImageFont
from typing_extensions import override

from comfy_api.latest import ComfyExtension, IO

from . import om_assistant as asst
from . import om_engine as eng
from .om_assistant import REFERENCE_TARGET


def _json_safe(value):
    if isinstance(value, np.generic):
        return value.item()
    return value


def _label(name: str) -> str:
    text = name.replace("_", " ").strip().title()
    return (
        text.replace("Db", "dB")
        .replace("Hz", "Hz")
        .replace("Ms", "ms")
        .replace("Q", "Q")
    )


def _apply_to_batch(waveform: torch.Tensor, sample_rate: int, fn):
    """Run fn([C, S]) on each batch item; return stacked tensor + per-run outputs."""
    outs = []
    extra = []
    for i in range(waveform.shape[0]):
        x = waveform[i].float().cpu().numpy()
        y, info = fn(x)
        outs.append(torch.from_numpy(np.ascontiguousarray(y)))
        extra.append(info)
    return torch.stack(outs, dim=0), extra


# ---------------------------------------------------------------------------
# Per-module nodes (real widgets + preset dropdown + Preset On)
# ---------------------------------------------------------------------------


def _make_module_node(key: str, node_id: str, display: str, widgets, presets, apply, description):
    specs = [
        {"name": n, "default": float(d), "min": float(lo), "max": float(hi), "step": float(st)}
        for (n, d, lo, hi, st) in widgets
    ]

    class ModuleNode(IO.ComfyNode):
        MODULE_KEY = key
        PARAM_SPECS = specs
        PRESETS = presets
        APPLY = staticmethod(apply)

        @classmethod
        def define_schema(cls):
            inputs = [IO.Audio.Input("audio", tooltip="Audio to process.")]
            for m in cls.PARAM_SPECS:
                unit = ""
                if m["name"].endswith("_db"):
                    unit = " dB"
                elif m["name"].endswith("_hz"):
                    unit = " Hz"
                elif m["name"].endswith("_ms"):
                    unit = " ms"
                elif m["name"].endswith("_pct") or m["name"] == "mix":
                    unit = " %"
                inputs.append(
                    IO.Float.Input(
                        m["name"],
                        display_name=_label(m["name"]),
                        default=m["default"],
                        min=m["min"],
                        max=m["max"],
                        step=m["step"],
                        tooltip=f"{_label(m['name'])}{unit}",
                    )
                )
            inputs.append(
                IO.Combo.Input(
                    "preset",
                    options=[""] + list(cls.PRESETS.keys()),
                    default="",
                    tooltip=(
                        "Built-in preset. Needs 'Preset On' to take over the manual "
                        "sliders."
                    ),
                )
            )
            inputs.append(
                IO.Boolean.Input(
                    "preset_enabled",
                    display_name="Preset On",
                    default=False,
                    tooltip=(
                        "ON: the selected preset takes over (manual settings are "
                        "ignored). OFF: manual settings apply."
                    ),
                )
            )
            return IO.Schema(
                node_id=cls.NODE_ID,
                display_name=display,
                category="audio/vst/openmastering",
                description=description,
                inputs=inputs,
                outputs=[
                    IO.Audio.Output("audio", tooltip="Processed audio."),
                    IO.String.Output("info", tooltip="JSON summary of the processing run."),
                ],
            )

        @classmethod
        def _resolved_params(cls, preset, preset_enabled, widgets) -> tuple[dict, dict]:
            params = {m["name"]: m["default"] for m in cls.PARAM_SPECS}
            applied_preset = None
            if preset_enabled and preset and preset in cls.PRESETS:
                params.update(cls.PRESETS[preset])
                applied_preset = preset
            else:
                for m in cls.PARAM_SPECS:
                    if m["name"] in widgets and widgets[m["name"]] is not None:
                        params[m["name"]] = float(widgets[m["name"]])
            return params, {"preset": applied_preset, "manual": applied_preset is None}

        @classmethod
        def execute(cls, audio, preset, preset_enabled=False, **widgets) -> IO.NodeOutput:
            if audio is None:
                raise ValueError(f"{cls.NODE_ID}: input audio is None")
            params, meta = cls._resolved_params(preset, preset_enabled, widgets)
            waveform = audio["waveform"].float().cpu()
            sample_rate = int(audio["sample_rate"])
            out, infos = _apply_to_batch(
                waveform,
                sample_rate,
                lambda x: (
                    cls.APPLY(x, sample_rate, params),
                    {"params": params, **meta},
                ),
            )
            summary = {
                "engine": "OpenMastering (open source)",
                "module": cls.MODULE_KEY,
                "sample_rate": sample_rate,
                "runs": infos,
            }
            return IO.NodeOutput(
                {"waveform": out, "sample_rate": sample_rate},
                json.dumps(summary, default=_json_safe, indent=1),
            )

    ModuleNode.NODE_ID = node_id
    ModuleNode.__name__ = node_id
    return ModuleNode


OpenMasteringEQ = _make_module_node(
    "eq",
    "OpenMasteringEQ",
    "Open Mastering EQ",
    eng.EQ_WIDGETS,
    eng.EQ_PRESETS,
    eng.process_eq,
    "Open-source zero-phase parametric EQ: high-pass + low shelf + 2 bells + "
    "high shelf, with built-in presets.",
)
OpenMasteringDynamics = _make_module_node(
    "dynamics",
    "OpenMasteringDynamics",
    "Open Mastering Dynamics",
    eng.DYN_WIDGETS,
    eng.DYN_PRESETS,
    eng.apply_dynamics,
    "Open-source stereo-linked bus compressor (threshold, ratio, attack, "
    "release, makeup, mix).",
)
OpenMasteringLimiter = _make_module_node(
    "limiter",
    "OpenMasteringLimiter",
    "Open Mastering Limiter",
    eng.LIMITER_WIDGETS,
    eng.LIMITER_PRESETS,
    eng.apply_limiter,
    "Open-source look-ahead brickwall limiter with 4x oversampled true-peak "
    "detection (input gain, ceiling dBTP, look-ahead, release).",
)
OpenMasteringImager = _make_module_node(
    "imager",
    "OpenMasteringImager",
    "Open Mastering Imager",
    eng.IMAGER_WIDGETS,
    eng.IMAGER_PRESETS,
    eng.apply_imager,
    "Open-source stereo width (mid/side) imager with optional mono bass.",
)
OpenMasteringExciter = _make_module_node(
    "exciter",
    "OpenMasteringExciter",
    "Open Mastering Exciter",
    eng.EXCITER_WIDGETS,
    eng.EXCITER_PRESETS,
    eng.apply_exciter,
    "Open-source high-band harmonic exciter (soft saturation on a high-passed "
    "copy).",
)


# ---------------------------------------------------------------------------
# Auto mastering (the local "AI" assistant)
# ---------------------------------------------------------------------------


def _modules_view(info: dict) -> dict:
    return {
        "preset": info.get("target"),
        "bypassed": False,
        "modules": [
            {
                "section": m.get("section"),
                "enabled": bool(m.get("enabled")),
                "params": m.get("params", 0),
                "rms": m.get("rms"),
                "crest": m.get("crest"),
            }
            for m in info.get("modules", [])
        ],
    }


class OpenMasteringAuto(IO.ComfyNode):
    """Local auto mastering: analysis + target matching + automatic chain."""

    @classmethod
    def define_schema(cls):
        targets = list(eng.GENRE_TARGETS.keys()) + [REFERENCE_TARGET]
        return IO.Schema(
            node_id="OpenMasteringAuto",
            display_name="Open Mastering Auto (AI)",
            category="audio/vst/openmastering",
            description=(
                "Local, open-source replacement for an AI mastering assistant. "
                "Analyses the track (BS.1770-4 loudness, true peak, octave-band "
                "tone, stereo width, short-term loudness range), compares it to a "
                "genre target or a reference track, then builds and runs a full "
                "mastering chain: high-pass -> matching EQ -> glue compression -> "
                "stereo width -> true-peak limiter to the loudness target. "
                "Everything runs locally; no plugin or network is used.\n\n"
                "Connect a reference track and pick 'Reference audio' to match "
                "your own target (like a custom Master Assistant target)."
            ),
            inputs=[
                IO.Audio.Input("audio", tooltip="Mix to master."),
                IO.Audio.Input(
                    "reference",
                    optional=True,
                    tooltip="Optional reference track (used when target = 'Reference audio').",
                ),
                IO.Combo.Input(
                    "target",
                    options=targets,
                    default="Universal / Balanced",
                    tooltip="Genre target (tonal balance, width, dynamics, loudness).",
                ),
                IO.Float.Input(
                    "target_lufs",
                    display_name="Loudness Override (LUFS)",
                    default=0.0,
                    min=-30.0,
                    max=0.0,
                    step=0.5,
                    tooltip=(
                        "0 = use the genre target loudness from 'target'. "
                        "Set -30..-5 to force a loudness (e.g. -14 streaming, -9 loud)."
                    ),
                ),
                IO.Boolean.Input(
                    "reference_loudness",
                    display_name="Use Reference Loudness",
                    default=False,
                    tooltip="When matching a reference audio, also copy its loudness target.",
                ),
                IO.Float.Input(
                    "ceiling_db",
                    display_name="True Peak Ceiling (dBTP)",
                    default=-1.0,
                    min=-6.0,
                    max=0.0,
                    step=0.1,
                    tooltip="Maximum inter-sample true peak of the master.",
                ),
                IO.Float.Input(
                    "intensity",
                    display_name="Intensity",
                    default=100.0,
                    min=0.0,
                    max=100.0,
                    step=1.0,
                    tooltip="Strength of the tonal / dynamics / width correction (0 = no correction).",
                ),
                IO.Float.Input(
                    "amount",
                    display_name="Amount",
                    default=100.0,
                    min=0.0,
                    max=100.0,
                    step=1.0,
                    tooltip="Parallel wet/dry mix: 100% = mastered, 0% = original.",
                ),
            ],
            outputs=[
                IO.Audio.Output("audio", tooltip="Mastered audio."),
                IO.String.Output("info", tooltip="JSON report (analysis, plan, output metrics)."),
            ],
        )

    @classmethod
    def execute(
        cls,
        audio=None,
        reference=None,
        target="Universal / Balanced",
        target_lufs=0.0,
        reference_loudness=False,
        ceiling_db=-1.0,
        intensity=100.0,
        amount=100.0,
    ) -> IO.NodeOutput:
        if audio is None:
            raise ValueError("OpenMasteringAuto: input audio is None")
        waveform = audio["waveform"].float().cpu()
        sample_rate = int(audio["sample_rate"])
        ref_wav = None
        if reference is not None:
            ref_wav = reference["waveform"].float().cpu()[0].numpy()
        outputs = []
        infos = []
        for i in range(waveform.shape[0]):
            y, info = asst.auto_master(
                waveform[i].numpy(),
                sample_rate,
                target_name=target,
                reference=ref_wav,
                target_lufs=float(target_lufs) if abs(float(target_lufs)) > 1e-6 else None,
                ceiling_db=float(ceiling_db),
                intensity=float(intensity),
                amount=float(amount),
                use_reference_loudness=bool(reference_loudness),
            )
            outputs.append(torch.from_numpy(y))
            infos.append(info)
        summary = {
            "engine": "OpenMastering (open source, local)",
            "sample_rate": sample_rate,
            "runs": infos,
            "warnings": [w for info in infos for w in info.get("warnings", [])],
        }
        ui = {"om_modules": [_modules_view(info) for info in infos]}
        return IO.NodeOutput(
            {"waveform": torch.stack(outputs, dim=0), "sample_rate": sample_rate},
            json.dumps(summary, default=_json_safe, indent=1),
            ui=ui,
        )


class OpenMasteringAnalyze(IO.ComfyNode):
    """Sonic analysis of a track (basis of the auto-mastering plan)."""

    @classmethod
    def define_schema(cls):
        return IO.Schema(
            node_id="OpenMasteringAnalyze",
            display_name="Open Mastering Analyzer",
            category="audio/vst/openmastering",
            description=(
                "Measures integrated loudness (LUFS), true peak, crest, loudness "
                "range, octave-band tonal balance and stereo width. Outputs a JSON "
                "profile and a readable report — the same analysis the auto-master "
                "assistant uses."
            ),
            inputs=[
                IO.Audio.Input("audio", tooltip="Audio to analyze."),
                IO.Combo.Input(
                    "target",
                    options=list(eng.GENRE_TARGETS.keys()),
                    default="Universal / Balanced",
                    tooltip="Genre target to compare against in the report.",
                ),
            ],
            outputs=[
                IO.String.Output("profile_json", tooltip="Measured profile as JSON."),
                IO.String.Output("report", tooltip="Readable analysis + comparison report."),
            ],
        )

    @classmethod
    def execute(cls, audio, target) -> IO.NodeOutput:
        if audio is None:
            raise ValueError("OpenMasteringAnalyze: input audio is None")
        waveform = audio["waveform"].float().cpu()
        sample_rate = int(audio["sample_rate"])
        profile = eng.analyze(waveform[0].numpy(), sample_rate)
        tgt = eng.target_from_name(target)
        src_bands = [profile["bands_db"][str(fc)] for fc in eng.BAND_CENTERS]
        diffs = {str(fc): round(t - s, 2) for fc, t, s in zip(eng.BAND_CENTERS, tgt["bands"], src_bands)}
        report = (
            asst.analyze_report(profile)
            + f"\nTarget             : {target} (target loudness {tgt['lufs']:.1f} LUFS, "
            f"width {tgt['width']:.2f}, dynamic range {tgt['dynamic_range']:.1f} LU)"
            + "\nTarget delta (dB)  : "
            + "  ".join(f"{k}:{v:+.1f}" for k, v in diffs.items())
        )
        payload = {
            "engine": "OpenMastering (open source, local)",
            "sample_rate": sample_rate,
            "profile": profile,
            "target": target,
            "target_profile": tgt,
            "band_delta_db": diffs,
        }
        return IO.NodeOutput(
            json.dumps(payload, default=_json_safe, indent=1),
            report,
        )


# ---------------------------------------------------------------------------
# Level meter (image + live in-node player) and A/B compare (unchanged API
# names so the shared frontend widgets work)
# ---------------------------------------------------------------------------


def _save_temp_wav(audio: dict, prefix: str) -> dict:
    import folder_paths

    waveform = audio["waveform"].float().cpu().numpy()
    sr = int(audio["sample_rate"])
    wav = waveform[0]
    if wav.ndim != 2:
        wav = wav.reshape(1, -1)
    channels = wav.shape[0]
    samples = np.clip(np.round(wav * 32767.0), -32768, 32767).astype(np.int16)
    interleaved = samples.T.reshape(-1) if channels > 1 else samples[0]
    temp_dir = folder_paths.get_temp_directory()
    os.makedirs(temp_dir, exist_ok=True)
    filename = f"{prefix}_{uuid.uuid4().hex[:8]}.wav"
    path = os.path.join(temp_dir, filename)
    with pywave.open(path, "wb") as f:
        f.setnchannels(channels)
        f.setsampwidth(2)
        f.setframerate(sr)
        f.writeframes(interleaved.tobytes())
    return {"filename": filename, "subfolder": "", "type": "temp"}


def _db_fs(value: float) -> float:
    if value <= 1e-9:
        return -120.0
    return 20.0 * math.log10(value)


def _level_color(db: float) -> tuple[int, int, int]:
    if db < -18:
        return (64, 224, 96)
    if db < -6:
        return (240, 224, 64)
    return (240, 80, 80)


def _render_level_meter(wav: np.ndarray, mode: str, bars: int, meter_h: int):
    channels = min(wav.shape[0], 2)
    left, right, top, bottom = 46, 14, 20, 28
    gap = 28
    bar_w, gap_w = 5, 1
    width = left + bars * (bar_w + gap_w) + right
    height = top + channels * (meter_h + gap) + bottom
    img = Image.new("RGB", (width, height), (26, 28, 32))
    d = ImageDraw.Draw(img)
    try:
        font = ImageFont.load_default(size=13)
    except TypeError:
        font = ImageFont.load_default()

    show_peak = mode in ("Peak", "Peak & RMS")
    show_rms = mode in ("RMS", "Peak & RMS")

    summaries = []
    for c in range(channels):
        base_y = top + c * (meter_h + gap)
        label = ("L", "R")[c] if channels == 2 else "M"
        d.text((6, base_y + 2), label, fill=(220, 220, 220), font=font)

        for db in (-60, -48, -36, -24, -12, 0):
            frac = (db + 60.0) / 60.0
            y = base_y + meter_h - frac * meter_h
            d.line([(left, y), (width - right, y)], fill=(52, 56, 62))
            d.text((left - 34, y - 8), f"{db}", fill=(170, 170, 170), font=font)

        chunk = max(1, wav.shape[1] // bars)
        peak_hold = 0.0
        track_peak = 0.0
        track_rms = 0.0
        for i in range(bars):
            seg = wav[c, i * chunk : (i + 1) * chunk]
            rms = float(np.sqrt(np.mean(np.square(seg)))) if seg.size else 0.0
            peak = float(np.max(np.abs(seg))) if seg.size else 0.0
            track_peak = max(track_peak, peak)
            track_rms = max(track_rms, rms)
            peak_hold = max(peak_hold, peak)
            x0 = left + i * (bar_w + gap_w)
            if show_rms:
                frac = max(0.0, min(1.0, (_db_fs(rms) + 60.0) / 60.0))
                bar_h = max(1, int(frac * (meter_h - 6)))
                d.rectangle(
                    [x0, base_y + meter_h - bar_h - 3, x0 + bar_w, base_y + meter_h - 3],
                    fill=_level_color(_db_fs(rms)),
                )
            if show_peak:
                frac = max(0.0, min(1.0, (_db_fs(peak) + 60.0) / 60.0))
                py = base_y + meter_h - int(frac * (meter_h - 6)) - 5
                d.rectangle([x0, py, x0 + bar_w, py + 2], fill=(255, 255, 255))
        hold_frac = max(0.0, min(1.0, (_db_fs(peak_hold) + 60.0) / 60.0))
        hold_y = base_y + meter_h - hold_frac * meter_h
        d.line([(left, hold_y), (width - right, hold_y)], fill=(255, 130, 130), width=1)

        summaries.append(
            f"{label} | Peak: {_db_fs(track_peak):.1f} dB | RMS: {_db_fs(track_rms):.1f} dB"
        )

    arr = np.asarray(img, dtype=np.float32) / 255.0
    return arr, " | ".join(summaries)


class OpenMasteringLevelMeter(IO.ComfyNode):
    """Renders a peak/RMS level meter of the audio as an image."""

    @classmethod
    def define_schema(cls):
        return IO.Schema(
            node_id="OpenMasteringLevelMeter",
            display_name="Open Mastering Level Meter",
            category="audio/vst/openmastering",
            description=(
                "Renders a level meter (peak/RMS history per channel) of the audio "
                "as an image and passes the audio through unchanged. Wire the image "
                "to Preview Image. Also embeds a live player with an animated meter."
            ),
            inputs=[
                IO.Audio.Input("audio", tooltip="Audio to visualize."),
                IO.Combo.Input(
                    "mode",
                    options=["Peak & RMS", "Peak", "RMS"],
                    default="Peak & RMS",
                    tooltip="Which level to draw.",
                ),
                IO.Int.Input(
                    "bars",
                    default=120,
                    min=16,
                    max=512,
                    tooltip="Number of time chunks (bars) to draw.",
                ),
                IO.Int.Input(
                    "height",
                    default=140,
                    min=60,
                    max=400,
                    advanced=True,
                    tooltip="Height of each channel meter in pixels.",
                ),
            ],
            outputs=[
                IO.Image.Output("visualization", tooltip="Level meter image. Wire to Preview Image."),
                IO.Audio.Output("audio", tooltip="Input audio passed through unchanged."),
                IO.String.Output("levels", tooltip="Peak/RMS levels per channel in dBFS."),
            ],
        )

    @classmethod
    def execute(cls, audio, mode, bars, height) -> IO.NodeOutput:
        if audio is None:
            raise ValueError("OpenMasteringLevelMeter: input audio is None")
        waveform = audio["waveform"].float().cpu().numpy()
        images = []
        summaries = []
        sample_rate = int(audio["sample_rate"])
        for wav in waveform:
            arr, summary = _render_level_meter(wav, mode, int(bars), int(height))
            images.append(torch.from_numpy(arr))
            summaries.append(summary)
        ui = {
            "om_meter": [
                {
                    "file": _save_temp_wav(audio, "om_meter"),
                    "sample_rate": sample_rate,
                    "duration": round(waveform.shape[-1] / sample_rate, 3),
                }
            ]
        }
        return IO.NodeOutput(torch.stack(images, dim=0), audio, "\n".join(summaries), ui=ui)


class OpenMasteringABCompare(IO.ComfyNode):
    """A/B compare: player with two tracks switched from the node widget."""

    @classmethod
    def define_schema(cls):
        return IO.Schema(
            node_id="OpenMasteringABCompare",
            display_name="Open Mastering A/B Compare",
            category="audio/vst/openmastering",
            description=(
                "Loads two audios into the embedded player and lets you switch "
                "between track A and track B at any moment, even during playback. "
                "The audio output is track A (or B if A is not connected)."
            ),
            inputs=[
                IO.Audio.Input("audio_a", tooltip="Track A (e.g. dry audio)."),
                IO.Audio.Input("audio_b", tooltip="Track B (e.g. mastered audio)."),
            ],
            outputs=[
                IO.Audio.Output("audio", tooltip="Track A (or track B if A is not connected)."),
                IO.String.Output("info", tooltip="Which track is being output."),
            ],
        )

    @classmethod
    def execute(cls, audio_a, audio_b) -> IO.NodeOutput:
        if audio_a is None and audio_b is None:
            raise ValueError("OpenMasteringABCompare: both inputs are None")
        chosen, label = (audio_a, "A") if audio_a is not None else (audio_b, "B")
        info = f"Output: track {label} (switch A/B in the node's player)"
        ui = {
            "om_ab": [
                {
                    "a": _save_temp_wav(audio_a, "om_ab_a") if audio_a is not None else None,
                    "b": _save_temp_wav(audio_b, "om_ab_b") if audio_b is not None else None,
                }
            ]
        }
        return IO.NodeOutput(chosen, info, ui=ui)


MODULE_NODES = [
    OpenMasteringEQ,
    OpenMasteringDynamics,
    OpenMasteringLimiter,
    OpenMasteringImager,
    OpenMasteringExciter,
]


class OpenMasteringExtension(ComfyExtension):
    @override
    async def get_node_list(self) -> list[type[IO.ComfyNode]]:
        return [
            OpenMasteringAuto,
            OpenMasteringAnalyze,
            OpenMasteringLevelMeter,
            OpenMasteringABCompare,
            *MODULE_NODES,
        ]


async def comfy_entrypoint() -> OpenMasteringExtension:
    return OpenMasteringExtension()
