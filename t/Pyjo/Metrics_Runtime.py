import Pyjo.Log
import Pyjo.Metrics
import Pyjo.Metrics.Export
import Pyjo.Metrics.Runtime
import Pyjo.Reactor

from Pyjo.Test import *

import collections
import gc
import json
import os
import platform
import sys
import threading
import time
import types

from unittest import mock


# Not in Mojolicious: Pyjo.Metrics.Runtime, the metrics of the process and of Python

CPYTHON = sys.implementation.name == 'cpython'
LINUX = sys.platform == 'linux'
WINDOWS = sys.platform == 'win32'


def metrics_of(**kwargs):
    # Metrics with a reader, and a log whose messages are kept
    metrics = Pyjo.Metrics.new(log=Pyjo.Log.new(level='warn'), **kwargs)
    messages = []
    metrics.log.unsubscribe('message').on('message', lambda log, level, *lines: messages.append(' '.join(lines)))
    metrics.add_reader(Pyjo.Metrics.Export.MetricReader.new())
    return metrics, messages


def collect(metrics):
    # The metrics of a collection by name
    return {
        metric.name: metric
        for resource_metrics in metrics.collect().resource_metrics
        for scope_metrics in resource_metrics.scope_metrics
        for metric in scope_metrics.metrics
    }


def values(metric):
    # The values of a metric by the only attribute that it has, or None
    return {next(iter(p.attributes.values()), None): p.value for p in metric.data.data_points}


metrics, messages = metrics_of()
runtime = Pyjo.Metrics.Runtime.new(metrics)

with subtest('Metrics of the platform'):
    is_ok(runtime.metrics, metrics, 'right metrics')
    expected = {'process.cpu.time', 'process.uptime', 'pyjo.info', 'python.info'}
    if CPYTHON:
        expected |= {'cpython.gc.collections', 'cpython.gc.collected_objects', 'cpython.gc.uncollectable_objects'}
        if sys.version_info >= (3, 15):
            expected.add('pyjo.gc.time')
    if not WINDOWS:
        expected |= {'process.context_switches', 'process.paging.faults'}
    if LINUX:
        expected |= {'process.memory.usage', 'process.thread.count'}
    if LINUX or sys.platform == 'darwin':
        expected.add('process.unix.file_descriptor.count')
    collected = collect(metrics)
    is_deeply_ok(sorted(collected), sorted(expected), 'right metrics')
    gauges = sorted(name for name, m in collected.items() if isinstance(m.data, Pyjo.Metrics.Export.Gauge))
    is_deeply_ok(gauges, ['process.uptime', 'pyjo.info', 'python.info'], 'right gauges')
    up_down = {
        name for name, m in collected.items() if isinstance(m.data, Pyjo.Metrics.Export.Sum) and not m.data.is_monotonic
    }
    memory = {'process.memory.usage', 'process.thread.count', 'process.unix.file_descriptor.count'}
    is_deeply_ok(sorted(up_down), sorted(memory & expected), 'right up-down counters')
    is_deeply_ok(messages, [], 'no callback failed')

with subtest('Garbage collector'):
    if not CPYTHON:
        skip('CPython only')
    else:
        before = collect(metrics)
        cycle = []
        cycle.append(cycle)
        del cycle
        gc.collect()
        after = collect(metrics)
        is_deeply_ok(sorted(values(after['cpython.gc.collections'])), [0, 1, 2], 'a series for each generation')
        for name in ('cpython.gc.collections', 'cpython.gc.collected_objects'):
            cmp_ok(sum(values(after[name]).values()), '>', sum(values(before[name]).values()), name)
        if 'pyjo.gc.time' in after:
            cmp_ok(sum(values(after['pyjo.gc.time']).values()), '>', 0, 'pyjo.gc.time')

with subtest('CPU'):
    before = values(collect(metrics)['process.cpu.time'])
    start = time.process_time()
    while time.process_time() - start < 0.1:
        pass
    after = values(collect(metrics)['process.cpu.time'])
    is_deeply_ok(sorted(after), ['system', 'user'], 'right modes')
    cmp_ok(sum(after.values()), '>', sum(before.values()), 'CPU time increases')

    if not WINDOWS:
        import resource

        # Not rounded to a tick of the clock, as the ones of os.times()
        before = resource.getrusage(resource.RUSAGE_SELF)
        observed = values(collect(metrics)['process.cpu.time'])
        after = resource.getrusage(resource.RUSAGE_SELF)
        ok(before.ru_utime <= observed['user'] <= after.ru_utime, 'right user time')
        ok(before.ru_stime <= observed['system'] <= after.ru_stime, 'right system time')

with subtest('Context switches and page faults'):
    if WINDOWS:
        skip('Not on Windows')
    else:
        before = values(collect(metrics)['process.context_switches'])
        for _ in range(10):
            time.sleep(0.001)
        collected = collect(metrics)
        after = values(collected['process.context_switches'])
        is_deeply_ok(sorted(after), ['involuntary', 'voluntary'], 'right types of switches')
        cmp_ok(sum(after.values()), '>=', sum(before.values()), 'do not decrease')
        faults = values(collected['process.paging.faults'])
        is_deeply_ok(sorted(faults), ['major', 'minor'], 'right types of faults')
        cmp_ok(faults['minor'], '>', 0, 'minor faults')

with subtest('Memory'):
    if not LINUX:
        skip('Linux only')
    else:
        before = values(collect(metrics)['process.memory.usage'])[None]
        data = bytearray(os.urandom(1) * 50_000_000)
        after = values(collect(metrics)['process.memory.usage'])[None]
        cmp_ok(after - before, '>', 40_000_000, 'the memory in use, in bytes')
        del data

with subtest('Threads'):
    if not LINUX:
        skip('Linux only')
    else:
        before = values(collect(metrics)['process.thread.count'])[None]
        event = threading.Event()
        threads = [threading.Thread(target=event.wait) for _ in range(3)]
        for thread in threads:
            thread.start()
        is_ok(values(collect(metrics)['process.thread.count'])[None], before + 3, 'three more')
        event.set()
        for thread in threads:
            thread.join()

with subtest('File descriptors'):
    if not (LINUX or sys.platform == 'darwin'):
        skip('Linux and macOS only')
    else:

        def opened():
            count = 0
            for fd in range(1024):
                try:
                    os.fstat(fd)
                    count += 1
                except OSError:
                    pass
            return count

        name = 'process.unix.file_descriptor.count'
        is_ok(values(collect(metrics)[name])[None], opened(), 'without the one that reads them')
        files = [open(os.devnull) for _ in range(5)]
        is_ok(values(collect(metrics)[name])[None], opened(), 'with the files that are open')
        for f in files:
            f.close()

with subtest('Uptime'):
    before = values(collect(metrics)['process.uptime'])[None]
    time.sleep(0.05)
    after = values(collect(metrics)['process.uptime'])[None]
    cmp_ok(before, '>=', 0, 'since the module was loaded')
    cmp_ok(after, '>', before, 'increases')

with subtest('Python'):
    (point,) = collect(metrics)['python.info'].data.data_points
    is_ok(point.value, 1, 'always 1')
    is_ok(point.attributes['implementation'], platform.python_implementation(), 'right implementation')
    is_ok(point.attributes['version'], platform.python_version(), 'right version')
    numbers = [point.attributes[name] for name in ('major', 'minor', 'patchlevel')]
    is_deeply_ok(numbers, list(platform.python_version_tuple()), 'right numbers')

with subtest('Pyjoyment'):
    (point,) = collect(metrics)['pyjo.info'].data.data_points
    is_ok(point.value, 1, 'always 1')
    is_ok(point.attributes['reactor'], Pyjo.Reactor.detect(), 'right reactor')
    is_ok(point.attributes.get('version'), metrics.resource.get('telemetry.sdk.version'), 'right version')

    # A reactor that does not load is replaced by the default one, which the metric tells
    for reactor, expected in (
        ('Pyjo.Reactor.Poll', 'Pyjo.Reactor.Poll'),
        ('Pyjo.Reactor.DoesNotExist', 'Pyjo.Reactor.Asyncio'),
    ):
        with mock.patch.dict(os.environ, PYJO_REACTOR=reactor):
            (point,) = collect(metrics)['pyjo.info'].data.data_points
        is_ok(point.attributes['reactor'], expected, f'PYJO_REACTOR={reactor}')

    with mock.patch.object(Pyjo.Metrics.Runtime, '_version', None):
        (point,) = collect(metrics)['pyjo.info'].data.data_points
    is_deeply_ok(sorted(point.attributes), ['reactor'], 'no version when it is not installed')

with subtest('Resource'):
    is_ok(metrics.resource['process.runtime.name'], sys.implementation.name, 'right name')
    version = '.'.join(str(n) for n in sys.implementation.version[:3])
    like_ok(metrics.resource['process.runtime.version'], rf'^{version}', 'right version')
    is_ok(metrics.resource['process.runtime.description'], sys.version, 'right description')
    is_ok(metrics.collect().resource_metrics[0].resource.attributes['process.runtime.name'], sys.implementation.name)

    other, _ = metrics_of(resource={'process.runtime.description': 'mine'})
    Pyjo.Metrics.Runtime.new(other)
    is_ok(other.resource['process.runtime.description'], 'mine', 'not replaced')

    # A Python that is not final yet has the level and the serial too
    Version = collections.namedtuple('Version', 'major minor micro releaselevel serial')
    for version, expected in (
        (Version(3, 16, 0, 'candidate', 1), '3.16.0.candidate.1'),
        (Version(3, 16, 0, 'final', 0), '3.16.0'),
    ):
        with mock.patch.object(sys, 'implementation', types.SimpleNamespace(name='cpython', version=version)):
            attributes = Pyjo.Metrics.Runtime._runtime()
        is_ok(attributes['process.runtime.version'], expected, f'version {expected}')

with subtest('Platform without the metrics'):
    # Neither /proc nor /dev/fd, and the garbage collector of PyPy
    other, messages = metrics_of()
    Pyjo.Metrics.Runtime.new(other)
    with (
        mock.patch.object(Pyjo.Metrics.Runtime, 'open', side_effect=FileNotFoundError, create=True),
        mock.patch.object(os, 'listdir', side_effect=FileNotFoundError),
        mock.patch.object(gc, 'get_stats', return_value='Total memory consumed'),
        mock.patch.object(sys, 'platform', 'win32'),
    ):
        names = sorted(collect(other))
    is_deeply_ok(names, ['process.cpu.time', 'process.uptime', 'pyjo.info', 'python.info'], 'left out')
    is_deeply_ok(messages, [], 'no callback failed')

with subtest('Singleton'):
    resource = dict(Pyjo.Metrics.singleton.resource)
    is_ok(Pyjo.Metrics.Runtime.new().metrics, Pyjo.Metrics.singleton, 'the global metrics by default')
    ok(not Pyjo.Metrics.singleton.recording, 'nothing is recorded without a reader')
    Pyjo.Metrics.singleton.resource.clear()
    Pyjo.Metrics.singleton.resource.update(resource)

with subtest('Fork'):
    if not hasattr(os, 'fork'):
        skip('No fork')
    else:
        time.sleep(0.2)
        for _ in range(100):
            gc.collect(1)

        def state():
            collected = collect(metrics)
            gc_names = [name for name in collected if '.gc.' in name]
            return {
                'gc': {name: list(values(collected[name]).values()) for name in gc_names},
                'cpu': sum(values(collected['process.cpu.time']).values()),
                'uptime': values(collected['process.uptime'])[None],
            }

        parent = state()
        r, w = os.pipe()
        if not (pid := os.fork()):
            status = 1
            try:
                os.write(w, json.dumps(state()).encode())
                status = 0
            finally:
                os._exit(status)
        os.close(w)
        with open(r, 'rb') as f:
            child = json.loads(f.read())
        os.waitpid(pid, 0)
        if CPYTHON:
            cmp_ok(parent['gc']['cpython.gc.collections'][1], '>=', 100, 'collections of the parent')
            cmp_ok(child['gc']['cpython.gc.collections'][1], '<', 100, 'not in the child')
        for name, numbers in child['gc'].items():
            ok(all(n >= 0 for n in numbers), f'{name} is not negative')
        cmp_ok(child['cpu'], '<', parent['cpu'], 'CPU time of the child')
        cmp_ok(child['uptime'], '<', parent['uptime'], 'uptime of the child')

done_testing()
