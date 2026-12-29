import Pyjoyment

from Pyjo.Test import *

import threading


# The threads of Pyjo.Server.Prethread match the first requests of one application at the same time
def match(app, path):
    c = app.build_controller()
    c.req.method = 'GET'
    c.req.url.path = path
    app.routes.match(c)
    return c.match.stack[-1]['text'] if c.match.stack else None


with subtest('Request of another thread while the routes are indexed'):
    app = Pyjoyment.new()
    app.log.level = 'fatal'
    for name in ('first', 'second', 'third'):
        app.routes.get(f'/{name}/:id', {'text': name})
    results = {}

    # The index has the first route only when it asks the second one for its prefixes
    route = app.routes.children[1]
    prefixes = route._prefixes

    def indexed():
        del route._prefixes
        thread = threading.Thread(target=lambda: results.update(other=match(app, '/third/2')))
        thread.start()
        thread.join()
        return prefixes()

    route._prefixes = indexed
    results['first'] = match(app, '/third/1')
    is_deeply_ok(results, {'first': 'third', 'other': 'third'}, 'route found in both threads')
    is_ok(match(app, '/second/3'), 'second', 'route found with the index')

done_testing()
