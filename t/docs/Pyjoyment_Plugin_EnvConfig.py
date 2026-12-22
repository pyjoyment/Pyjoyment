import Pyjo.File
import Pyjoyment
import Pyjoyment.Plugin.EnvConfig

from Pyjo.Test import *

import os

from unittest.mock import patch


tmp = Pyjo.File.tempdir()
file = tmp.child('myapp.toml').spew(
    'port = 3000\nsecrets = ["Change this secret"]\n\n[db]\nhost = "localhost"\nport = 5432\n'
)


def new():
    app = Pyjoyment.new(moniker='myapp')
    app.plugin('TOMLConfig', file=file.to_str())
    return app


with subtest('Synopsis'):
    with patch.dict(os.environ, {'MYAPP_DB__HOST': 'db.local', 'MYAPP_SECRETS': 's3cret,0ld'}):
        config = new().plugin('EnvConfig')
    expected = {'port': 3000, 'secrets': ['s3cret', '0ld'], 'db': {'host': 'db.local', 'port': 5432}}
    is_deeply_ok(config, expected, 'over the file')

    with patch.dict(os.environ, {'SHOP_DB__PORT': '5433', 'SHOP_SECRETS': 'a'}):
        app = Pyjoyment.new()
        config = app.plugin('EnvConfig', prefix='SHOP_', options=['db.port=i', 'secrets=s@'])
    is_deeply_ok(config, {'db': {'port': 5433}, 'secrets': ['a']}, 'options')

with subtest('Description'):
    with patch.dict(os.environ, {'MYAPP_PORT': '8080'}):
        is_ok(new().plugin('EnvConfig')['port'], 8080, 'number')
    with patch.dict(os.environ, {'MYAPP_PORT': '8080', 'MYAPP_NAME': 'x'}):
        ok('name' not in new().plugin('EnvConfig', strict=True), 'strict')

with subtest('register'):
    with patch.dict(os.environ, {'SHOP_NAME': 'x'}):
        is_deeply_ok(Pyjoyment.Plugin.EnvConfig.new().register(Pyjoyment.new(), {'prefix': 'SHOP_'}), {'name': 'x'})
        ok(isinstance(Pyjoyment.Plugin.EnvConfig.new().register(Pyjoyment.new()), dict), 'default prefix')

done_testing()
