"""Check the generated Verilog against the Python circuit in a simulator, before spending board time.

    python3 fpga/sim_check.py voice_en      # every clip in voice/clips_en, plus random bits
    python3 fpga/sim_check.py digits        # random bits

Needs Icarus Verilog: either `iverilog` on your PATH, or Docker, in which case it uses the
mrg toolchain image (the same one `mrg run` builds with). The testbench talks to the design
through its Wishbone port, the same way the board's bus does.
"""
import os
import random
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import bits as B
from make_verilog import SIZE_WORD, STATUS_WORD, VOTES_WORD, verilog

IMAGE = "ghcr.io/manhattanreasoning/mrg-sandbox@sha256:f2d8ac33821e5949faa87c953d8ff9039c9e5fc752bca40b6c328c574fd83975"

TB = """`timescale 1ns/1ps
module tb;
    reg clk = 0, rst = 1, cyc = 0, stb = 0, we = 0; reg [8:0] adr = 0; reg [31:0] dw = 0; wire [31:0] dr; wire ack;
    etched_NAME dut(.clk(clk), .rst(rst), .wb_cyc(cyc), .wb_stb(stb), .wb_we(we), .wb_adr(adr), .wb_dat_w(dw), .wb_sel(4'hf), .wb_dat_r(dr), .wb_ack(ack));
    always #5 clk = ~clk;
    reg [31:0] mem [0:WORDS*CASES-1]; reg [31:0] r; integer t, w, c;
    task bus(input wr, input [8:0] a, input [31:0] d); begin
        @(negedge clk) begin cyc = 1; stb = 1; we = wr; adr = a; dw = d; end
        @(posedge clk); while (!ack) @(posedge clk);
        r = dr; @(negedge clk) begin cyc = 0; stb = 0; we = 0; end
    end endtask
    initial begin
        $readmemh("in.hex", mem);
        repeat (3) @(posedge clk); rst = 0;
        bus(0, SIZE, 0); $display("size %0d", r);
        for (t = 0; t < CASES; t = t + 1) begin
            for (w = 0; w < WORDS; w = w + 1) bus(1, w, mem[t*WORDS + w]);
            bus(0, STATUS, 0); while (r != 1) bus(0, STATUS, 0);
            $write("votes");
            for (c = 0; c < CLASSES; c = c + 1) begin bus(0, VOTES + c, 0); $write(" %0d", r); end
            $write("\\n");
        end
        $finish;
    end
endmodule
"""


def iverilog(folder):
    cmd = "iverilog -g2005 -o sim design.v tb.v && vvp -n sim"
    if shutil.which("iverilog"):
        return subprocess.run(cmd, shell=True, cwd=folder, capture_output=True, text=True, check=True).stdout
    return subprocess.run(["docker", "run", "--rm", "-v", f"{folder}:/w", "-w", "/w", "--entrypoint", "sh", IMAGE, "-c", cmd],
                          capture_output=True, text=True, check=True).stdout


def main(name):
    c, layers, classes = B.load_circuit(name)
    cases, labels = [], []
    if name.startswith("voice"):
        for wav in sorted((B.ROOT / "voice" / "clips_en").glob("*/*.wav")):
            cases.append(B.voice_bits(wav, name)); labels.append(wav.relative_to(B.ROOT).as_posix())
    rng = random.Random(0)
    for i in range(10):
        cases.append([rng.randint(0, 1) for _ in range(c["input_size"])]); labels.append(f"random {i}")
    words = (c["input_size"] + 31) // 32
    with tempfile.TemporaryDirectory() as d:
        os.chmod(d, 0o777)
        shutil.copy(verilog(name), Path(d) / "design.v")
        tb = TB
        for k, v in {"NAME": name, "WORDS": words, "CASES": len(cases), "CLASSES": len(classes),
                     "SIZE": SIZE_WORD, "STATUS": STATUS_WORD, "VOTES": VOTES_WORD}.items():
            tb = tb.replace(k, str(v))
        (Path(d) / "tb.v").write_text(tb)
        (Path(d) / "in.hex").write_text("\n".join(f"{w:08x}" for b in cases for w in B.pack(b)) + "\n")
        out = iverilog(d).split("\n")
    assert out[0] == f"size {c['input_size']}", out[:3]
    got = [list(map(int, l.split()[1:])) for l in out if l.startswith("votes")]
    bad = 0
    for label, b, g in zip(labels, cases, got):
        want = B.votes(layers, c["group_size"], b)
        bad += g != want
        print(f"{'ok  ' if g == want else 'DIFF'} {label:32} heard {classes[g.index(max(g))]:8} votes {g}" + ("" if g == want else f" python {want}"))
    assert len(got) == len(cases), "the simulation stopped early"
    print(f"\n{len(cases) - bad} of {len(cases)} inputs: the Verilog gives exactly the Python circuit's votes")
    sys.exit(bad > 0)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "voice_en")
