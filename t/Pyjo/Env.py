import Pyjo.Env

from Pyjo.Env import load
from Pyjo.Test import *

import contextlib
import io
import os
import re

from unittest.mock import patch


# Not in Mojolicious: the configuration from environment variables


def warnings(prefix, *specs, **options):
    stderr = io.StringIO()
    with contextlib.redirect_stderr(stderr):
        config = load(prefix, *specs, **options)
    return config, stderr.getvalue()


with subtest('Keys'):
    env = {
        'TEST_NAME': 'test',
        'TEST_MUSIC_DIR': '/music',
        'TEST_DB__HOST': 'db.local',
        'TEST_DB__REPLICA__HOST': 'replica.local',
        'TEST_X': '1',
        'TEST_JSON': '["a"]',
        'TEST_EMPTY': '',
        'TEST_lower': 'lower',
        'TEST_': 'nothing',
        'TEST___PRIVATE': 'private',
        'TEST_DB__': 'end',
        'OTHER_NAME': 'other',
        'TEST': 'without',
    }
    expected = {
        'name': 'test',
        'music_dir': '/music',
        'db': {'host': 'db.local', 'replica': {'host': 'replica.local'}},
        'x': '1',
        'json': '["a"]',
    }
    is_deeply_ok(warnings('TEST_', environ=env), (expected, ''), 'nested keys')
    is_deeply_ok(load('TEST_', environ={}), {}, 'nothing')
    with patch.dict(os.environ, {'PYJO_TEST_ENV_DB__HOST': 'db.local'}):
        is_deeply_ok(Pyjo.Env.load('PYJO_TEST_ENV_'), {'db': {'host': 'db.local'}}, 'environment of the process')

with subtest('Types'):
    env = {
        'TEST_DB__PORT': '5433',
        'TEST_DB__HOST': 'db.local',
        'TEST_RATIO': '0.5',
        'TEST_SECRETS': 's3cret,0ld',
        'TEST_PORTS': '80,443',
        'TEST_LABELS': 'tier=web,zone=a',
        'TEST_LABELS__EXTRA': 'yes',
        'TEST_DEBUG': 'off',
        'TEST_CACHE': '1',
        'TEST_LOG_LEVEL': 'info',
        'TEST_X': '1',
        'TEST_OTHER': '1',
    }
    specs = ['db.port=i', 'ratio=f', 'secrets=s@', 'ports=i@', 'labels=s%', 'debug!', 'cache', 'l|log-level=s', 'x=i']
    expected = {
        'db': {'port': 5433},
        'ratio': 0.5,
        'secrets': ['s3cret', '0ld'],
        'ports': [80, 443],
        'labels': {'tier': 'web', 'zone': 'a'},
        'debug': False,
        'cache': True,
        'log_level': 'info',
        'x': 1,
    }
    is_deeply_ok(load('TEST_', *specs, strict=True, environ=env), expected, 'only the ones of the specifications')
    expected['db']['host'] = 'db.local'
    expected['labels']['extra'] = 'yes'
    expected['other'] = '1'
    is_deeply_ok(load('TEST_', *specs, environ=env), expected, 'all of the prefix')
    is_deeply_ok(load('TEST_', 'x=i', 'x=s', strict=True, environ=env), {'x': '1'}, 'last specification')
    is_deeply_ok(load('TEST_', 'missing=s@', 'none=s%', 'no!', strict=True, environ={}), {}, 'no variables, no keys')

with subtest('Invalid values'):
    is_deeply_ok(
        warnings('TEST_', 'db.port=i', environ={'TEST_DB__PORT': 'x', 'TEST_DB__HOST': 'db.local'}),
        ({'db': {'host': 'db.local'}}, 'Value "x" invalid for option TEST_DB__PORT (integer number expected)\n'),
        'integer',
    )
    is_deeply_ok(
        warnings('TEST_', 'ports=i@', environ={'TEST_PORTS': '80,x'}),
        ({}, 'Value "x" invalid for option TEST_PORTS (integer number expected)\n'),
        'the whole list',
    )
    is_deeply_ok(
        warnings('TEST_', 'labels=s%', environ={'TEST_LABELS': 'tier'}),
        ({}, 'Option TEST_LABELS, key "tier", requires a value\n'),
        'dict',
    )

with subtest('A value and a dict at once'):
    is_deeply_ok(
        warnings('TEST_', environ={'TEST_DB': 'x', 'TEST_DB__HOST': 'db.local'}),
        ({'db': 'x'}, 'Variable TEST_DB__HOST left out, as "db" has a value\n'),
        'value first',
    )
    is_deeply_ok(
        warnings('TEST_', 'db.host=s', environ={'TEST_DB': 'x', 'TEST_DB__HOST': 'db.local'}),
        ({'db': {'host': 'db.local'}}, 'Variable TEST_DB left out, as "db" has nested keys\n'),
        'nested key first',
    )

with subtest('Invalid specifications'):
    for spec in 'port=x', 'db..port=i', '.port=i', 'db.=i':
        throws_ok(lambda spec=spec: load('TEST_', spec, environ={}), re.compile(r'^Error in option spec: "'), spec)

done_testing()
