import Pyjo.Test.Pyjo
import Pyjo.UserAgent

from Pyjo.Test import *

import os


url = os.environ.get('SHOP_URL', 'https://shop.example.com')

# A user agent of its own, which verifies the certificate of the service, where the one of a test of an application
# does not
t = Pyjo.Test.Pyjo.new()
t.ua = Pyjo.UserAgent.new()

with subtest('ready'):
    t.get_ok(f'{url}/readyz').status_is(200)

with subtest('order'):
    t.post_ok(f'{url}/orders', json={'amount': 42}).status_is(201).json_is('/paid', True)

done_testing()
