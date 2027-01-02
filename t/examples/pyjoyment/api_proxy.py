import Pyjo.IOLoop.Server
import Pyjo.Test.Pyjo

from Pyjo.File import curfile
from Pyjo.Test import *

import os


# The application of examples/pyjoyment/api_proxy.py, whose API is a route of the same application here, as its user
# agent requests a relative URL from it
APP = curfile().dirname().dirname().dirname().sibling('examples', 'pyjoyment', 'api_proxy.py')


def proxy(url, authorization=''):
    os.environ.update({'API_URL': url, 'API_AUTHORIZATION': authorization})
    return Pyjo.Test.Pyjo.new(APP)


def api(c):
    if c.param('query') == 'up(':
        return c.render(json={'status': 'error'}, status=400)
    c.res.headers.header('X-Api', 'yes')
    request = {'method': c.req.method, 'path': c.req.url.path.to_str(), 'headers': c.req.headers.to_dict()}
    c.render(json={**request, 'query': c.req.query_params.to_dict(), 'body': c.req.body_params.to_dict()})


with proxy('/upstream/', 'Bearer s3cret') as t, t.app.ua:
    t.app.routes.any('/upstream/api/v1/:endpoint', api)

    with subtest('GET'):
        t.get_ok('/api/v1/query?query=up&time=1').status_is(200).header_is('X-Api', 'yes')
        t.json_is('/method', 'GET').json_is('/path', '/upstream/api/v1/query')
        t.json_is('/query', {'query': 'up', 'time': '1'}).json_is('/body', {})

    with subtest('POST'):
        t.post_ok('/api/v1/query_range', form={'query': 'up', 'step': '15'}).status_is(200)
        t.json_is('/method', 'POST').json_is('/path', '/upstream/api/v1/query_range')
        t.json_is('/query', {}).json_is('/body', {'query': 'up', 'step': '15'})

    with subtest('Parameter with several values'):
        t.get_ok('/api/v1/query?query=up&match=a&match=b').status_is(200).json_is('/query/match', ['a', 'b'])

    with subtest('Headers'):
        # The credentials are the ones of the proxy, and those of the client do not reach the API
        t.get_ok('/api/v1/query', {'Authorization': 'Bearer client', 'Cookie': 'a=b', 'X-Client': 'yes'}).status_is(200)
        t.json_is('/headers/Authorization', 'Bearer s3cret')
        t.json_hasnt('/headers/Cookie').json_hasnt('/headers/X-Client')

    with subtest('Compression'):
        t.get_ok('/api/v1/query', {'Accept-Encoding': 'br'}).status_is(200).json_is('/headers/Accept-Encoding', 'br')

        # A client without the header, as curl, does not get the gzip that the user agent of the proxy asks for
        t.ua.once('start', lambda ua, tx: tx.req.headers.remove('Accept-Encoding'))
        t.get_ok('/api/v1/query').status_is(200).json_is('/headers/Accept-Encoding', 'identity')

    with subtest('Error of the API'):
        t.get_ok('/api/v1/query', form={'query': 'up('}).status_is(400).json_is({'status': 'error'})

    with subtest('Nothing else is passed on'):
        t.get_ok('/api/v1/labels').status_is(404)
        t.delete_ok('/api/v1/query').status_is(404)

with subtest('Without credentials'), proxy('/upstream') as t, t.app.ua:
    t.app.routes.any('/upstream/api/v1/:endpoint', api)
    t.get_ok('/api/v1/query').status_is(200).json_hasnt('/headers/Authorization')

with subtest('API that does not answer'), proxy(f'http://127.0.0.1:{Pyjo.IOLoop.Server.object.generate_port()}') as t:
    t.get_ok('/api/v1/query').status_is(502).content_is('Bad Gateway')

done_testing()
