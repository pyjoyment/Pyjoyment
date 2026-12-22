"""
__DATA__
@@ index.html.ep
<%= config()['db']['host'] %>:<%= config('db')['port'] %>
"""

import Pyjo.Test.Pyjo
import Pyjoyment

from Pyjo.Test import *
from Pyjoyment.Lite import app, get, plugin

import contextlib
import io
import os

from unittest.mock import patch


# Not in Mojolicious: the test of Pyjoyment.Plugin.EnvConfig


def configured(config, env, moniker='my-app', **options):
    app = Pyjoyment.new(moniker=moniker)
    app.config(config)
    stderr = io.StringIO()
    with patch.dict(os.environ, env), contextlib.redirect_stderr(stderr):
        result = app.plugin('EnvConfig', **options)
    is_deeply_ok(result, app.config(), 'configuration of the application')
    return result, stderr.getvalue()


defaults = {
    'port': 3000,
    'ratio': 0.5,
    'debug': True,
    'secrets': ['default'],
    'ports': [80],
    'labels': {'tier': 'web'},
    'db': {'host': 'localhost', 'port': 5432, 'options': {}},
    'musicDir': '/music',
    'log-level': 'info',
    'none': None,
    'pm.max_children': 2,
}

with subtest('Types of the configuration'):
    env = {
        'MY_APP_PORT': '8080',
        'MY_APP_RATIO': '1',
        'MY_APP_DEBUG': 'off',
        'MY_APP_SECRETS': 's3cret,0ld',
        'MY_APP_PORTS': '80,443',
        'MY_APP_LABELS': 'zone=a',
        'MY_APP_DB__HOST': 'db.local',
        'MY_APP_DB__OPTIONS': 'ssl=on',
        'MY_APP_MUSICDIR': '/mnt',
        'MY_APP_LOG_LEVEL': 'debug',
        'MY_APP_NONE': 'some',
        'MY_APP_NEW__KEY': '1',
    }
    before = {**defaults, 'db': dict(defaults['db'])}
    expected = {
        'port': 8080,
        'ratio': 1.0,
        'debug': False,
        'secrets': ['s3cret', '0ld'],
        'ports': [80, 443],
        'labels': {'tier': 'web', 'zone': 'a'},
        'db': {'host': 'db.local', 'port': 5432, 'options': {'ssl': 'on'}},
        'musicDir': '/mnt',
        'log-level': 'debug',
        'none': 'some',
        'pm.max_children': 2,
        'new': {'key': '1'},
    }
    is_deeply_ok(configured(defaults, env), (expected, ''), 'merged')
    is_deeply_ok(defaults, before, 'the given configuration is as it was')

with subtest('Invalid values'):
    is_deeply_ok(
        configured({'port': 3000}, {'MY_APP_PORT': 'tcp://10.0.0.1:80'}),
        ({'port': 3000}, 'Value "tcp://10.0.0.1:80" invalid for option MY_APP_PORT (integer number expected)\n'),
        'value of the configuration',
    )
    is_deeply_ok(
        configured({'a': {'db': {'port': 1}}}, {'MY_APP_A__DB': 'x', 'MY_APP_A__NAME': 'y'}),
        ({'a': {'db': {'port': 1}, 'name': 'y'}}, 'Variable MY_APP_A__DB left out, as "db" has nested keys\n'),
        'a string does not replace a dict',
    )

with subtest('Options'):
    env = {'SHOP_DB__PORT': '5433', 'SHOP_SECRETS': 'a,b', 'SHOP_PORT': '1', 'SHOP_OTHER': 'x', 'MY_APP_PORT': '2'}
    options = {'prefix': 'SHOP_', 'options': ['db.port=i', 'secrets=s@', 'port=s']}
    expected = {'port': '1', 'db': {'port': 5433}, 'secrets': ['a', 'b'], 'other': 'x'}
    is_deeply_ok(configured({'port': 3000}, env, **options), (expected, ''), 'prefix and types')
    del expected['other']
    is_deeply_ok(configured({'port': 3000}, env, **options, strict=True), (expected, ''), 'strict')

with subtest('No configuration'):
    is_deeply_ok(configured({}, {'MY_APP_NAME': 'test'}), ({'name': 'test'}, ''), 'strings')
    is_deeply_ok(configured({'a': 1}, {}), ({'a': 1}, ''), 'no variables')
    is_deeply_ok(
        configured({'config_override': 1, 'a': 1}, {'MY_APP_A': '2'}), ({'config_override': 1, 'a': 1}, ''), 'override'
    )

with patch.dict(os.environ, {'TEST_DB__HOST': 'db.local'}):
    app.config(db={'host': 'localhost', 'port': 5432})
    plugin('EnvConfig', prefix='TEST_')

get('/', 'index')

t = Pyjo.Test.Pyjo.new()

with subtest('Helper and stash'):
    t.get_ok('/').status_is(200).content_is('db.local:5432\n')

done_testing()
