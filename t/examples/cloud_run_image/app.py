import Pyjo.Test.Pyjo

from Pyjo.File import curfile
from Pyjo.Test import *

import os
import platform


# The service of examples/cloud_run_image on Cloud Run, at the URL of TEST_CLOUD_RUN_IMAGE_URL, which "tofu output -raw
# url" gives, or the application in this process otherwise, with the headers of the proxy of Cloud Run
APP = curfile().dirname().dirname().dirname().sibling('examples', 'cloud_run_image', 'app', 'app.py')
URL = (os.environ.get('TEST_CLOUD_RUN_IMAGE_URL') or '').rstrip('/')

if URL:
    t = Pyjo.Test.Pyjo.new()
else:
    os.environ.update({'PYJO_MODE': 'production', 'PYJO_REVERSE_PROXY': '1'})
    os.environ.update({'K_SERVICE': 'pyjoyment', 'K_REVISION': 'pyjoyment-00001-abc'})
    t = Pyjo.Test.Pyjo.new(APP)

with subtest('Hello'):
    t.get_ok(f'{URL}/').status_is(200).content_is('Hello Pyjoyment on Cloud Run, on its public image!')

with subtest('Service'):
    if URL:
        t.get_ok(f'{URL}/service').status_is(200).json_is('/url', f'{URL}/service').json_has('/version')
    else:
        headers = {'Host': 'pyjoyment-abc.a.run.app', 'X-Forwarded-Proto': 'https'}
        t.get_ok('/service', headers).status_is(200).json_is('/url', 'https://pyjoyment-abc.a.run.app/service')
        t.json_is('/version', platform.python_version())
    t.json_like('/service', r'^\S+$').json_like('/revision', r'^\S+-\d{5}-\w+$')

with subtest('Health checks'):
    t.get_ok(f'{URL}/health/live').status_is(200).content_like(r'^ok')
    t.get_ok(f'{URL}/health/ready').status_is(200).content_like(r'^ok')

with subtest('WebSocket'):
    # "ws" and "wss" for "http" and "https"
    t.websocket_ok(f'{URL.replace("http", "ws", 1)}/echo').send_ok('hello').message_ok()
    t.message_is('echo: hello').finish_ok()

with subtest('Not found'):
    t.get_ok(f'{URL}/missing').status_is(404)

done_testing()
