# /// script
# dependencies = ["numpy", "safetensors"]
# ///
"""Apply Pelican to the pinned Beamster 2.25 bpw pack, one layer at a time."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile

import numpy as np
from safetensors.numpy import load_file, save_file

TRUNK = "trunk-stq.safetensors"
SHA = "43c60a1d3a7d57459f5f9eb0811f88a07ba6cd27e8eb05a1d79fd06ad5643857"
ROOT = Path(__file__).resolve().parents[1]


def convert(*args):
    subprocess.run([os.environ.get("SUSHI", "sushi"), "convert", "stq", *args],
                   check=True, stdout=subprocess.DEVNULL)


def apply_layer(file, offset, header, keys, adapter, scale, tmp):
    parts, specs = {}, {}
    for k, prefix in keys:
        for suffix in [".trellis", ".suh", ".svh"]:
            name = k + suffix
            h = header[name]
            start, end = h["data_offsets"]
            file.seek(offset + start)
            dtype = {"U16": np.uint16, "F16": np.float16}[h["dtype"]]
            parts[name] = np.frombuffer(file.read(end-start), dtype).reshape(h["shape"])
        a, b = parts[k+".suh"].size, parts[k+".svh"].size
        specs[k] = dict(orig_shape=[a, b], padded_in=a, padded_out=b,
                        n=parts[k+".trellis"].shape[2], codebook="spec1",
                        table="spec1-w15", window=15, tile_order="pack", transposed=False)
    src, dst = tmp/"input.st", tmp/"output.st"
    save_file(parts, src, metadata={"stq_tensors": json.dumps(specs)})
    convert("--dequantize", "--in", src, "--out", dst, "--dtype", "f32")
    weights = load_file(dst)
    dst.unlink()
    for name, prefix in keys:
        delta = adapter[prefix+".lora_B.weight"] @ adapter[prefix+".lora_A.weight"]
        weights[name] += scale * delta.T
    save_file(weights, src)
    convert("--in", src, "--out", dst, "--no-transpose", "--codebook", "spec1",
            "--codebook-table", "spec1-w15", "--window", "15", "--k", "6",
            "--tile-order", "pack")
    updated = load_file(dst)
    dst.unlink()
    for name, part in parts.items():
        data = updated[name]
        if data.shape != part.shape or data.dtype != part.dtype:
            raise ValueError(name)
        file.seek(offset + header[name]["data_offsets"][0])
        file.write(data.tobytes())


def merge(src, target):
    if target.exists() or src in target.parents:
        sys.exit("Choose a new output directory outside the stock pack.")
    with (src/TRUNK).open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != SHA:
            sys.exit("Expected the pinned Beamster 2.25 bpw trunk.")
    index = json.loads((src/"model.safetensors.index.json").read_text())["weight_map"]
    for fn in set(index.values()):
        if not (src/fn).is_file():
            raise FileNotFoundError(fn)
    cfg = json.loads((ROOT/"adapter_config.json").read_text())
    adapter = load_file(ROOT/"adapter_model.safetensors")
    layers = {}
    for name in sorted(adapter):
        if name.endswith(".lora_A.weight"):
            prefix = name.removesuffix(".lora_A.weight")
            k = prefix.replace("base_model.model.model.language_model.", "language_model.model.", 1)
            if index[k+".trellis"] != TRUNK:
                raise ValueError(k)
            layers.setdefault(int(k.split(".")[3]), []).append((k, prefix))
    if len(layers) != 40 or len(adapter) != 500:
        raise ValueError("Unexpected adapter layout")
    with tempfile.TemporaryDirectory(dir=target.parent) as work:
        tmp = Path(work)
        pack = tmp/"pack"
        pack.mkdir()
        for path in src.iterdir():
            if path.name == TRUNK:
                shutil.copyfile(path, pack/TRUNK)
            elif not path.name.startswith("."):
                (pack/path.name).symlink_to(path)
        with (pack/TRUNK).open("r+b") as f:
            n, = struct.unpack("<Q", f.read(8))
            h = json.loads(f.read(n))
            for i in sorted(layers):
                apply_layer(f, n+8, h, layers[i], adapter, cfg["lora_alpha"]/cfg["r"], tmp)
                print(f"Layer {i+1}/{len(layers)}", flush=True)
        pack.rename(target)


if __name__ == "__main__":
    merge(*(Path(x).resolve() for x in sys.argv[1:]))
