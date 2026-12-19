"""Run VeriSoftBench's own checker (core/lean_interface.py, Docker mode, as verify_ground_truth.py uses it) on the pod
without Docker: the four docker helpers are replaced by local equivalents and the container path /workspace/lean_repos
is mapped to the pod's built repositories. Everything else (file assembly, 'lake env lean <file>', error parsing,
sorry check, verify_ground_truth.verify_one's preprocessing) is the benchmark's code, unchanged.
Credit: VeriSoftBench (utopia-group/VeriSoftBench @ 8f5e8b36, MIT)."""
import os
import subprocess
import sys
from pathlib import Path

C0 = Path(os.environ.get('C0', os.path.expanduser('~/c0')))
VSB = C0 / 'vsb'
LEAN_REPOS = C0 / 'lean_repos'
sys.path.insert(0, str(VSB))
os.chdir(VSB)   # verify_ground_truth uses relative paths

import core.lean_interface as LI          # noqa: E402
import verify_ground_truth as VGT          # noqa: E402

W = LI.DOCKER_LEAN_REPOS_DIR               # "/workspace/lean_repos"
ENV = dict(os.environ)
ENV['PATH'] = os.path.expanduser('~/.elan/bin') + ':' + ENV.get('PATH', '')
for k in ('http_proxy', 'https_proxy', 'HTTP_PROXY', 'HTTPS_PROXY'):
    ENV.pop(k, None)


def mp(p):
    s = str(p)
    return str(LEAN_REPOS) + s[len(W):] if s.startswith(W) else s


class LocalDockerREPL(LI.LeanREPL):
    """LeanREPL in Docker mode whose 'container' is the local filesystem."""

    def __init__(self):
        super().__init__(lean_src_dir=Path(W), docker_container='local')

    def _docker_exec(self, cmd, cwd, timeout):
        repo = Path(cwd).relative_to(self.lean_src_dir)
        return subprocess.run([mp(c) for c in cmd], cwd=LEAN_REPOS / repo, capture_output=True, text=True,
                              timeout=timeout, env=ENV)

    def _docker_write_file(self, container_path, content, timeout=30):
        Path(mp(container_path)).write_text(content, encoding='utf-8')

    def _docker_read_file(self, container_path, timeout=30):
        try:
            return Path(mp(container_path)).read_text(encoding='utf-8')
        except OSError:
            return None

    def _docker_rm_file(self, container_path, timeout=10):
        Path(mp(container_path)).unlink(missing_ok=True)
