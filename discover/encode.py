"""Embed the selected shows offline, or keep the same encoder warm for topic searches."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys

os.environ["HF_HUB_DISABLE_PROGRESS_BARS"] = "1"
os.environ["TRANSFORMERS_VERBOSITY"] = "error"
import numpy as np
import torch
from transformers import AutoModel, AutoTokenizer

ROOT = Path(__file__).resolve().parents[1] / "data" / "tvmaze"
MODEL = "BAAI/bge-small-en-v1.5"
REV = "5c38ec7c405ec4b44b94cc5a9bb96e735b38267a"
LIMIT = 96


class Encoder:
    def __init__(self, offline):
        torch.set_num_threads(min(6, os.cpu_count() or 1))
        options = dict(revision=REV, local_files_only=offline)
        self.tokenizer = AutoTokenizer.from_pretrained(MODEL, **options)
        self.model = AutoModel.from_pretrained(MODEL, **options).eval()

    @torch.inference_mode()
    def embed(self, texts):
        tokens = self.tokenizer(texts, padding=True, truncation=True,
                                max_length=LIMIT, return_tensors="pt")
        vectors = self.model(**tokens).last_hidden_state[:, 0].float().numpy()
        norms = np.sqrt((vectors*vectors).sum(axis=1, keepdims=True))
        if not np.isfinite(norms).all() or not (norms > 0).all() or vectors.shape[1] != 384:
            raise ValueError("Invalid show embedding")
        return vectors / norms


def build(encoder):
    folder = ROOT / (ROOT/"source").read_text()
    data = (folder/"shows.json").read_bytes()
    shows = json.loads(data)
    texts = [", ".join(s["genres"])+". "+s["summary"] for s in shows]
    order = sorted(range(len(texts)),key=lambda i:len(texts[i]))
    meta = dict(model=MODEL, revision=REV, maxTokens=LIMIT, dimension=384,
                input="genres+synopsis-v1", sha256=hashlib.sha256(data).hexdigest())
    tmp = folder/"encoding-progress.json"
    matrix = folder/"shows.partial"
    start = 0
    if tmp.exists() and matrix.exists():
        resume = json.loads(tmp.read_bytes())
        if resume["meta"] == meta:
            start = resume["completed"]
    vectors = np.memmap(matrix, dtype="<f4", mode="r+" if start else "w+", shape=(len(texts),384))
    for i in range(start,len(order),32):
        batch = order[i:i+32]
        vectors[batch] = encoder.embed([texts[j] for j in batch])
        if (i+32)%512==0 or i+32>=len(order):
            vectors.flush()
            done = i+len(batch)
            tmp.write_text(json.dumps(dict(meta=meta,completed=done)))
            print(done,"/",len(order),flush=True)
    meta["vectors"] = hashlib.sha256(vectors).hexdigest()
    del vectors
    os.replace(matrix,folder/"shows.f32")
    (folder/"encoding.json").write_text(json.dumps(meta))
    tmp.unlink()


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--serve",action="store_true")
    parser.add_argument("--offline",action="store_true")
    args = parser.parse_args()
    encoder = Encoder(args.offline or args.serve)
    if args.serve:
        for line in sys.stdin:
            print(json.dumps(encoder.embed([json.loads(line)])[0].tolist()),flush=True)
    else:
        build(encoder)
