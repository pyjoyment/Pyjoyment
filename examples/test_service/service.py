import Pyjo.Prove

from Pyjoyment.Lite import *

import os
import sys
import time


# The scenario, a test script of its own, and the seconds between its runs: the API of GitHub allows 60 requests an hour
# without a token
SCENARIO = os.environ.get(
    'TEST_SERVICE_SCENARIO', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'github.py')
)
INTERVAL = float(os.environ.get('TEST_SERVICE_INTERVAL', 60))

# The results of the last run, which GET / gives
last = None
running = False


# The scenario runs in a process of its own, as Pyjo.Test keeps its tests in the process and ends it with an atexit
# handler, one run at a time, with a time limit of its interval, in the event loop of the server, on any reactor
async def run(loop):
    global last, running
    if running:
        return
    running = True
    try:
        result = await Pyjo.Prove.run_script_p(
            os.path.basename(SCENARIO),
            [sys.executable],
            dict(os.environ),
            cwd=os.path.dirname(os.path.abspath(SCENARIO)),
            ioloop=loop,
            capture_stderr=True,
            metrics=app.metrics,
            timeout=INTERVAL,
        )
    finally:
        running = False

    # The results are in app.metrics too, for the plugin of an exporter, as plugin('Prometheus') of Pyjo-Prometheus

    # A line of the log for each step, which a metric of the logs, as of Loki or CloudWatch, reads, and the failed
    # assertions of a step that failed, with the diagnostics that Pyjo.Test writes
    name = result.path
    for point in result.points:
        if not point.failed:
            app.log.info(f'scenario={name} step="{point.name}" ok=1 duration={point.time:.3f}')
            continue
        app.log.error(f'scenario={name} step="{point.name}" ok=0 duration={point.time:.3f}')
        for line in point.diagnostics:
            if (line := line.strip()).startswith(('not ok', '#')) and not line.startswith('# Subtest'):
                app.log.error(f'scenario={name} step="{point.name}" {line}')

    # What failed the script itself, as dying, a bad plan or a timeout, with its standard error, where the exit status
    # that counts the failed tests is not one
    problems = [e for e in result.errors if not (result.failed and e.startswith('Non-zero exit status'))]
    for line in problems + (result.stderr if problems else []):
        app.log.error(f'scenario={name} {line}')

    log = app.log.info if result.passed else app.log.error
    log(f'scenario={name} ok={int(result.passed)} duration={result.time:.3f}')
    last = {
        'scenario': name,
        'ok': result.passed,
        'duration': round(result.time, 3),
        'finished': time.time(),
        'steps': [{'name': p.name, 'ok': not p.failed, 'duration': round(p.time, 3)} for p in result.points],
        'errors': problems,
    }


# The first run at once and the next ones with a timer, in the server that runs the application, as daemon does; the
# workers of prefork would each run it
@hook('before_server_start')
def start(server, app):
    server.ioloop.next_tick(run)
    server.ioloop.recurring(INTERVAL, run)


# The probes of liveness and readiness of Kubernetes
plugin('Health')


@get('/')
def index(c):
    if last is None:
        return c.render(json={'error': 'no run yet'}, status=503)
    c.render(json=last)


app.start()
