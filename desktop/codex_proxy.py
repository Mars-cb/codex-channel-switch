#!/usr/bin/env python3.11
"""Launch the desktop server in account mode without changing shared settings."""
import json
import os
import sys
from pathlib import Path

FALLBACK = None
ORIGINAL = Path('__CODEX_ORIGINAL__')


def desktop_args(args):
    if 'app-server' not in args:
        return args
    home = Path(os.environ.get('CODEX_HOME') or Path.home() / '.codex')
    try:
        model = json.loads((home / 'channel-switch.json').read_text()).get('openai')
    except (OSError, ValueError, AttributeError):
        model = None
    model = model or FALLBACK
    overrides = ['-c', 'model_provider="openai"']
    if isinstance(model, str) and model.strip():
        overrides += ['-c', 'model=' + json.dumps(model)]
    return [*args, *overrides]


if __name__ == '__main__':
    os.execv(str(ORIGINAL), [str(ORIGINAL), *desktop_args(sys.argv[1:])])
