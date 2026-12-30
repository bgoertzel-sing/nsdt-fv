"""D1: statement-only lookup over a redacted view (design section 1; order A2). The same for every arm.

The index is built from the view's text alone, so removed theorems aren't in it and theorem proofs are `sorry`. The
query is a statement (or, for a conjecture prompt, a seed declaration's statement). Nothing here reads deps_project or a
human proof: `retrieve` takes plain strings and refuses an obligation record.
Scope: declarations earlier in the same file or in files the file imports, directly or not. Imports are read from the
source, so no Lean build is needed.
"""
import re

from .view import X, module_files  # view sets sys.path
import c2_lib as L2  # noqa: E402

IMPORT = re.compile(r'^\s*(?:public\s+)?import\s+(?:all\s+)?([\w.«»]+)', re.M)


def entry(d, limit=1200):
    """What a prompt may show: theorems by statement only, everything else in full (from the redacted text)."""
    t = d['thm_stmt'].strip() if d['kind'] == 'theorem' else L2.decl_full_text(d).strip()
    return t if len(t) <= limit else t[:limit] + '\n  -- (truncated)'


class Lookup:
    def __init__(self, files, snap_dir, embed=None):
        """files: build_view()['files']. embed(texts, is_query) -> normalized vectors (bge-small, as C2); None = BM25 only
        (tests without the embedding model)."""
        from rank_bm25 import BM25Okapi
        self.files = files
        mods = {k: str(v) for k, v in module_files(snap_dir).items()}
        self.imports = {rel: [mods[m] for m in IMPORT.findall(t) if m in mods] for rel, t in files.items()}
        self.decls = [dict(d, rel=rel) for rel in sorted(files) for d in X.parse_file(files[rel], rel)[1]]
        self.docs = [d['name'] + ' ' + entry(d, 600) for d in self.decls]
        self.bm25 = BM25Okapi([L2.lex_tokens(t) for t in self.docs]) if self.docs else None
        self._closure = {}
        self.embed, self.emb = embed, embed(self.docs, False) if embed and self.docs else None

    def closure(self, rel):
        if rel not in self._closure:
            seen, todo = set(), list(self.imports.get(rel, []))
            while todo:
                f = todo.pop()
                if f not in seen:
                    seen.add(f)
                    todo += self.imports.get(f, [])
            self._closure[rel] = seen - {rel}
        return self._closure[rel]

    def available(self, rel, pos):
        """Indices in scope at offset pos of view file rel."""
        up = self.closure(rel)
        return [i for i, d in enumerate(self.decls) if d['rel'] in up or (d['rel'] == rel and d['end'] <= pos)]

    def retrieve(self, statement, rel, pos, k=30, exclude=()):
        if not isinstance(statement, str):
            raise TypeError('the lookup takes a statement text, never an obligation record')
        avail = [i for i in self.available(rel, pos) if self.decls[i]['name'] not in exclude]
        if not avail:
            return []
        rankings = [self.bm25.get_scores(L2.lex_tokens(statement))]
        if self.emb is not None:
            rankings.append(self.emb @ self.embed([statement], True)[0])
        fused = dict.fromkeys(avail, 0.0)
        for s in rankings:                              # reciprocal rank fusion, as C2's Retriever
            for r, i in enumerate(sorted(avail, key=lambda i: (-s[i], i))):
                fused[i] += 1.0 / (60 + r)
        return sorted(avail, key=lambda i: (-fused[i], i))[:k]

    def render(self, idx, max_decls=30, max_chars=6000):
        """Definitions first, then theorems, each in source order (as C2's render_context)."""
        out, used, seen = [], 0, set()
        for i in sorted(set(idx), key=lambda i: (self.decls[i]['kind'] == 'theorem', self.decls[i]['rel'],
                                                 self.decls[i]['start'])):
            e = entry(self.decls[i])
            if len(out) >= max_decls or e in seen or used + len(e) > max_chars:
                continue
            seen.add(e)
            out.append(e)
            used += len(e) + 2
        return '\n\n'.join(out)


def bge_embed(model='BAAI/bge-small-en-v1.5'):
    """C2's embedding model and query instruction, on the CPU."""
    from sentence_transformers import SentenceTransformer
    m = SentenceTransformer(model, device='cpu')
    instr = 'Represent this sentence for searching relevant passages: '
    return lambda texts, is_query: m.encode([instr + t if is_query else t for t in texts], normalize_embeddings=True)
