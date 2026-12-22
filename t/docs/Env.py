from Pyjo.Test import *

import contextlib
import io
import os

from unittest.mock import patch


with subtest('Synopsis'):
    env = {'MYAPP_DB__HOST': 'db.local', 'MYAPP_DB__PORT': '5433', 'MYAPP_SECRETS': 's3cret,0ld', 'MYAPP_DEBUG': 'off'}
    expected = {'db': {'host': 'db.local', 'port': 5433}, 'secrets': ['s3cret', '0ld'], 'debug': False}
    with patch.dict(os.environ, env):
        from Pyjo.Env import load

        config = load('MYAPP_', 'db.port=i', 'secrets=s@', 'debug!')
        is_deeply_ok(config, expected, 'function')

        import Pyjo.Env

        config = Pyjo.Env.load('MYAPP_', 'db.port=i', 'secrets=s@', 'debug!')
        is_deeply_ok(config, expected, 'module')

with subtest('Keys'):
    # {'db': {'host': 'db.local'}, 'music_dir': '/music'}
    is_deeply_ok(
        load('MYAPP_', environ={'MYAPP_DB__HOST': 'db.local', 'MYAPP_MUSIC_DIR': '/music'}),
        {'db': {'host': 'db.local'}, 'music_dir': '/music'},
        'nested',
    )

with subtest('Types'):
    # {'debug': False, 'labels': {'tier': 'web'}, 'port': 8080}
    is_deeply_ok(
        load(
            'MYAPP_',
            'debug!',
            'labels=s%',
            'port=i',
            environ={'MYAPP_DEBUG': 'off', 'MYAPP_LABELS': 'tier=web', 'MYAPP_PORT': '8080'},
        ),
        {'debug': False, 'labels': {'tier': 'web'}, 'port': 8080},
        'types',
    )

    # Value "x" invalid for option MYAPP_DB__PORT (integer number expected)
    stderr = io.StringIO()
    with contextlib.redirect_stderr(stderr):
        is_deeply_ok(load('MYAPP_', 'db.port=i', environ={'MYAPP_DB__PORT': 'x'}), {}, 'left out')
    is_ok(stderr.getvalue(), 'Value "x" invalid for option MYAPP_DB__PORT (integer number expected)\n', 'warning')

with subtest('load'):
    with patch.dict(os.environ, env):
        is_ok(load('MYAPP_')['db']['port'], '5433', 'strings')
        is_deeply_ok(load('MYAPP_', 'db.port=i', strict=True), {'db': {'port': 5433}}, 'strict')
        is_deeply_ok(load('MYAPP_', environ={'MYAPP_DEBUG': '1'}), {'debug': '1'}, 'environ')

done_testing()
