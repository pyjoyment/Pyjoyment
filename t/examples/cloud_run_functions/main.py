import Pyjo.Test.Pyjo

from Pyjo.File import curfile
from Pyjo.Test import *

import os
import platform


# The function of examples/cloud_run_functions on Cloud Run, at the URL of TEST_CLOUD_RUN_FUNCTIONS_URL, which "tofu
# output -raw url" gives, or the application in this process otherwise
APP = curfile().dirname().dirname().dirname().sibling('examples', 'cloud_run_functions', 'function', 'main.py')
URL = (os.environ.get('TEST_CLOUD_RUN_FUNCTIONS_URL') or '').rstrip('/')

if URL:
    t = Pyjo.Test.Pyjo.new()
else:
    os.environ['PYJO_MODE'] = 'production'
    t = Pyjo.Test.Pyjo.new(APP)

with subtest('Hello'):
    t.get_ok(f'{URL}/').status_is(200).content_is('Hello Pyjoyment on Cloud Run functions!')

with subtest('Function'):
    t.get_ok(f'{URL}/function').status_is(200).json_has('/version')
    if URL:
        t.json_is('/target', 'hello').json_like('/revision', r'^\S+-\d{5}-\w+$').json_is('/url', f'{URL}/function')
    else:
        t.json_is('/version', platform.python_version())

with subtest('Body of the request'):
    t.post_ok(f'{URL}/echo', json={'hello': ['world', 1]}).status_is(200).json_is({'hello': ['world', 1]})
    big = {'text': 'x' * 1_000_000}
    t.post_ok(f'{URL}/echo', json=big).status_is(200).json_is(big)

with subtest('Action that waits'):
    t.get_ok(f'{URL}/later').status_is(200).content_is('Hello later!')

with subtest('Not found'):
    t.get_ok(f'{URL}/missing').status_is(404)

done_testing()
