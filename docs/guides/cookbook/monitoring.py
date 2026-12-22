import Pyjo.Prove

from Pyjoyment.Lite import *

import os
import sys


# The probes of the service itself, and the plugin of an exporter, as plugin('Prometheus')
plugin('Health')

directory = os.path.dirname(os.path.abspath(__file__))


# The scenario in a process of its own, for less time than there is between two runs, with its results in app.metrics
async def check(loop):
    result = await Pyjo.Prove.run_script_p(
        'scenario.py',
        [sys.executable],
        dict(os.environ),
        cwd=directory,
        ioloop=loop,
        capture_stderr=True,
        metrics=app.metrics,
        timeout=50,
    )
    for point in result.points:
        log = app.log.error if point.failed else app.log.info
        log(f'{result.path}: {point.name} {"failed" if point.failed else "ok"} {point.time:.3f}s')
    if not result.passed:
        app.log.error(*result.errors, *result.stderr)


# At the start of the server, and every minute
@hook('before_server_start')
def start(server, app):
    server.ioloop.next_tick(check)
    server.ioloop.recurring(60, check)


app.start()
