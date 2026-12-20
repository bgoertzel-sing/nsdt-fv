"""(C3 pod port, order t-2026-12-20-nsdt-fv-c3: Ben Goertzel's C3_colab_v2.ipynb cell c2_train.py, which adds no_think,
init_adapter and layers_top_fraction to the C2 version; pod port as in C2: the adapter of every epoch is also kept in
<out_dir>/epoch_<n>.)
C2 training of arm B6: joint retraining (LoRA) on every wake obligation of the stream. Run as a subprocess.
  python c2_train.py <config.json>
Config: model, train (jsonl.gz of {id, variants: [messages, ...], target}), out_dir, r, alpha, dropout, lr, epochs,
max_seq, batch, grad_accum, dtype, seed, warmup_frac.
Loss is on the target only (empty reasoning block and the human proof). Each epoch draws one prompt variant per
example (curated or retrieved context). The adapter is saved after every epoch; a rerun resumes after the last one."""
import gzip
import json
import math
import random
import sys
import time
from pathlib import Path

import os

# C3 run of 20 Dec 2026: with the 'kernels' package installed (vLLM env), transformers 5.x defaults to use_kernels=True
# and on model.train() fetches 'kernels-community/rotary' (training mode) from the Hugging Face Hub; the C3 queue runs
# with HF_HUB_OFFLINE=1 (Hub 429s), so the first B6 training died there. Train with the plain PyTorch layers instead
# (no unpinned downloaded code, same maths) through transformers' own switch, read at from_pretrained.
os.environ['USE_HUB_KERNELS'] = 'NO'

import torch
from peft import LoraConfig, PeftModel, get_peft_model
from transformers import AutoModelForCausalLM, AutoTokenizer

# C2 run of 19 Nov 2026: vLLM's install leaves torchao 0.10 on Colab, and recent peft refuses to build any LoRA model
# when an old torchao is present. LoRA on a plain bf16 model never uses torchao, so tell peft it is not there.
try:
    import peft.import_utils as _pu
    _pu.is_torchao_available = lambda: False
    import peft.tuners.lora.torchao as _pt
    _pt.is_torchao_available = lambda: False
except Exception:
    pass

cfg = json.load(open(sys.argv[1]))
out = Path(cfg['out_dir'])
out.mkdir(parents=True, exist_ok=True)
if (out / 'done.json').exists():
    print('already trained:', json.load(open(out / 'done.json')))
    sys.exit(0)
state_p = out / 'state.json'
state = json.load(open(state_p)) if state_p.exists() else {'epochs_done': 0, 'log': []}
random.seed(cfg.get('seed', 0))
torch.manual_seed(cfg.get('seed', 0))

tok = AutoTokenizer.from_pretrained(cfg['model'], trust_remote_code=True)
if tok.pad_token_id is None:
    tok.pad_token = tok.eos_token
END = '<|im_end|>' if '<|im_end|>' in tok.get_vocab() else (tok.eos_token or '')
recs = [json.loads(l) for l in gzip.open(cfg['train'], 'rt')]


NO_THINK = bool(cfg.get('no_think'))
THINK_PREFIX = '<think>\n\n</think>\n\n'


def encode(messages, target):
    # no_think (C3): the prompt carries the empty reasoning block (the template's own form when thinking is off),
    # and the target is just the Lean block
    if NO_THINK:
        p = tok.apply_chat_template(messages, tokenize=False, add_generation_prompt=True, enable_thinking=False)
        target = target[len(THINK_PREFIX):] if target.startswith(THINK_PREFIX) else target
    else:
        p = tok.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
    pi = tok(p, add_special_tokens=False)['input_ids']
    ti = tok(target + END, add_special_tokens=False)['input_ids']
    return pi, ti


dt = {'bfloat16': torch.bfloat16, 'float16': torch.float16}.get(cfg.get('dtype'), torch.float32)
dev = 'cuda' if torch.cuda.is_available() else 'cpu'
try:
    model = AutoModelForCausalLM.from_pretrained(cfg['model'], dtype=dt, trust_remote_code=True).to(dev)
except TypeError:
    model = AutoModelForCausalLM.from_pretrained(cfg['model'], torch_dtype=dt, trust_remote_code=True).to(dev)
model.gradient_checkpointing_enable()
model.enable_input_require_grads()
model.config.use_cache = False
if (out / 'adapter_config.json').exists() and state['epochs_done'] > 0:
    model = PeftModel.from_pretrained(model, str(out), is_trainable=True)
    print(f"resuming after epoch {state['epochs_done']}", flush=True)
elif cfg.get('init_adapter'):
    # sequential fine-tuning (C3): continue from the previous stage's adapter
    model = PeftModel.from_pretrained(model, cfg['init_adapter'], is_trainable=True)
    print(f"continuing from {cfg['init_adapter']}", flush=True)
else:
    kw = {}
    layers = cfg.get('layers_to_transform')
    if layers is None and cfg.get('layers_top_fraction'):  # the cap: adapters on the top third of the layers only
        L = model.config.num_hidden_layers
        layers = list(range(L - max(1, int(L * cfg['layers_top_fraction'])), L))
        print(f'cap on layers {layers[0]}-{layers[-1]} of {L}', flush=True)
    if layers is not None:
        kw = {'layers_to_transform': layers, 'layers_pattern': 'layers'}
    lc = LoraConfig(r=cfg['r'], lora_alpha=cfg['alpha'], lora_dropout=cfg['dropout'], task_type='CAUSAL_LM',
                    target_modules=['q_proj', 'k_proj', 'v_proj', 'o_proj', 'gate_proj', 'up_proj', 'down_proj'], **kw)
    model = get_peft_model(model, lc)
for p in model.parameters():
    if p.requires_grad:
        p.data = p.data.float()
model.print_trainable_parameters()
params = [p for p in model.parameters() if p.requires_grad]
opt = torch.optim.AdamW(params, lr=cfg['lr'], weight_decay=0.0)
bs, ga = cfg['batch'], cfg['grad_accum']
steps_per_epoch = math.ceil(len(recs) / (bs * ga))
total = steps_per_epoch * cfg['epochs']
warm = max(1, int(cfg.get('warmup_frac', 0.03) * total))
step_global = state['epochs_done'] * steps_per_epoch


def lr_at(s):
    if s < warm:
        return cfg['lr'] * (s + 1) / warm
    return cfg['lr'] * max(0.0, (total - s) / max(1, total - warm))


t_start = time.time()
for epoch in range(state['epochs_done'], cfg['epochs']):
    rng = random.Random(cfg.get('seed', 0) * 1000 + epoch)
    examples, skipped = [], 0
    for r in recs:
        pi, ti = encode(rng.choice(r['variants']), r['target'])
        if len(pi) + len(ti) > cfg['max_seq']:
            keep = cfg['max_seq'] - len(ti)
            if keep < 512:
                skipped += 1
                continue
            pi = pi[:64] + pi[-(keep - 64):]          # keep the chat header, cut the middle of the prompt
        examples.append((pi, ti))
    # length-grouped batches, shuffled
    examples.sort(key=lambda e: len(e[0]) + len(e[1]))
    batches = [examples[i:i + bs] for i in range(0, len(examples), bs)]
    rng.shuffle(batches)
    model.train()
    losses, tokens = [], 0
    opt.zero_grad()
    t0 = time.time()
    for bi, b in enumerate(batches):
        # left padding puts every target at the end, so logits are needed only for the last K positions
        # (Qwen3's vocabulary is 152k: full logits for a 5k-token sequence take about 3 GB in float32)
        L = max(len(p) + len(t) for p, t in b)
        K = max(len(t) for p, t in b) + 1
        ids = torch.full((len(b), L), tok.pad_token_id, dtype=torch.long)
        att = torch.zeros((len(b), L), dtype=torch.long)
        lab = torch.full((len(b), L), -100, dtype=torch.long)
        for j, (p, t) in enumerate(b):
            seq = p + t
            ids[j, L - len(seq):] = torch.tensor(seq)
            att[j, L - len(seq):] = 1
            lab[j, L - len(t):] = torch.tensor(t)
        pos = (att.cumsum(-1) - 1).clamp(min=0)
        ids, lab, att, pos = ids.to(dev), lab.to(dev), att.to(dev), pos.to(dev)
        with torch.autocast(device_type='cuda', dtype=dt, enabled=(dev == 'cuda' and dt != torch.float32)):
            try:
                logits = model(input_ids=ids, attention_mask=att, position_ids=pos, logits_to_keep=K).logits
            except TypeError:
                logits = model(input_ids=ids, attention_mask=att, position_ids=pos, num_logits_to_keep=K).logits
        logits = logits[:, -K:]                      # in case the model ignored the argument
        loss = torch.nn.functional.cross_entropy(logits[:, :-1].float().reshape(-1, logits.shape[-1]),
                                                 lab[:, L - K + 1:].reshape(-1), ignore_index=-100) / ga
        loss.backward()
        losses.append(loss.item() * ga)
        tokens += int(att.sum())
        if (bi + 1) % ga == 0 or bi == len(batches) - 1:
            for g in opt.param_groups:
                g['lr'] = lr_at(step_global)
            torch.nn.utils.clip_grad_norm_(params, 1.0)
            opt.step()
            opt.zero_grad()
            step_global += 1
            if step_global % 20 == 0:
                print(f'  epoch {epoch + 1} step {step_global}/{total} loss {sum(losses[-20 * ga:]) / len(losses[-20 * ga:]):.4f} '
                      f'{tokens / max(1, time.time() - t0):.0f} tok/s', flush=True)
    model.save_pretrained(str(out))
    model.save_pretrained(str(out / f'epoch_{epoch + 1}'))        # pod port: a kept checkpoint per epoch
    state['epochs_done'] = epoch + 1
    state['log'].append({'epoch': epoch + 1, 'mean_loss': sum(losses) / max(1, len(losses)), 'examples': len(examples),
                         'skipped_too_long': skipped, 'tokens': tokens, 'minutes': round((time.time() - t0) / 60, 1)})
    json.dump(state, open(state_p, 'w'), indent=1)
    print(f"epoch {epoch + 1}: mean loss {state['log'][-1]['mean_loss']:.4f}, {len(examples)} examples "
          f"({skipped} too long), {state['log'][-1]['minutes']} min", flush=True)
json.dump({'epochs': cfg['epochs'], 'log': state['log'], 'minutes': round((time.time() - t_start) / 60, 1)},
          open(out / 'done.json', 'w'), indent=1)
print('training done')