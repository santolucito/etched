# Etched on a real FPGA

The circuits in this repository are only logic gates, so they can run as real hardware. This folder turns a frozen circuit into Verilog and runs it on a cloud FPGA from [Manhattan Reasoning Gym](https://pypi.org/project/manhattan-reasoning-gym/) (`mrg`): a Lattice ECP5-5G board (LFE5UM5G-85F) that you program and talk to from Python.

The host still does the sound processing (step 3 in the main README: sound to 3,840 bits uses decimal numbers). Everything from the bits onward runs on the chip: the gates, and the vote counting.

## What you need

- Python 3.12 or newer with NumPy
- Docker, for the local build (the `mrg` toolchain image, about 1.7 GB, is pulled on first use)
- An `mrg` API key for the board (`mrg login`). Steps 1 to 3 need no key.

```
pip install numpy manhattan-reasoning-gym
```

## 1. Make the Verilog

```
python3 fpga/make_verilog.py voice_en     # or: voice (Nepali), digits
```

This writes `fpga/build/etched_voice_en.v`, one module with about 40,000 gates in it. Gates that never reach a vote are left out, and yosys removes the constants and the plain wires. Each group of votes is counted by a pipelined adder tree, so the votes are ready 7 clock cycles after the last bit arrives. `fpga/build/` is ignored by git, so make the file again after you retrain a circuit.

## 2. Check it in a simulator (optional, no board)

```
python3 fpga/sim_check.py voice_en
```

This runs the Verilog in Icarus Verilog, from the `mrg` image or from your own `iverilog`. The testbench talks to it over the same bus the board uses. It sends the bits of every clip in `voice/clips_en` plus 10 random inputs and checks that every vote matches the plain-Python circuit. It takes about a minute.

## 3. See how big and fast it is (optional, no board)

```
mrg synth fpga/build/etched_voice_en.v    # resources, in seconds to minutes
mrg pnr   fpga/build/etched_voice_en.v    # place and route with the board's SoC: real Fmax and timing
```

| Circuit | Synth (design only) | Place and route (with the SoC) |
|---|---|---|
| digits | 6.0k LUT4, 4.2k FF | 14.7k of 83.6k logic cells, timing met at 50 MHz, Fmax 167 MHz |
| voice_en | 29.3k LUT4, 20.6k FF | fits in the 83.6k cells; place and route takes over an hour, so the first `mrg run` is slow |

## 4. Run it on the board

```
mrg login
mrg run fpga/app.py
mrg reset                                # free the board when you are done
```

`mrg run` builds the bitstream on your computer with Docker (`--cloud` builds it in the cloud instead), programs a board, and runs `fpga/app.py`. For each clip in `voice/clips_en` it computes the bits, writes them to the board, waits for the votes and reads them back. It checks every vote against the plain-Python circuit and prints the word the board heard.

After the first run the board stays yours, so you can run again without rebuilding:

```
mrg run fpga/app.py --no-program
```

On a board (December 2026), the digit circuit gave exactly the Python circuit's votes on 20 of 20 random drawings (`ETCHED_CIRCUIT=digits mrg run fpga/app.py`). The voice circuits pass the simulator check, but their long build means they have not been run on a board yet.

Other circuits and your own clips (one second, 16 kHz, mono WAV, as the recorder saves them):

```
ETCHED_CIRCUIT=voice mrg run fpga/app.py                       # the Nepali circuit
ETCHED_CIRCUIT=digits mrg run fpga/app.py                      # the digit circuit, on random 8 x 8 drawings
ETCHED_WAVS="voice_data/baya/a_1.wav" ETCHED_CIRCUIT=voice mrg run fpga/app.py
```

## The register map

All addresses are byte addresses, as `app.read` / `app.write` and `mrg read` / `mrg write` take them.

| Address | | |
|---|---|---|
| `0x000 + 4*w` | write, read | input bits `32*w` to `32*w + 31`; bit 0 of the word is input bit `32*w` |
| `0x3F8` | read | number of input bits (3,840 for voice, 64 for digits) |
| `0x3FC` | read | 1 when the votes match the current bits |
| `0x400 + 4*c` | read | votes for class `c`, in the order of `classes` in the circuit JSON |

From the shell, with a board you hold:

```
mrg read 0x3F8        # 3840
mrg read 0x400        # votes for "left" on the last clip
```

## Files

| File | What it does |
|---|---|
| `make_verilog.py` | circuit JSON to Verilog with the bus the board expects |
| `bits.py` | a WAV to input bits, the circuit in plain Python, bits to bus words |
| `sim_check.py` | the Verilog against the Python circuit in Icarus Verilog |
| `app.py` | the `mrg run` entry point: clips in, votes from the board out |
