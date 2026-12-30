import Pyjo.Test.Pyjo
import Pyjoyment

from Pyjo.Test import *

import os


# A request whose body is over a limit, to an adapter of an application of another framework, which has no
# is_limit_exceeded to check: the application is not called, so each response that is not 413 is one that it gave for a
# body that was cut off. The path is the one that the adapter is mounted on, and the rest of it one of the application
def check(adapter, rest=''):
    app = Pyjoyment.new()
    app.log.level = 'fatal'
    app.max_request_size = 2000

    # Too many parameters, which are over a limit once they are read, of a body that is whole
    @app.hook('before_dispatch')
    def read(c):
        if c.req.headers.header('X-Read'):
            c.req.max_params = 2
            c.stash({'read': c.req.params.to_dict()})

    app.plugin('Mount', {'/limit': adapter})
    t = Pyjo.Test.Pyjo.new(app)
    path = f'/limit{rest}'

    t.post_ok(path, b'x' * 1000).status_is(200)

    with adapter.log.capture('warn') as messages:
        t.post_ok(path, b'x' * 5000).status_is(413).content_is('Request Entity Too Large')
        t.header_is('Connection', 'close')
    like_ok(str(messages), r'Maximum message size exceeded, 413 without a call of the application', 'right message')

    # The next request has a connection of its own
    t.post_ok(path, b'x' * 1000).status_is(200)

    # Chunked, without a length
    tx = t.ua.build_tx('POST', path)
    tx.req.content.write_chunk(b'x' * 3000).write_chunk(b'x' * 2000).write_chunk(b'')
    t.request_ok(tx).status_is(413)

    # Multipart, over the size and with too many parts
    t.post_ok(path, form={'file': {'content': 'x' * 5000, 'filename': 'x.txt'}}).status_is(413)
    app.max_request_size = 0
    t.post_ok(path, b'x' * 5000).status_is(200)
    with environment(PYJO_MAX_PARTS='2'):
        form = {name: {'content': 'x', 'filename': 'x.txt'} for name in ('a', 'b', 'c', 'd')}
        with adapter.log.capture('warn') as messages:
            t.post_ok(path, form=form).status_is(413)
        like_ok(str(messages), r'Maximum number of parts exceeded', 'right message')

    # A whole body, although the flag of the request is set
    t.post_ok(path, {'X-Read': '1'}, form={'a': '1', 'b': '2', 'c': '3'}).status_is(200)

    # Without a route
    with environment(PYJO_MAX_MESSAGE_SIZE='2000'):
        t = Pyjo.Test.Pyjo.new(adapter)
        # The variable is the limit of a response too
        t.ua.max_response_size = 0
        t.post_ok(rest or '/', b'x' * 1000).status_is(200)
        t.post_ok(rest or '/', b'x' * 5000).status_is(413).content_is('Request Entity Too Large')


class environment:
    def __init__(self, **values):
        self.values = values

    def __enter__(self):
        self.saved = {name: os.environ.get(name) for name in self.values}
        os.environ.update(self.values)

    def __exit__(self, *args):
        for name, value in self.saved.items():
            if value is None:
                del os.environ[name]
            else:
                os.environ[name] = value


if __name__ == '__main__':
    plan(skip_all='helper module, not a test')
