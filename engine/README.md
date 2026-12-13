# Sushi for Pelican

The [fork patch](sushi.patch) records the changes from upstream Sushi at `08541ce` to our build at `71e8f89`. These include vision input on the completion routes, grammar support and fused attention for the vision encoder. Upstream licenses and notices remain in the checkout.

Build on Apple silicon with the Sushi build prerequisites. Run these commands from the Pelican root.

```sh
git clone https://github.com/beamivalice/sushi.git dist/sushi
git -C dist/sushi checkout 08541ce38bba79e5b9d41c82071138fcbd9c8a3c
git -C dist/sushi apply "$PWD/engine/sushi.patch"
(cd dist/sushi && git submodule update --init && ./scripts/fetch-zig.sh && ./scripts/build-mlx.sh && ./compile.sh)
export PATH="$PWD/dist/sushi/zig-out/bin:$PATH"
```

The [merger](merge.py) targets the stock [Beamster 2.25 bpw pack](https://huggingface.co/beamster/Qwen4-35B-A3B-Sushi-STQ-2.25bpw). It checks the trunk digest, applies 250 LoRA updates layer by layer and requantizes them. Keep the original pack in place. The output links to unchanged files. The stock pack needs about 54 GB before the merge.

```sh
uvx hf download beamster/Qwen4-35B-A3B-Sushi-STQ-2.25bpw --revision 31e059ee0d83bfe0cf7fd295b0a645e65f1bc7fe --local-dir dist/stock
uv run --python 3.12 engine/merge.py dist/stock dist/Pelican-Qwen4-35B-A3B
dist/pelican serve dist/Pelican-Qwen4-35B-A3B
```

The CLI uses `sushi` on PATH or the executable in `SUSHI`. The app can connect to the same server on loopback port 9964. The runner is part of the app. Sushi and the weights are external. For Finder launches, make Sushi available in a standard executable directory or start the server in a terminal.
