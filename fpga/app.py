"""Run an Etched circuit on a real cloud FPGA with Manhattan Reasoning Gym (mrg).

    python3 fpga/make_verilog.py voice_en       # once: circuit JSON -> fpga/build/etched_voice_en.v
    mrg run fpga/app.py                         # build, program a board, hear the clips in voice/clips_en
    mrg reset                                   # free the board when you are done

Other circuits and your own recordings (one second, 16 kHz, mono WAV):

    ETCHED_CIRCUIT=voice mrg run fpga/app.py                    # the Nepali circuit
    ETCHED_CIRCUIT=digits mrg run fpga/app.py                   # the digit circuit, on random 8 x 8 drawings
    ETCHED_WAVS="me/left.wav me/slow.wav" mrg run fpga/app.py   # your own clips

For each clip the host does the sound processing (the part before the bits, which still uses
decimal numbers), sends the 3,840 bits to the board, and reads back the votes the gates counted.
It checks every vote against the plain-Python circuit.
"""
import os
import random
import sys
import time
from pathlib import Path

import manhattan_reasoning_gym as mrg

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bits as B  # noqa: E402
from make_verilog import SIZE_WORD, STATUS_WORD, VOTES_WORD  # noqa: E402

NAME = os.environ.get("ETCHED_CIRCUIT", "voice_en")
DESIGN = Path(__file__).resolve().parent / "build" / f"etched_{NAME}.v"
if not DESIGN.exists():
    sys.exit(f"{DESIGN.name} is missing: run  python3 fpga/make_verilog.py {NAME}  first")


class Regs(mrg.RegisterMap):
    "Byte addresses: word n => 4*n."
    BITS = 0x000            # input bits, 32 per word
    SIZE = 4 * SIZE_WORD    # number of input bits
    READY = 4 * STATUS_WORD # 1 when the votes match the current bits
    VOTES = 4 * VOTES_WORD  # votes for class c at VOTES + 4*c


app = mrg.cloud.App(f"etched_{NAME}", design=str(DESIGN), registers=Regs)


@app.local_entrypoint()
def main():
    circuit, layers, classes = B.load_circuit(NAME)
    size = app.read(Regs.SIZE)
    assert size == circuit["input_size"], f"the board reports {size} input bits, expected {circuit['input_size']}"
    if NAME == "digits":
        return digits(circuit, layers, classes)
    if "ETCHED_WAVS" in os.environ:
        wavs = [Path(p) for p in os.environ["ETCHED_WAVS"].split()]
    else:
        wavs = sorted((B.ROOT / "voice" / "clips_en").glob("*/*.wav"))
    right = same = 0
    for wav in wavs:
        x = B.voice_bits(wav, NAME)
        start = time.perf_counter()
        votes = send(x, len(classes))
        ms = (time.perf_counter() - start) * 1e3
        want = B.votes(layers, circuit["group_size"], x)
        heard = classes[votes.index(max(votes))]
        same += votes == want
        right += heard == wav.parent.name
        print(f"{wav.name if 'ETCHED_WAVS' in os.environ else wav.parent.name + '/' + wav.name:22} heard {heard:8} "
              f"votes {votes}{'' if votes == want else f'  python says {want}'}  ({ms:.0f} ms round trip)")
    print(f"\nthe board gave the Python circuit's exact votes on {same} of {len(wavs)} clips")
    if "ETCHED_WAVS" not in os.environ:
        print(f"it heard the right word in {right} of {len(wavs)} clips")
    assert same == len(wavs), "the board and the Python circuit disagree"


def send(x, n_classes):
    for w, value in enumerate(B.pack(x)):
        app.write(Regs.BITS + 4 * w, value)
    while app.read(Regs.READY) != 1:
        pass
    return [app.read(Regs.VOTES + 4 * c) for c in range(n_classes)]


def digits(circuit, layers, classes, n=20):
    "The digit circuit reads 64 bits (an 8 x 8 drawing). Send random drawings and compare every vote."
    rng = random.Random(0)
    same = 0
    for i in range(n):
        x = [int(rng.random() < .3) for _ in range(circuit["input_size"])]
        votes, want = send(x, len(classes)), B.votes(layers, circuit["group_size"], x)
        same += votes == want
        print(f"drawing {i:2}: heard {votes.index(max(votes))}  votes {votes}" + ("" if votes == want else f"  python says {want}"))
    print(f"\nthe board gave the Python circuit's exact votes on {same} of {n} drawings")
    assert same == n, "the board and the Python circuit disagree"
