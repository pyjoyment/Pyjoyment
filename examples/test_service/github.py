import Pyjo.Test.Pyjo
import Pyjo.UserAgent

from Pyjo.Test import *

import os


# A test as any other, which pyjo-prove runs too, with a subtest for each step of the scenario, whose time is the time of
# the step; a user agent of its own verifies the certificates, which the one of Pyjo.Test.Pyjo, made for a local
# application, does not
t = Pyjo.Test.Pyjo.new()
t.ua = Pyjo.UserAgent.new()

# The API of GitHub allows 60 requests an hour without a token
if token := os.environ.get('GITHUB_TOKEN'):

    @t.ua.on('start')
    def authorize(ua, tx):
        if tx.req.url.host == 'api.github.com':
            tx.req.headers.authorization = f'Bearer {token}'


with subtest('github.com'):
    t.get_ok('https://github.com/').status_is(200).content_type_like(r'^text/html')

with subtest('api.github.com'):
    t.get_ok('https://api.github.com/repos/pyjoyment/Pyjoyment', {'Accept': 'application/vnd.github+json'})
    t.status_is(200).json_is('/full_name', 'pyjoyment/Pyjoyment')

with subtest('redirect to https'):
    t.get_ok('http://github.com/').status_is(301).header_is('Location', 'https://github.com/')

done_testing()
