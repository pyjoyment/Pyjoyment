import Pyjo.IOLoop
import Pyjo.Metrics
import Pyjo.Test.Pyjo

from Pyjo.File import curfile
from Pyjo.Test import *

import os
import subprocess
import sys
import tempfile


ROOT = curfile().dirname().dirname().dirname().dirname()
EXAMPLE = ROOT.child('examples', 'test_service')

# The scenario runs in its directory, where the relative path of -l of the harness does not find Pyjoyment
os.environ['PYTHONPATH'] = ROOT.to_abs().to_str()

# A scenario waits for the file of TEST_SERVICE_GATE, which the test creates once it has requested the page before the
# first run: the request runs the event loop of the singleton, which the end of the run stops, so a run that ended
# during it, as one that dies at once on a slow runner, would end the request without its response
GATE = """
import os
import time

while not os.path.exists(os.environ['TEST_SERVICE_GATE']):
    time.sleep(0.01)
"""

SCENARIOS = {
    'passing.py': """
from Pyjo.Test import *

with subtest('first'):
    ok(True, 'fine')
with subtest('second'):
    is_ok(200, 200, 'right status')
done_testing()
""",
    'failing.py': """
from Pyjo.Test import *

with subtest('first'):
    ok(True, 'fine')
with subtest('second'):
    is_ok(500, 200, 'right status')
done_testing()
""",
    'dying.py': """
raise SystemExit('boom')
""",
}


# The service of examples/test_service/service.py, with a local scenario in the place of the one of GitHub, which the
# test loads without starting a server; its timer starts with the server of the user agent of the test, at its first
# request, and the test waits for the line of the log that ends the first run
def service(scenario):
    os.environ['TEST_SERVICE_SCENARIO'] = scenario
    os.environ['TEST_SERVICE_INTERVAL'] = '30'
    os.environ['TEST_SERVICE_GATE'] = gate = f'{scenario}.gate'
    t = Pyjo.Test.Pyjo.new(EXAMPLE.child('service.py'))
    lines = []

    def message(log, level, *msgs):
        lines.append(f'[{level}] {" ".join(msgs)}')
        if ' step=' not in lines[-1] and ' ok=' in lines[-1]:
            Pyjo.IOLoop.stop()

    with t.app.log.capture('info'):
        t.app.log.on('message', message)
        t.get_ok('/').status_is(503).json_is('/error', 'no run yet')
        Pyjo.File.path(gate).touch()
        timer = Pyjo.IOLoop.timer(30, lambda loop: loop.stop())
        Pyjo.IOLoop.start()
        Pyjo.IOLoop.remove(timer)
    return t, lines


with tempfile.TemporaryDirectory() as dir:
    for name, source in SCENARIOS.items():
        Pyjo.File.path(dir, name).spew(GATE + source, 'UTF-8')

    with subtest('A scenario that passes'):
        reader = Pyjo.Metrics.Export.MetricReader.new()
        Pyjo.Metrics.singleton.add_reader(reader)
        t, lines = service(os.path.join(dir, 'passing.py'))
        like_ok(lines[0], r'^\[info\] scenario=passing\.py step="first" ok=1 duration=\d+\.\d{3}$', 'first step')
        like_ok(lines[1], r'^\[info\] scenario=passing\.py step="second" ok=1 duration=\d+\.\d{3}$', 'second step')
        like_ok(lines[2], r'^\[info\] scenario=passing\.py ok=1 duration=\d+\.\d{3}$', 'the run')
        is_ok(len(lines), 3, 'a line for each step and one for the run')
        t.get_ok('/').status_is(200).json_is('/scenario', 'passing.py').json_is('/ok', True)
        t.json_is('/steps/0/name', 'first').json_is('/steps/1/name', 'second').json_is('/steps/1/ok', True)
        t.json_is('/errors', [])
        t.get_ok('/readyz').status_is(200)

        # The name of the script, not its path, which is another one in each deployment
        points = [
            (metric.name, point.attributes['script'], point.value)
            for scope_metrics in reader.collect().resource_metrics[0].scope_metrics
            if scope_metrics.scope.name == 'Pyjo.Prove'
            for metric in scope_metrics.metrics
            for point in metric.data.data_points
        ]
        in_ok(points, ('pyjo.prove.script.success', 'passing.py', 1), 'metrics')
        reader.shutdown()

    with subtest('A scenario that fails'):
        t, lines = service(os.path.join(dir, 'failing.py'))
        like_ok(lines[0], r'^\[info\] scenario=failing\.py step="first" ok=1 ', 'first step')
        like_ok(lines[1], r'^\[error\] scenario=failing\.py step="second" ok=0 ', 'second step')
        in_ok(lines, '[error] scenario=failing.py step="second" not ok 1 - right status', 'the failed assertion')
        in_ok(lines, '[error] scenario=failing.py step="second" #          got: 500', 'what it got')
        in_ok(lines, '[error] scenario=failing.py step="second" #     expected: 200', 'what it expected')
        like_ok(lines[-1], r'^\[error\] scenario=failing\.py ok=0 ', 'the run')
        t.get_ok('/').status_is(200).json_is('/ok', False).json_is('/steps/1/ok', False).json_is('/errors', [])

    with subtest('A scenario that dies'):
        t, lines = service(os.path.join(dir, 'dying.py'))
        in_ok(lines, '[error] scenario=dying.py No plan found in TAP output', 'no plan')
        in_ok(lines, '[error] scenario=dying.py boom', 'its standard error')
        like_ok(lines[-1], r'^\[error\] scenario=dying\.py ok=0 ', 'the run')
        t.get_ok('/').status_is(200).json_is('/ok', False).json_is('/steps', [])
        t.json_is('/errors', ['No plan found in TAP output', 'Non-zero exit status: 1'])


# The scenario of GitHub itself, as pyjo-prove would run it
@subtest('The scenario of GitHub', reruns=2, reruns_delay=10)
def _():
    if not (os.environ.get('TEST_ONLINE') or os.environ.get('TEST_ALL')):
        return skip('set TEST_ONLINE to enable this test (developer only!)', 1)
    out = subprocess.run(
        [sys.executable, EXAMPLE.child('github.py').to_str()],
        env={**os.environ, 'PYTHONPATH': ROOT.to_str()},
        capture_output=True,
        text=True,
    )
    # The output of the scenario tells which request failed, and how
    is_ok(out.returncode, 0, 'the scenario passes') or diag(out.stdout, out.stderr)


done_testing()
