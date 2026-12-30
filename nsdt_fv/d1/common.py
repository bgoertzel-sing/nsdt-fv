"""D1: shared by run_pilot.py and run_step0.py: committed config, GPU-hour ledger, resumable generation, stop file.
There is no training code here or in the run scripts; adapters are only read."""
import gzip
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent


# n3_queue.sh's settings; without C2_REQUIRE_VLLM a vLLM failure falls back to transformers and burns the GPU hours
GEN_ENV = dict(C2_REQUIRE_VLLM='1', VLLM_USE_FLASHINFER_SAMPLER='0', VLLM_NO_USAGE_STATS='1', HF_HUB_OFFLINE='1',
               TRANSFORMERS_OFFLINE='1', TOKENIZERS_PARALLELISM='false', PYTHONUNBUFFERED='1')


class Refused(RuntimeError):
    pass


class BudgetSpent(RuntimeError):
    pass


class Stopped(RuntimeError):
    pass


def load_config(path=HERE / 'config.json'):
    """The config, only if its sha256 is the committed one."""
    want = (HERE / 'CONFIG.sha256').read_text().split()[0]
    got = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    if got != want:
        raise Refused(f'config {path} is not the committed one ({got[:12]} != {want[:12]})')
    return json.loads(Path(path).read_text())


def write_json(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(json.dumps(obj, indent=1, ensure_ascii=False))
    os.replace(tmp, path)


def write_jsonl_gz(path, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    with gzip.open(tmp, 'wt', encoding='utf-8') as f:
        f.writelines(json.dumps(r, ensure_ascii=False) + '\n' for r in rows)
    os.replace(tmp, path)


class Log:
    """Append-only jsonl keyed by 'key': a finished key is not redone; a half-written last line is dropped."""

    def __init__(self, path):
        self.path, self.rows = Path(path), {}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists():
            good = []
            for l in self.path.read_text(encoding='utf-8').split('\n'):
                try:
                    r = json.loads(l)
                except json.JSONDecodeError:
                    continue
                self.rows[r['key']] = r
                good.append(json.dumps(r, ensure_ascii=False))
            tmp = self.path.with_name(self.path.name + '.tmp')
            tmp.write_text(''.join(g + '\n' for g in good), encoding='utf-8')
            os.replace(tmp, self.path)

    def add(self, key, **row):
        row = dict(key=key, **row)
        with open(self.path, 'a', encoding='utf-8') as f:
            f.write(json.dumps(row, ensure_ascii=False) + '\n')
        self.rows[key] = row
        return row


class Ledger:
    """GPU wall seconds over all sessions. The generator runs as a child; its time is written every few seconds, and the
    child is killed when the limit is reached. Everything from process start counts, model loading included."""

    def __init__(self, path, max_hours, beat=5.0):
        self.path, self.limit, self.beat = Path(path), max_hours * 3600, beat
        self.d = json.loads(self.path.read_text()) if self.path.exists() else {'seconds': 0.0, 'units': {}}

    @property
    def left(self):
        return self.limit - self.d['seconds']

    def charge(self, unit, s):
        self.d['seconds'] += s
        self.d['units'][unit] = self.d['units'].get(unit, 0.0) + s
        write_json(self.path, self.d)

    def run(self, unit, cmd, log, need=0.0, **kw):
        if self.left <= 0 or need > self.left:
            raise BudgetSpent(f'{unit}: needs about {need / 3600:.2f} GPU-hours, {max(self.left, 0) / 3600:.2f} left')
        Path(log).parent.mkdir(parents=True, exist_ok=True)
        with open(log, 'a') as f:
            p = subprocess.Popen(cmd, stdout=f, stderr=subprocess.STDOUT, start_new_session=True, **kw)
            t = time.monotonic()
            try:
                while True:
                    try:
                        rc = p.wait(timeout=max(0.01, min(self.beat, self.left)))
                    except subprocess.TimeoutExpired:
                        rc = None
                    now = time.monotonic()
                    self.charge(unit, now - t)
                    t = now
                    if rc is not None:
                        return rc
                    if self.left <= 0:
                        raise BudgetSpent(f'{unit}: GPU-hour limit reached, generation killed')
            finally:
                if p.poll() is None:
                    os.killpg(p.pid, signal.SIGKILL)
                    p.wait()


def stop_requested(root):
    if (Path(root) / 'STOP').exists():
        raise Stopped(f'{root}/STOP exists: stopping before the next unit')


def read_samples(gens):
    out = {}
    for f in sorted(Path(gens).glob('chunk_*.jsonl.gz')):
        for l in gzip.open(f, 'rt', encoding='utf-8'):
            r = json.loads(l)
            out[(r['id'], r['k'])] = r
    return out


def generate(root, unit, prompts, n, seed, adapter, cfg, ledger, gen_cmd, answer_cap, lib_dir):
    """All samples of one unit through c3_gen.py (or the stub with the same interface). prompts: {id: (thm_name,
    messages)}. Resumes by prompt id; refuses prompts that changed since the unit was started. -> {(id, k): record}"""
    root = Path(root)
    stop_requested(root)
    rows = [dict(id=i, thm_name=nm, messages=m, n=n) for i, (nm, m) in prompts.items()]
    sha = hashlib.sha256(json.dumps([rows, n, seed, str(adapter)], ensure_ascii=False).encode()).hexdigest()
    mark, gens = root / 'prompts' / f'{unit}.sha256', root / 'gens' / unit
    if mark.exists() and mark.read_text() != sha:
        raise Refused(f'{unit}: prompts or settings differ from the ones this unit was started with')
    write_jsonl_gz(root / 'prompts' / f'{unit}.jsonl.gz', rows)
    mark.write_text(sha)
    s = cfg['sampling']
    missing = len(rows) * n - len(read_samples(gens))
    if missing > 0:
        c = dict(model=cfg['model'], lora=str(adapter) if adapter else None, lora_rank=64,
                 prompts=str(root / 'prompts' / f'{unit}.jsonl.gz'), out_dir=str(gens), n=n, seed=seed,
                 temperature=s['temperature'], top_p=s['top_p'], max_tokens=answer_cap,
                 max_prompt_tokens=s['max_prompt_tokens'], enable_thinking=s['enable_thinking'], gpu_mem_util=0.90,
                 max_num_seqs=128, dtype='bfloat16', chunk=64, raw_every=64, lib_dir=str(lib_dir), enforce_eager=True)
        if adapter:
            c['merge_dir'] = str(root / 'merged' / unit)
        write_json(root / 'cfg' / f'{unit}.json', c)
        rc = ledger.run(unit, [sys.executable, *map(str, gen_cmd), str(root / 'cfg' / f'{unit}.json')],
                        root / 'logs' / f'{unit}.log', need=missing * cfg['gpu_seconds_per_sample'], env={**os.environ, **GEN_ENV})
        got = read_samples(gens)
        if len(got) != len(rows) * n:
            raise RuntimeError(f'{unit}: {len(got)} of {len(rows) * n} samples (exit code {rc}); see logs/{unit}.log')
        shutil.rmtree(root / 'merged' / unit, ignore_errors=True)       # the merged copy of base + adapter, several GB
    return read_samples(gens)


def check_adapter(path, manifest=HERE.parent / 'runs' / 'N3' / 'pod_outputs.sha256'):
    """N3's adapter for a seed and stage, only if its weights have the recorded sha256."""
    f = Path(path) / 'adapter_model.safetensors'
    tail = '/'.join(f.parts[-3:])
    want = [l.split()[0] for l in open(manifest) if l.rstrip().endswith('/adapters/' + tail)]
    if len(want) != 1 or not f.exists():
        raise Refused(f'adapter {tail}: {"no file" if want else "not in the manifest"}')
    h = hashlib.sha256()
    with open(f, 'rb') as g:
        for b in iter(lambda: g.read(1 << 22), b''):
            h.update(b)
    if h.hexdigest() != want[0]:
        raise Refused(f'adapter {tail}: sha256 differs from the N3 record')
    return Path(path)
