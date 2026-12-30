"""D1: the filters' `lean` callback on the pod: N2's Repl (n2/n2_check.py), the prefix elaborated once and kept.
UNTESTED until the pod (vm3 has no REPL build); README.md gives the command that tests it."""


class LeanRepl:
    def __init__(self, snapshot, header, prefix_timeout=600):
        import n2_check as N                      # on the pod: ~/n2/bin, with C0 and C1 set as in n2_checkloop.sh
        self.N, self.snapshot, self.prefix_timeout, self.repl = N, snapshot, prefix_timeout, None
        self.header, self.scope = header, ''

    def set_scope(self, text):
        if text != self.scope:
            self.scope = text
            if self.repl is not None:
                self._enter()

    def _start(self):
        self.repl = self.N.Repl(self.snapshot)
        r = self.repl.send({'cmd': self.header}, self.prefix_timeout)
        if self.N.errors(r):
            raise RuntimeError(f'{self.snapshot}: imports fail: {self.N.errors(r)[:1]}')
        self.base = r['env']
        self._enter()

    def _enter(self):
        self.env = self.base
        if self.scope.strip():
            r = self.repl.send({'cmd': self.scope, 'env': self.base}, self.prefix_timeout)
            self.env = r.get('env', self.base)

    def __call__(self, text, timeout):
        if self.repl is None:
            self._start()
        try:
            r = self.repl.send({'cmd': text, 'env': self.env}, timeout)
        except (self.N.ReplTimeout, self.N.ReplExited) as e:
            self.close()
            why = 'timeout' if isinstance(e, self.N.ReplTimeout) else 'repl exit code unknown'
            return dict(ok=False, sorry=False, errors=[why], error_lines=[], output='')
        errs = self.N.errors(r)
        return dict(ok=not errs, sorry=self.N.uses_sorry(r), errors=errs, output='\n'.join(m.get('data', '') for m in r.get('messages', [])),
                    error_lines=[((m.get('pos') or {}).get('line', 0), m.get('data', '')[:200])
                                 for m in r.get('messages', []) if m.get('severity') == 'error'])

    def close(self):
        if self.repl is not None:
            self.repl.kill()
            self.repl = None
