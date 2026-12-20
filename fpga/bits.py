"""What the host side needs: one recording -> the circuit's input bits, the circuit's votes in plain Python,
and the bits packed into 32-bit words for the FPGA. The same steps as voice/circuit.js."""
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "voice"))
import features as F  # noqa: E402


def line_up(clip):
    "Slide a clip so its sound starts 0.2 s in (line_up in voice/train.py)."
    level = np.sqrt((clip.reshape(50, 320) ** 2).mean(1))
    loud = level > max(3 * np.percentile(level, 10), .08 * level.max())
    start = np.flatnonzero(loud[:-1] & loud[1:])
    return np.roll(clip, 3200 - start[0] * 320) if start.size else clip


def voice_bits(wav, name="voice_en"):
    "A one-second 16 kHz WAV -> the 3,840 input bits, using the settings saved next to the circuit."
    f = json.load(open(ROOT / f"etched_{name}_features.json"))
    F.STARTS = np.array(f["frame_starts"])
    clip = line_up(np.clip(F.read(wav), -1, 1))
    clips = F.even_volume([clip]) if f.get("even_volume") else np.array([clip])
    return F.to_bits(F.log_mel(clips), f)[0].astype(int).tolist()


def load_circuit(name):
    c = json.load(open(ROOT / f"etched_{name}_circuit.json"))
    layers = [[None] * n for n in c["layer_sizes"]]
    for g in c["gates"]:
        layers[g["layer"]][g["index"]] = (g["gate"], g["a"], g["b"])
    classes = c.get("classes", [str(d) for d in range(len(layers[-1]) // c["group_size"])])
    return c, layers, classes


def votes(layers, group, bits):
    "The frozen circuit in plain Python (circuit_votes in voice/train.py)."
    for layer in layers:
        bits = [(g >> (3 - 2 * bits[a] - bits[b])) & 1 for g, a, b in layer]
    return [sum(bits[i:i + group]) for i in range(0, len(bits), group)]


def pack(bits):
    "Input bit 32*w + j goes to bit j of word w."
    return [sum(b << j for j, b in enumerate(bits[w:w + 32])) for w in range(0, len(bits), 32)]
