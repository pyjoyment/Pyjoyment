from Pyjoyment.Lite import *

import os


# A reverse proxy that adds the credentials of an API, here the one of Prometheus, so that its clients do not need
# them, as API_AUTHORIZATION='Bearer <token>', and that passes on only the endpoints and the methods of its route
url = os.environ.get('API_URL', 'https://prometheus.demo.prometheus.io').rstrip('/')
authorization = os.environ.get('API_AUTHORIZATION')


@any(['GET', 'POST'], '/api/v1/:endpoint', endpoint=['query', 'query_range'])
async def query(c):
    # The parameters go into the query of GET or into the body of POST, and of the headers of the client only the
    # compression that it takes, as the user agent asks for gzip otherwise
    headers = {'Accept-Encoding': c.req.headers.accept_encoding or 'identity'}
    if authorization:
        headers['Authorization'] = authorization
    form = c.req.params.to_dict()
    tx = c.ua().build_tx(c.req.method, f'{url}/api/v1/{c.stash("endpoint")}', headers, form=form)

    # The response streams to the client as it comes, with its status and its headers
    try:
        await c.proxy.start_p(tx)
    except Exception as err:
        c.log().error(f'API does not answer: {err}')
        c.render(text='Bad Gateway', status=502)


app.start()
