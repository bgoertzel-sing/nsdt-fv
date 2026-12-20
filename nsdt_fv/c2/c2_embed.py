"""(Ported unchanged from Ben Goertzel's C2_colab_v2.ipynb, cell c2_embed.py.)
C2 embeddings for retrieved context (arm B1). Run as a subprocess.
  python c2_embed.py <config.json>
Config: model (sentence embedding model), items (json: {key: {'docs': [...], 'queries': [...]}}), out_dir.
Writes <out_dir>/<key>.npz with normalized 'docs' and 'queries' matrices."""
import json
import sys
from pathlib import Path

import numpy as np
import torch
from transformers import AutoModel, AutoTokenizer

cfg = json.load(open(sys.argv[1]))
out = Path(cfg['out_dir'])
out.mkdir(parents=True, exist_ok=True)
items = json.load(open(cfg['items']))
dev = 'cuda' if torch.cuda.is_available() else 'cpu'
tok = AutoTokenizer.from_pretrained(cfg['model'])
model = AutoModel.from_pretrained(cfg['model']).to(dev).eval()
QPFX = 'Represent this sentence for searching relevant passages: '   # bge query instruction


@torch.no_grad()
def embed(texts, bs=128):
    vecs = []
    for i in range(0, len(texts), bs):
        b = tok(texts[i:i + bs], padding=True, truncation=True, max_length=512, return_tensors='pt').to(dev)
        h = model(**b).last_hidden_state[:, 0]                      # CLS pooling (bge)
        vecs.append(torch.nn.functional.normalize(h, dim=-1).float().cpu().numpy())
    return np.concatenate(vecs) if vecs else np.zeros((0, model.config.hidden_size), dtype=np.float32)


for key, v in items.items():
    p = out / f'{key}.npz'
    if p.exists():
        continue
    np.savez(p, docs=embed(v['docs']), queries=embed([QPFX + q for q in v['queries']]))
    print(f'{key}: {len(v["docs"])} docs, {len(v["queries"])} queries', flush=True)
print('embeddings done')