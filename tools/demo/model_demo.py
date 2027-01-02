#!/usr/bin/env python3
"""Render a short audio demo from the frozen integer model.

Three patches written for this repository (Apache-2.0, no archive bytes) play
one original phrase each, through the same PolyManager the N08 release uses.
Output is dry: parts are joined end to end at the model's own level, with no
normalization, effects or mastering. This is the model, not RTL, silicon or
an original DX7, and it is not a listening verdict.

--oracle runs the same inputs through an external Dexed Mark I wrapper and
records whether each part is byte-identical; such a binary is normally not
the R02 pin, and its sha256 is recorded.

Exit codes: 0 rendered (and identical where compared), 1 a part differs or is
silent, 2 usage. Stdlib-only.
"""

from __future__ import annotations

import argparse
import array
import hashlib
import json
import struct
import sys
import wave
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO / "tools"))

from gf180_dx7 import sysex  # noqa: E402
from gf180_dx7.model.poly import PolyManager  # noqa: E402

RATE = 48000


def op(level, coarse, rates, levels, fine=0, detune=7, vel=2, rs=1):
    return sysex.Operator(
        *rates, *levels, break_point=39, scale_left_depth=0,
        scale_right_depth=0, scale_left_curve=0, scale_right_curve=0,
        rate_scaling=rs, amp_mod_sensitivity=0, key_velocity_sensitivity=vel,
        output_level=level, osc_mode=0, osc_freq_coarse=coarse,
        osc_freq_fine=fine, osc_detune=detune)


def patch(name, ops, algorithm, feedback, pms=0, pmd=0):
    return sysex.Voice(
        ops, 99, 99, 99, 99, 50, 50, 50, 50, algorithm=algorithm,
        feedback=feedback, osc_key_sync=1, lfo_speed=34, lfo_delay=40,
        lfo_pitch_mod_depth=pmd, lfo_amp_mod_depth=0, lfo_key_sync=1,
        lfo_wave=0, lfo_pitch_mod_sensitivity=pms, transpose=24,
        name_bytes=name.encode("ascii").ljust(10))


KEYS = ((96, 30, 22, 55), (99, 82, 0, 0))
TINE = ((99, 50, 30, 60), (99, 60, 0, 0))
RING = ((92, 26, 18, 28), (99, 88, 0, 0))
BASS = ((99, 48, 28, 68), (99, 88, 74, 0))
SNAP = ((99, 62, 35, 65), (99, 72, 40, 0))

# algorithm is the zero-based SysEx value (4 = algorithm 5, 0 = algorithm 1)
PARTS = [
    {"name": "GLASSKEYS", "seconds": 5.5, "voice": patch("GLASSKEYS", [
        op(96, 1, *KEYS), op(76, 1, *KEYS, vel=4),
        op(90, 1, *KEYS, detune=10), op(58, 14, *TINE, vel=5),
        op(88, 1, *KEYS, detune=4), op(70, 1, *KEYS, vel=4)], 4, 5),
     "notes": [(0.1, .9, 50, 84), (.1, .9, 57, 76), (.1, .9, 65, 88),
               (.6, .4, 69, 92), (.85, .5, 72, 96),
               (1.35, .9, 46, 84), (1.35, .9, 57, 72), (1.35, .9, 62, 86),
               (1.85, .4, 65, 92), (2.1, .5, 69, 98),
               (2.6, 1.9, 48, 86), (2.6, 1.9, 55, 76), (2.6, 1.9, 64, 90),
               (3.1, 1.4, 67, 94), (3.35, 1.2, 74, 102)]},
    {"name": "SLOWBELL", "seconds": 7.0, "voice": patch("SLOWBELL", [
        op(92, 1, *RING, vel=1), op(74, 3, *RING, fine=50),
        op(86, 2, *RING, detune=9), op(70, 7, *RING, fine=8),
        op(80, 1, *RING, detune=5), op(66, 2, *RING, fine=76)],
        4, 2, pms=3, pmd=5),
     "notes": [(.05, .5, 74, 90), (.45, .5, 81, 84), (.85, .5, 77, 88),
               (1.25, .5, 86, 96), (1.85, 1.2, 69, 92), (1.85, 1.2, 76, 80),
               (2.4, 1.5, 84, 100)]},
    {"name": "FMBASS 1", "seconds": 5.0, "voice": patch("FMBASS 1", [
        op(99, 1, *BASS, vel=1), op(80, 1, *SNAP, vel=4),
        op(92, 1, *BASS, detune=9), op(74, 2, *SNAP, vel=4),
        op(62, 1, *SNAP), op(66, 3, *SNAP)], 0, 6),
     "notes": [(t * .2 + .05, d, n, v) for t, d, n, v in (
         (0, .3, 38, 104), (2, .12, 38, 82), (3, .12, 50, 96),
         (5, .25, 41, 100), (7, .12, 43, 88), (8, .3, 34, 104),
         (10, .12, 34, 82), (11, .12, 46, 96), (13, .25, 36, 100),
         (15, .12, 48, 92), (16, 1.1, 38, 106), (17, .9, 50, 90))]},
]


def events_text(notes) -> str:
    rows = []
    for start, length, note, velocity in notes:
        rows.append((int(start * RATE), 1, f"note_on {note} {velocity}"))
        rows.append((int((start + length) * RATE), 0, f"note_off {note}"))
    return "\n".join(f"{pos} {cmd}" for pos, _, cmd in sorted(rows)) + "\n"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, required=True,
                        help="WAV path; <out>.json is written beside it")
    parser.add_argument("--oracle", type=Path,
                        help="optional external wrapper to compare against")
    args = parser.parse_args(argv)
    sha = lambda data: hashlib.sha256(data).hexdigest()  # noqa: E731
    pcm, rows, failed = b"", [], False
    for part in PARTS:
        syx = sysex.encode_voice(part["voice"])
        voice = sysex.decode_voice(syx)
        if voice.anomalies:
            raise SystemExit(f"{part['name']}: {voice.anomalies}")
        events = events_text(part["notes"])
        data = PolyManager([voice]).render(events, part["seconds"])
        peak = max(map(abs, array.array("f", data)))
        row = {"patch": part["name"], "origin": "original, Apache-2.0",
               "voice_sha256": sha(syx), "events_sha256": sha(events.encode()),
               "seconds": part["seconds"], "pcm_f32le_sha256": sha(data),
               "peak_abs": peak, "oracle": "NOT_RUN"}
        failed |= not 1e-3 < peak <= 1.0
        if args.oracle:
            from oracle_rebuild_check import render
            other = render([str(args.oracle.resolve())], syx, events,
                           part["seconds"])
            row["oracle"] = "IDENTICAL" if other == data else "DIFFERENT"
            failed |= other != data
        rows.append(row)
        pcm += data
        print(f"{part['name']}: peak {peak:.3f}, oracle {row['oracle']}")
    samples = struct.unpack(f"<{len(pcm) // 4}f", pcm)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(args.out), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(RATE)
        wav.writeframes(struct.pack(f"<{len(samples)}h", *(
            max(-32768, min(32767, round(s * 32767))) for s in samples)))
    Path(f"{args.out}.json").write_text(json.dumps({
        "schema": "gf180-dx7.model-demo/1",
        "scope": "Frozen integer model, dry, no normalization. Not RTL, not "
                 "silicon, not original-DX7 fidelity, no listening verdict.",
        "pcm_f32le_sha256": sha(pcm), "wav_sha256": sha(args.out.read_bytes()),
        "samples": len(samples), "sample_rate": RATE,
        "oracle_binary_sha256": sha(args.oracle.read_bytes())
        if args.oracle else None, "parts": rows}, indent=2) + "\n",
        encoding="utf-8")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
