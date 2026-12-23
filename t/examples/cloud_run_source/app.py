import Pyjo.Test.Pyjo

from Pyjo.File import curfile
from Pyjo.Test import *

import os
import platform


# The service of examples/cloud_run_source on Cloud Run, at the URL of TEST_CLOUD_RUN_SOURCE_URL, which "tofu output -raw
# url" gives, or the application in this process otherwise
APP = curfile().dirname().dirname().dirname().sibling('examples', 'cloud_run_source', 'app', 'app.py')
URL = (os.environ.get('TEST_CLOUD_RUN_SOURCE_URL') or '').rstrip('/')

if URL:
    t = Pyjo.Test.Pyjo.new()
else:
    os.environ['PYJO_MODE'] = 'production'
    t = Pyjo.Test.Pyjo.new(APP)

with subtest('Hello'):
    t.get_ok(f'{URL}/').status_is(200).content_is('Hello Pyjoyment on Cloud Run, from its source!')

with subtest('Python'):
    t.get_ok(f'{URL}/python').status_is(200).json_has('/version')
    if URL:
        # The Python of the base image, with the certificates of Ubuntu
        t.json_like('/executable', r'^/opt/python3\.\d+/bin/python').json_like('/revision', r'^\S+-\d{5}-\w+$')
        ok((t.tx.res.json('/certificates') or 0) > 0, 'certificates of the system')
    else:
        t.json_is('/version', platform.python_version())

with subtest('Health checks'):
    t.get_ok(f'{URL}/health/live').status_is(200).content_like(r'^ok')
    t.get_ok(f'{URL}/health/ready').status_is(200).content_like(r'^ok')

with subtest('Not found'):
    t.get_ok(f'{URL}/missing').status_is(404)

done_testing()
