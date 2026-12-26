"""(C3 pod port, order t-2026-12-20-nsdt-fv-c3.) The pod's c2_gen.py (Ben Goertzel's C2_colab_v2.ipynb cell c2_gen.py
with the C2 pod changes: C2_REQUIRE_VLLM, the per-sample token budget with budget forcing) plus the C3 changes of Ben's
C3_colab_v2.ipynb cell c2_gen.py: enable_thinking (C3 evaluates in the no-reasoning form), merge_dir (an adapter is
merged into the base on the CPU and the merged model is served, so adapters restricted to some layers need no vLLM
LoRA support; the caller deletes the merged model after this process exits), enforce_eager, and a per-record 'n'
(retention sets get 4 samples, the stage's own and the next set 8).
(Ported from Ben Goertzel's C2_colab_v2.ipynb, cell c2_gen.py; it imports the pod's c2_lib from lib_dir. Pod
port: with C2_REQUIRE_VLLM=1 a vLLM start-up failure exits instead of falling back to transformers.)
C2 generation: n samples per prompt, written as resumable chunks. Run as a subprocess so GPU memory is released
when it exits.  python c2_gen.py <config.json>
Config: model, lora (path or null), lora_rank, prompts (jsonl.gz of {id, thm_name, messages}), out_dir, n, temperature,
top_p, max_tokens, max_prompt_tokens, gpu_mem_util, max_num_seqs, dtype, chunk, seed, raw_every, lib_dir.
Per-sample token budget (pod port, re-scope of 2026-12-19): with think_budget and answer_budget set, each sample reasons
for at most think_budget tokens (stopping at '</think>'); a sample still reasoning at the budget gets FORCE appended
(closing the reasoning, budget forcing as in s1), then every sample that closed its reasoning writes its answer in at
most answer_budget more tokens. max_tokens is then unused. Without the two keys the behaviour is unchanged."""
import gzip
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path

cfg = json.load(open(sys.argv[1]))
sys.path.insert(0, cfg['lib_dir'])
import c2_lib as L2  # noqa: E402
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import c3_lib as L3  # noqa: E402  (g1-seed-fix: answer_seed, repeat_guard)

out_dir = Path(cfg['out_dir'])
out_dir.mkdir(parents=True, exist_ok=True)
recs = [json.loads(l) for l in gzip.open(cfg['prompts'], 'rt')]
chunk = cfg.get('chunk', 64)
# resume by prompt id, not by chunk number, so the chunk size can change between sessions
existing = sorted(out_dir.glob('chunk_*.jsonl.gz'))
done_ids = set()
for f in existing:
    try:
        for line in gzip.open(f, 'rt'):
            done_ids.add(json.loads(line)['id'])
    except Exception:
        pass
next_idx = 1 + max([int(f.name.split('_')[1].split('.')[0]) for f in existing], default=-1)
remaining = [r for r in recs if r['id'] not in done_ids]
todo = list(range(0, len(remaining), chunk))
print(f"{cfg['model']}{' + ' + cfg['lora'] if cfg.get('lora') else ''}: {len(recs)} prompts, {len(done_ids)} done, "
      f"{len(remaining)} to do in {len(todo)} calls", flush=True)
if not todo:
    sys.exit(0)
recs = remaining

from transformers import AutoTokenizer  # noqa: E402
tok = AutoTokenizer.from_pretrained(cfg['model'], trust_remote_code=True)
FSF_RE = re.compile(r'(File so far:\n```lean4\n)(.*?)(\n```\n)', re.S)
CTX_RE = re.compile(r'(Relevant declarations \(statements only\):\n)(.*?)(\n\nFile so far:)', re.S)


def render(messages):
    kw = {} if cfg.get('enable_thinking') is None else {'enable_thinking': cfg['enable_thinking']}
    return tok.apply_chat_template(messages, tokenize=False, add_generation_prompt=True, **kw)


def fit(messages, limit):
    """Shorten the file excerpt, then the context, until the prompt fits in `limit` tokens."""
    msgs = [dict(m) for m in messages]
    for _ in range(12):
        text = render(msgs)
        n = len(tok(text, add_special_tokens=False)['input_ids'])
        if n <= limit:
            return text, n
        u = msgs[-1]['content']
        m = FSF_RE.search(u)
        if m and len(m.group(2)) > 400:
            body = m.group(2)
            keep = body[-int(len(body) * 0.6):]
            u = u[:m.start(2)] + '-- ...\n' + keep[keep.find('\n') + 1:] + u[m.end(2):]
        else:
            c = CTX_RE.search(u)
            if c and len(c.group(2)) > 200:
                u = u[:c.start(2)] + c.group(2)[:int(len(c.group(2)) * 0.6)] + '\n-- (truncated)' + u[c.end(2):]
            else:
                return text, n
        msgs[-1]['content'] = u
    return render(msgs), n


MODEL_PATH = cfg['model']


def merge_adapter(merged):
    """C3 notebook: merge the adapter into the base on the CPU and save the merged model to `merged`."""
    if True:
        import torch
        from transformers import AutoModelForCausalLM
        try:
            import peft.import_utils as _pu
            _pu.is_torchao_available = lambda: False
            import peft.tuners.lora.torchao as _pt
            _pt.is_torchao_available = lambda: False
        except Exception:
            pass
        from peft import PeftModel
        t0 = time.time()
        dt = torch.bfloat16 if cfg.get('dtype') == 'bfloat16' else (torch.float16 if cfg.get('dtype') == 'float16' else torch.float32)
        try:
            base_m = AutoModelForCausalLM.from_pretrained(cfg['model'], dtype=dt)
        except TypeError:
            base_m = AutoModelForCausalLM.from_pretrained(cfg['model'], torch_dtype=dt)
        mm = PeftModel.from_pretrained(base_m, cfg['lora']).merge_and_unload()
        tmpd = merged.with_name(merged.name + '.tmp')
        mm.save_pretrained(str(tmpd), safe_serialization=True)
        tok.save_pretrained(str(tmpd))
        os.replace(tmpd, merged)
        del mm, base_m
        print(f'merged adapter into the base in {time.time() - t0:.0f}s', flush=True)


if '--merge-only' in sys.argv[2:]:
    merge_adapter(Path(cfg['merge_dir']))
    sys.exit(0)
if cfg.get('lora') and cfg.get('merge_dir'):
    merged = Path(cfg['merge_dir'])
    if not (merged / 'config.json').exists():
        # The merge runs in a child process. C3 run, 10:18Z: merging in this process initialised CUDA, so vLLM had to
        # spawn its engine process, and the spawned child re-ran this module-level script (RuntimeError: "start a new
        # process before the current process has finished its bootstrapping phase"). The child leaves CUDA here untouched.
        import subprocess
        rc = subprocess.call([sys.executable, os.path.abspath(__file__), sys.argv[1], '--merge-only'])
        if rc != 0 or not (merged / 'config.json').exists():
            sys.exit(f'adapter merge failed (rc={rc})')
    MODEL_PATH, cfg['lora'] = str(merged), None

FORCE = '\n\nI have used up my thinking budget, so I will now write the final Lean 4 proof.\n</think>\n'
budget = bool(cfg.get('think_budget'))
max_new = cfg['think_budget'] + cfg['answer_budget'] + 32 if budget else cfg['max_tokens']
backend = 'vllm'
try:
    from vllm import LLM, SamplingParams
    llm_kwargs = dict(model=MODEL_PATH, dtype=cfg.get('dtype', 'auto'), seed=cfg.get('seed', 0),
                      max_model_len=cfg['max_prompt_tokens'] + max_new,
                      gpu_memory_utilization=cfg.get('gpu_mem_util', 0.85), max_num_seqs=cfg.get('max_num_seqs', 128),
                      trust_remote_code=True)
    if cfg.get('enforce_eager'):
        llm_kwargs['enforce_eager'] = True       # short jobs: skip compilation and CUDA-graph capture at startup
    if cfg.get('lora'):
        llm_kwargs.update(enable_lora=True, max_lora_rank=cfg.get('lora_rank', 32), max_loras=1)
    llm = LLM(**llm_kwargs)
    sp = SamplingParams(n=cfg['n'], temperature=cfg['temperature'], top_p=cfg['top_p'], max_tokens=cfg['max_tokens'],
                        seed=cfg.get('seed', 0))
    if budget:
        sp1 = SamplingParams(n=cfg['n'], temperature=cfg['temperature'], top_p=cfg['top_p'],
                             max_tokens=cfg['think_budget'], seed=cfg.get('seed', 0), stop=['</think>'],
                             include_stop_str_in_output=True)
        sp2 = SamplingParams(n=1, temperature=cfg['temperature'], top_p=cfg['top_p'],
                             max_tokens=cfg['answer_budget'], seed=cfg.get('seed', 0))
    lora_req = None
    if cfg.get('lora'):
        from vllm.lora.request import LoRARequest
        lora_req = LoRARequest('adapter', 1, cfg['lora'])
except Exception as e:  # pragma: no cover - fallback for environments without vLLM
    if budget:
        print(f'vLLM failed ({type(e).__name__}: {e}); the token-budget mode needs vLLM', flush=True)
        sys.exit(3)
    if os.environ.get('C2_REQUIRE_VLLM') == '1':      # pod port: vLLM installs on the pod, so a failure is a fault
        print(f'vLLM failed ({type(e).__name__}: {e}); C2_REQUIRE_VLLM=1, so no transformers fallback', flush=True)
        sys.exit(3)
    print(f'vLLM unavailable ({type(e).__name__}: {e}); falling back to transformers (slow)', flush=True)
    backend = 'transformers'
    import torch
    from transformers import AutoModelForCausalLM
    dt = torch.bfloat16 if cfg.get('dtype') == 'bfloat16' else (torch.float16 if cfg.get('dtype') == 'float16' else torch.float32)
    dev = 'cuda' if torch.cuda.is_available() else 'cpu'
    try:
        hf = AutoModelForCausalLM.from_pretrained(MODEL_PATH, dtype=dt).to(dev)
    except TypeError:
        hf = AutoModelForCausalLM.from_pretrained(MODEL_PATH, torch_dtype=dt).to(dev)
    if cfg.get('lora'):
        try:
            import peft.import_utils as _pu
            _pu.is_torchao_available = lambda: False
            import peft.tuners.lora.torchao as _pt
            _pt.is_torchao_available = lambda: False
        except Exception:
            pass
        from peft import PeftModel
        hf = PeftModel.from_pretrained(hf, cfg['lora']).to(dev)
    hf.eval()

t_start = time.time()
for k in todo:
    batch = recs[k:k + chunk]
    texts, ntoks = zip(*[fit(r['messages'], cfg['max_prompt_tokens']) for r in batch])
    t0 = time.time()
    outs = []
    if backend == 'vllm' and budget:
        res = llm.generate(list(texts), sp1, lora_request=lora_req, use_tqdm=False)
        conts = []
        for j, r in enumerate(res):
            row = []
            for o in r.outputs:
                t, nt = o.text, len(o.token_ids)
                if '</think>' not in t and o.finish_reason != 'length':   # ended without reasoning markup: keep
                    row.append([t, nt, o.finish_reason, {'think_tokens': nt, 'forced': False, 'answer_tokens': 0}])
                    continue
                forced = '</think>' not in t
                if forced:
                    t += FORCE
                row.append([t, nt, None, {'think_tokens': nt, 'forced': forced, 'answer_tokens': 0}])
                conts.append((j, len(row) - 1, texts[j] + t))
            outs.append(row)
        if conts:
            # g1-seed-fix: N2 gave every second request the same seed (cfg seed), so attempts with identical reasoning
            # wrote identical answers; now each item and attempt gets its own recorded seed (L3.answer_seed)
            seeds2 = [L3.answer_seed(cfg.get('seed', 0), batch[j]['id'], s) for j, s, _ in conts]
            sps2 = [SamplingParams(n=1, temperature=cfg['temperature'], top_p=cfg['top_p'],
                                   max_tokens=cfg['answer_budget'], seed=sd) for sd in seeds2]
            res2 = llm.generate([c[2] for c in conts], sps2, lora_request=lora_req, use_tqdm=False)
            for (j, s, _), r2, sd in zip(conts, res2, seeds2):
                o = r2.outputs[0]
                e = outs[j][s]
                e[3]['answer_seed'] = sd
                e[0] += o.text
                e[1] += len(o.token_ids)
                e[2] = o.finish_reason
                e[3]['answer_tokens'] = len(o.token_ids)
        outs = [[tuple(e) for e in row] for row in outs]
    elif backend == 'vllm':
        if any('n' in r for r in batch):    # C3: per-record sample count
            sps = [SamplingParams(n=r.get('n', cfg['n']), temperature=cfg['temperature'], top_p=cfg['top_p'],
                                  max_tokens=cfg['max_tokens'], seed=cfg.get('seed', 0)) for r in batch]
            res = llm.generate(list(texts), sps, lora_request=lora_req, use_tqdm=False)
        else:
            res = llm.generate(list(texts), sp, lora_request=lora_req, use_tqdm=False)
        for r in res:
            outs.append([(o.text, len(o.token_ids), o.finish_reason, {}) for o in r.outputs])
    else:
        import torch
        for t in texts:
            ids = tok(t, return_tensors='pt', add_special_tokens=False).to(hf.device)
            with torch.no_grad():
                g = hf.generate(**ids, do_sample=True, temperature=cfg['temperature'], top_p=cfg['top_p'],
                                max_new_tokens=cfg['max_tokens'], num_return_sequences=cfg['n'],
                                pad_token_id=tok.pad_token_id or tok.eos_token_id)
            row = []
            for s in g:
                new = s[ids['input_ids'].shape[1]:]
                txt = tok.decode(new, skip_special_tokens=True)
                row.append((txt, int((new != (tok.pad_token_id or -1)).sum()), 'length' if len(new) >= cfg['max_tokens'] else 'stop', {}))
            outs.append(row)
    lines = []
    for j, (r, samples) in enumerate(zip(batch, outs)):
        for s, (text, n_tok, fin, extra) in enumerate(samples):
            cand, why = L2.extract_candidate(text, {'thm_name': r['thm_name']})
            answer = text.split('</think>')[-1]
            rec = {'id': r['id'], 'k': s, 'n_tokens': n_tok, 'prompt_tokens': ntoks[j], 'finish': fin,
                   'cand': cand, 'extract': why, 'answer': answer[-8000:],
                   'reasoning_chars': len(text) - len(answer), **extra}
            if 'answer_seed' in extra:   # g1-seed-fix: hash of the reasoning, so repeats are counted on the text
                rec['reasoning_sha'] = hashlib.sha256(text[:len(text) - len(answer)].encode()).hexdigest()[:16]
            if s == 0 and (k + j) % cfg.get('raw_every', 16) == 0:
                rec['raw'] = text
            lines.append(json.dumps(rec))
    f = out_dir / f'chunk_{next_idx:05d}.jsonl.gz'
    next_idx += 1
    tmp = f.with_suffix('.tmp')
    with gzip.open(tmp, 'wt') as g:
        g.write('\n'.join(lines) + '\n')
    os.replace(tmp, f)
    if backend == 'vllm' and budget and not cfg.get('no_repeat_guard'):
        seen = []
        for ff in sorted(out_dir.glob('chunk_*.jsonl.gz')):
            seen += [json.loads(x) for x in gzip.open(ff, 'rt')]
        why_stop, gs = L3.repeat_guard(seen)
        json.dump(gs, open(out_dir / 'repeat_guard.json', 'w'))
        if why_stop:
            print(f'REPEAT GUARD: {why_stop}; stopping (stats {gs})', flush=True)
            sys.exit(5)
    print(f'  call {k // chunk + 1}/{len(todo)}: {len(batch)} prompts in {time.time() - t0:.0f}s '
          f'({sum(x[1] for row in outs for x in row) / max(1, time.time() - t0):.0f} tokens/s)', flush=True)
print(f'done in {(time.time() - t_start) / 60:.1f} min ({backend})', flush=True)
# the merged model is deleted by the caller after this process has exited (C3 notebook v2: deleting it while vLLM
# was still shutting down made a complete run exit with an error)
