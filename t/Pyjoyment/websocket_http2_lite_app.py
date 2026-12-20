import os
import runpy


# Not in Mojolicious: the tests of websocket_lite_app.py over HTTP/2, with the extended CONNECT of RFC 8441 of the
# client and the server, so that a WebSocket of an application is the same on both protocols

runpy.run_path(
    os.path.join(os.path.dirname(os.path.abspath(__file__)), 'websocket_lite_app.py'),
    init_globals={'HTTP2': True},
    run_name='__main__',
)
