import os

import modal

BASE = "Qwen/Qwen4-35B-A3B"
app = modal.App("pelican")
volume_name = os.getenv("PELICAN_VOLUME", "pelican")
vol = modal.Volume.from_name(volume_name,
                             create_if_missing="PELICAN_VOLUME" not in os.environ)
image = modal.Image.debian_slim(python_version="3.12").pip_install(
    "torch==2.15.0", "torchvision", "transformers==5.27.1", "peft==0.22.0",
    "accelerate", "pillow", "tiktoken", "jinja2", "xgrammar",
    "huggingface_hub[hf_xet]").env({
        "PYTORCH_CUDA_ALLOC_CONF": "expandable_segments:True"})
hf = modal.Secret.from_name("huggingface-token")


@app.function(image=image, volumes={"/v": vol}, secrets=[hf], cpu=8,
              timeout=5400)
def fetch():
    from huggingface_hub import snapshot_download
    snapshot_download(BASE, local_dir="/v/model", max_workers=16)
    vol.commit()


LORA = (r".*language_model\.layers\.\d+\.(self_attn\.[qkvo]_proj|linear_attn"
        r"\.(in_proj_qkv|in_proj_z|out_proj)|mlp\.shared_expert\.\w+_proj)")


def setup(adapter=None, tune=False, bank="/v/bank"):
    import json
    import torch
    from peft import LoraConfig, PeftModel, get_peft_model
    from PIL import Image
    from transformers import AutoProcessor
    from transformers import Qwen4MoeForConditionalGeneration as Q
    P = json.load(open(f"{bank}/prefix.json"))
    proc = AutoProcessor.from_pretrained("/v/model", trust_remote_code=True)
    model = Q.from_pretrained("/v/model", dtype=torch.bfloat16,
                              device_map="cuda")
    model.requires_grad_(False)
    for n, m in model.named_modules():
        if n.endswith("ngram_embedding"):
            m.to("cpu")
    torch.cuda.empty_cache()
    if adapter:
        model = PeftModel.from_pretrained(model, adapter, is_trainable=tune)
    else:
        model = get_peft_model(model, LoraConfig(
            r=32, lora_alpha=64, lora_dropout=.05, target_modules=LORA,
            task_type="CAUSAL_LM"))
    k = dict(tokenize=True, return_dict=True, return_tensors="pt",
             reasoning_effort="off")
    im = lambda f: {"type": "image",
                    "image": Image.open(f"{bank}/" + f).convert("RGB")}

    def chat(r, pairs):
        guide = P["guide"]
        if r.get("marked"):
            guide = guide.replace("The centre is a location clue.",
                                  "The cyan ring is a location clue.")
        m = [{"role": "system", "content": guide}]
        for f, c in P["examples"] if pairs else ():
            m += [{"role": "user", "content": [
                      im(f), {"type": "text", "text": P["pair"]}]},
                  {"role": "assistant", "content": c}]
        return m + [{"role": "user", "content": [
            im(r["img"]), {"type": "text", "text": r["ask"]}]}]

    def enc(r, pairs, answer=True):
        m = chat(r, pairs)
        b = proc.apply_chat_template(m, add_generation_prompt=True, **k)
        if not answer:
            return b
        a = proc.apply_chat_template(
            m + [{"role": "assistant", "content": r["path"]}], **k)
        n = b["input_ids"].shape[1]
        assert (a["input_ids"][0, :n] == b["input_ids"][0]).all()
        a["labels"] = a["input_ids"].clone()
        a["labels"][0, :n] = -100
        return a

    def batch(xs):
        n = max(x["input_ids"].shape[1] for x in xs)
        o = {}
        for key in xs[0]:
            v = [x[key] for x in xs]
            if v[0].shape[:2] == (1, xs[0]["input_ids"].shape[1]):
                fill = -100 if key == "labels" else \
                    proc.tokenizer.eos_token_id if key == "input_ids" else 0
                v = [torch.nn.functional.pad(
                    t, (0, n - t.shape[1]), value=fill) for t in v]
            o[key] = torch.cat(v).to("cuda")
        return o

    return model, enc, batch


@app.function(image=image, volumes={"/v": vol}, gpu="H200", memory=81920,
              timeout=5 * 3600)
def train(hours: float = 4, epochs: float = 3, bs: int = 4, lr: float = 1e-4,
          pairs: float = .5, tag: str = "run", limit: int = 0,
          data: str = "data", start: str = ""):
    fit(hours, epochs, bs, lr, pairs, tag, limit, data, start)


@app.function(image=image, volumes={"/v": vol}, gpu="H200", memory=81920,
              secrets=[modal.Secret.from_dict({"PELICAN_VOLUME": volume_name})],
              timeout=2700, retries=0)
def phase3(archive: str, tag: str):
    """One budget-limited continuation, leaving previous checkpoints intact."""
    import tarfile
    import tempfile
    import time

    started = time.time()
    if os.path.exists(f"/v/runs/{tag}"):
        raise FileExistsError(tag)
    with tempfile.TemporaryDirectory() as bank:
        with tarfile.open(f"/v/bank/{archive}.tar") as data:
            data.extractall(bank, filter="data")
        fit(.75, 1, 4, 2e-5, 0, tag, 0, "data4", "run3/adapter-1844",
            bank=bank, started=started)


def fit(hours, epochs, bs, lr, pairs, tag, limit, data, start,
        bank="/v/bank", started=None):
    import json
    import math
    import os
    import random
    import time
    import torch
    t0 = started or time.time()
    rows = [json.loads(l) for l in open(f"{bank}/{data}.jsonl")]
    model, enc, batch = setup(
        start and f"/v/runs/{start}", True, bank)
    val = [r for r in rows if r["val"]][:48]
    rows = [r for r in rows if not r["val"]][:limit or None]
    opt = torch.optim.AdamW(
        [p for p in model.parameters() if p.requires_grad], lr=lr,
        weight_decay=0)
    out = f"/v/runs/{tag}"
    os.makedirs(out, exist_ok=True)
    log = open(out + "/log.jsonl", "a")
    rnd = random.Random(0)
    total = math.ceil(epochs * len(rows) / bs)
    model.gradient_checkpointing_enable()
    print("loaded", time.time() - t0, len(rows), len(val), total,
          torch.cuda.memory_allocated() / 2**30, flush=True)
    torch.cuda.reset_peak_memory_stats()

    def loss(rs, p):
        return model(**batch([enc(r, p) for r in rs])).loss

    def check(step):
        model.eval()
        with torch.no_grad(), torch.autocast("cuda", torch.bfloat16):
            v = sum(loss(val[i:i + 4], pairs and i % 8 == 0).item()
                    for i in range(0, len(val), 4)) / math.ceil(len(val) / 4)
        model.train()
        model.save_pretrained(out + "/adapter")
        model.save_pretrained(f"{out}/adapter-{step}")
        print(json.dumps({"step": step, "val": v}), file=log, flush=True)
        print("val", step, v, flush=True)
        vol.commit()

    model.train()
    step, t1, saved = 0, time.time(), time.time()
    while step < total:
        rnd.shuffle(rows)
        for i in range(0, len(rows) - bs + 1, bs):
            if step == 5:
                t1 = time.time()
            if step == 25:
                s = (time.time() - t1) / 20
                reserve = 240 if started else 600
                total = min(total, int((hours * 3600 - (time.time() - t0)
                                        - reserve) / s))
                print("sec/step", s, "total", total, flush=True)
            if started and time.time() - t0 >= hours * 3600 - 150:
                check(step)
                return
            if step >= total:
                break
            for g in opt.param_groups:
                g["lr"] = lr * min((step + 1) / 20, .5 * (1 + math.cos(
                    math.pi * min(step / total, 1))) + .02)
            try:
                with torch.autocast("cuda", torch.bfloat16):
                    x = loss(rows[i:i + bs], rnd.random() < pairs
                             if step > 3 else pairs and step % 2)
                x.backward()
            except RuntimeError as e:
                if "out of memory" not in str(e):
                    raise
                x = None
            if x is None:
                opt.zero_grad(set_to_none=True)
                torch.cuda.empty_cache()
                assert bs > 1
                bs = bs // 2
                print("oom", step, bs, flush=True)
                continue
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1)
            opt.step()
            opt.zero_grad(set_to_none=True)
            step += 1
            print(json.dumps({"step": step, "loss": x.item(),
                              "t": time.time() - t0}), file=log, flush=True)
            if step % 10 == 0 or step < 6:
                print(step, total, round(x.item(), 4),
                      round(torch.cuda.max_memory_allocated() / 2**30, 1),
                      round(time.time() - t0), flush=True)
            if step == 1113 or time.time() - saved > (720 if started else 1500):
                check(step)
                saved = time.time()
    check(step)
