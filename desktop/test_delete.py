"""Offline deletion regression. Pass the native Codex binary for integration coverage."""
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import uuid
from unittest.mock import patch

import codex_proxy as proxy

with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, HOME=tmp):
    owner = 'desktop_account_2'
    home = Path(tmp)/'.codex-account2'
    tid = str(uuid.uuid4())
    rollout = home/'sessions/2026/12/25'/f'rollout-2026-12-25T15-16-34-{tid}.jsonl'
    rollout.parent.mkdir(parents=True)
    stamp = '2026-12-25T15:16:34.000Z'
    meta = dict(id=tid, timestamp=stamp, cwd=tmp, originator='test', cli_version='0.180.0',
                source='vscode', model_provider='openai')
    rollout.write_text(json.dumps(dict(timestamp=stamp, type='session_meta', payload=meta))+'\n')
    other = Path(tmp)/'.codex'/'sessions'/rollout.name
    other.parent.mkdir(parents=True)
    other.write_bytes(rollout.read_bytes())
    state = sqlite3.connect(home/'state_5.sqlite')
    state.execute('CREATE TABLE threads(id TEXT PRIMARY KEY, rollout_path TEXT)')
    state.execute('INSERT INTO threads VALUES (?,?)', (tid, str(other)))
    state.commit()
    db = sqlite3.connect(':memory:')
    router = proxy.Router(['app-server'], db)
    router.bind(owner, tid)
    router.remember(tid, owner, 'test')
    replies, sent = [], []
    router.emit = replies.append
    router.write = lambda profile, msg: sent.append((profile,msg))
    request = dict(id=7, method='thread/delete', params={'threadId':tid,'modelProvider':'openai'})
    with patch.object(proxy, 'delete_local') as worker:
        router.request(request)
        assert 'error' in replies.pop()
        state.execute('UPDATE threads SET rollout_path=?', (str(rollout),))
        state.commit()
        db.execute("UPDATE channel_bindings SET provider='openai'")
        router.request(request)
        assert 'error' in replies.pop()
        db.execute('UPDATE channel_bindings SET provider=?', (owner,))
        for method in ('thread/resume','turn/start','turn/steer'):
            router.request(dict(request, method=method))
            assert 'error' in replies.pop()
        assert not sent and not worker.called
        with patch.object(proxy, 'ACCOUNTS', {owner:'test'}):
            (home/'auth.json').write_text('{}')
            router.request(request)
            assert sent.pop()[0] == owner and not worker.called
            router.receive(owner, {'id':7,'result':{}})
            (home/'auth.json').unlink()
            with patch.object(proxy.threading, 'Thread') as thread:
                router.request(request)
                assert thread.call_args.kwargs['args'] == (home,tid,7,router.events)
                thread.return_value.start.assert_called_once()
    def check_success():
        assert router.events.get(timeout=2) == (proxy.DELETE_READY, {'id':7,'result':{}})
        source, notice = router.events.get(timeout=2)
        assert source is proxy.DELETE_READY and notice['method'] == 'thread/deleted'
        assert notice['params'] == {'threadId':tid} and router.events.empty()

    state.execute('DELETE FROM threads')
    state.commit()
    router.request(request)
    assert 'error' in replies.pop() and router.events.empty()
    rollout.unlink()
    router.request(request)
    check_success()
    assert other.exists() and router.binding(tid) == (owner, 'test')
    rollout.write_bytes(other.read_bytes())
    proxy.finish_delete(router.events, tid, {'id':7,'error':{'code':-32001}})
    assert 'error' in router.events.get(timeout=2)[1] and router.events.empty()
    state.close()
    if len(sys.argv) > 1:
        proxy.ORIGINAL = Path(sys.argv[1]).resolve()
        # Let the native server create its full schema in the disposable home.
        (home/'state_5.sqlite').unlink()
        proxy.delete_local(home, tid, 7, router.events)
        check_success()
        assert not rollout.exists() and other.exists() and not (home/'auth.json').exists()
    db.close()
print('offline deletion isolation passed')
