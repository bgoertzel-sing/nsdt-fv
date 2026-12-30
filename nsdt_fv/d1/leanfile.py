"""D1: the filters' `lean` callback by plain `lean` on a file: header (leanenv.header) + scope + the text to check.
Slow (the prefix is elaborated every time) but needs only a built project; used for the tests on vm3. The pod uses N2's
Repl, which keeps the prefix environment."""
import os
import re
import signal
import subprocess
import tempfile
from pathlib import Path

MSG = re.compile(r'^(?:[^\n:]*):(\d+):(\d+): (error|warning|info|information): ?', re.M)


class LeanFile:
    def __init__(self, project, prefix, lake='lake', mem_mb=1900):
        self.project, self.header, self.lake, self.mem = Path(project), prefix.rstrip(), lake, mem_mb
        self.set_scope('')
        self.calls = 0

    def set_scope(self, text):
        self.prefix = self.header + '\n' + text.rstrip() + '\n\n'
        self.first = self.prefix.count('\n')             # line k of the checked text is file line first + k

    def close(self):
        pass

    def __call__(self, text, timeout):
        self.calls += 1
        with tempfile.NamedTemporaryFile('w', suffix='.lean', delete=False, encoding='utf-8') as f:
            f.write(self.prefix + text)
        p = subprocess.Popen([self.lake, 'env', 'lean', '-j1', f'-M{self.mem}', f.name], cwd=self.project, text=True,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            out, _ = p.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)
            p.communicate()
            return dict(ok=False, sorry=False, errors=['timeout'], output='')
        finally:
            os.unlink(f.name)
        ms = list(MSG.finditer(out))
        errs, sorry, lines = [], False, []
        for m, nxt in zip(ms, ms[1:] + [None]):
            body = out[m.end():nxt.start() if nxt else len(out)].strip()
            if m.group(3) == 'error':
                errs.append(f'{m.group(1)}: {body}')
                lines.append((int(m.group(1)) - self.first, body[:200]))
            elif int(m.group(1)) >= self.first:
                sorry |= m.group(3) == 'warning' and "declaration uses 'sorry'" in body
        if p.returncode and not errs:
            errs.append(f'lean exit code {p.returncode}: {out[-300:]}')
        return dict(ok=not errs, sorry=sorry, errors=errs, error_lines=lines, output=out)      # some Lean versions print infos bare
