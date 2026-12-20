"""
Open a WebSocket with Pyjo.UserAgent of the checkout, send a message and print
the answer of the route /ws of build_h2_app of lib.sh, which has the version of
HTTP that has reached the application, so that a proxy in front of it is known
to pass the WebSocket on, and with which version. Its exit status tells whether
it has answered, and the test point is the one of websocket_through of lib.sh.

Usage: python websocket.py URL
"""

import Pyjo.Promise
import Pyjo.UserAgent

import sys


url = sys.argv[1]
ua = Pyjo.UserAgent.new(inactivity_timeout=10)
answer = Pyjo.Promise.new()


def opened(ws):
    ws.on('message', lambda ws, msg: (answer.resolve(msg), ws.finish()))
    ws.send('hello')


results = []
ua.websocket_p(url).then(opened).catch(answer.reject)
Pyjo.Promise.race(answer, Pyjo.Promise.timeout(10, 'no answer')).then(results.append, results.append).wait()
ua.close()
print(results[0])
sys.exit(0 if str(results[0]).startswith('hello ') else 1)
