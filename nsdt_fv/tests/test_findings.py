"""FINDINGS_DRAFT.md: every checked figure matches its committed source, and findings_n2fix.json is reproducible."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REP = ROOT / 'reports'


def test_findings_n2fix_counts_reproduce(tmp_path):
    p = REP / 'findings_n2fix.json'
    before = p.read_bytes()
    try:
        subprocess.run([sys.executable, str(REP / 'findings_n2fix.py')], check=True, capture_output=True)
        assert p.read_bytes() == before
    finally:
        p.write_bytes(before)


def test_findings_figures_all_match():
    fig = REP / 'findings_figures.md'
    before = fig.read_bytes()
    try:
        r = subprocess.run([sys.executable, str(REP / 'findings_check.py')], capture_output=True, text=True)
        assert r.returncode == 0, r.stdout
        assert 'MISMATCH' not in r.stdout
        assert fig.read_bytes() == before
    finally:
        fig.write_bytes(before)
