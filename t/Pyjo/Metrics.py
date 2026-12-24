import Pyjo.Log
import Pyjo.Metrics
import Pyjo.Metrics.Export

from Pyjo.Metrics import Observation
from Pyjo.String.Bytes import b
from Pyjo.Test import *

import asyncio
import os
import re
import threading
import time


# Not in Mojolicious: Pyjo.Metrics, the metrics with the API of OpenTelemetry


def metrics_of(**kwargs):
    # Metrics with a reader, and a log whose messages are kept
    metrics = Pyjo.Metrics.new(log=Pyjo.Log.new(level='warn'), **kwargs)
    messages = []
    metrics.log.unsubscribe('message').on('message', lambda log, level, *lines: messages.append(' '.join(lines)))
    reader = Pyjo.Metrics.Export.MetricReader.new()
    metrics.add_reader(reader)
    return metrics, reader, messages


def points(reader):
    # The metrics of a collection by name, with their data points by their attributes, sorted
    collected = {}
    for resource_metrics in reader.collect().resource_metrics:
        for scope_metrics in resource_metrics.scope_metrics:
            for metric in scope_metrics.metrics:
                collected[metric.name] = metric
    return collected


def values(metric):
    return sorted((tuple(sorted(p.attributes.items())), p.value) for p in metric.data.data_points)


with subtest('Nothing is recorded without a reader'):
    metrics = Pyjo.Metrics.new()
    ok(not metrics.recording, 'not recording')
    counter = metrics.meter('test').create_counter('test.counter')
    counter.add(1)
    reader = Pyjo.Metrics.Export.MetricReader.new()
    metrics.add_reader(reader)
    ok(metrics.recording, 'recording')
    is_ok(reader.metrics, metrics, 'added')
    is_deeply_ok(points(reader), {}, 'nothing recorded before')
    counter.add(2)
    is_deeply_ok(values(points(reader)['test.counter']), [((), 2)], 'recorded after')
    reader.shutdown()
    ok(not metrics.recording, 'not recording again')
    is_ok(reader.metrics, None, 'removed')
    counter.add(3)
    metrics.add_reader(reader)
    is_deeply_ok(values(points(reader)['test.counter']), [((), 2)], 'state kept, nothing recorded while removed')
    throws_ok(
        lambda: Pyjo.Metrics.Export.MetricReader.new().collect(), 'The reader is not added to metrics', 'no metrics'
    )

with subtest('Counter'):
    metrics, reader, messages = metrics_of()
    counter = metrics.meter('test').create_counter('test.requests', unit='{request}', description='Requests.')
    counter.add(1, {'method': 'GET', 'status': 200})
    counter.add(2, {'status': 200, 'method': 'GET'})
    counter.add(1.5, {'method': 'POST', 'status': 201})
    counter.add(-1, {'method': 'GET', 'status': 200})
    metric = points(reader)['test.requests']
    is_ok(metric.unit, '{request}', 'right unit')
    is_ok(metric.description, 'Requests.', 'right description')
    isa_ok(metric.data, Pyjo.Metrics.Export.Sum)
    ok(metric.data.is_monotonic, 'monotonic')
    is_ok(metric.data.aggregation_temporality, Pyjo.Metrics.Export.AggregationTemporality.CUMULATIVE, 'cumulative')
    is_deeply_ok(
        values(metric),
        [((('method', 'GET'), ('status', 200)), 3), ((('method', 'POST'), ('status', 201)), 1.5)],
        'attributes in any order are one series',
    )
    like_ok(messages[0], r'Counter "test\.requests" does not add negative -1', 'negative rejected')
    point = metric.data.data_points[0]
    ok(0 < point.start_time_unix_nano <= point.time_unix_nano, 'right times')
    is_deeply_ok(values(points(reader)['test.requests'])[0], ((('method', 'GET'), ('status', 200)), 3), 'cumulative')

    # A sequence of any type is a tuple, and a subclass of a string the string that it is
    tags = metrics.meter('test').create_counter('test.tags')
    tags.add(1, {'tags': ['a', 'b'], 'size': 1.5, 'cached': True})
    tags.add(1, {'cached': True, 'size': 1.5, 'tags': ('a', 'b')})
    tags.add(1, {'name': b('shop').decode()})
    tags.add(1, {'name': 'shop'})
    is_deeply_ok(
        values(points(reader)['test.tags']),
        [((('cached', True), ('size', 1.5), ('tags', ('a', 'b'))), 2), ((('name', 'shop'),), 2)],
        'values of all types',
    )

with subtest('Up-down counter'):
    metrics, reader, messages = metrics_of()
    active = metrics.meter('test').create_up_down_counter('test.active')
    active.add(1)
    active.add(1)
    active.add(-3)
    metric = points(reader)['test.active']
    ok(not metric.data.is_monotonic, 'not monotonic')
    is_deeply_ok(values(metric), [((), -1)], 'right value')
    active.add(3)
    reader.shutdown()
    active.add(-1)
    metrics.add_reader(reader)
    is_deeply_ok(values(points(reader)['test.active']), [((), 1)], 'right value after a decrement without a reader')

    metrics = Pyjo.Metrics.new()
    active = metrics.meter('test').create_up_down_counter('test.active')
    active.add(1)
    metrics.add_reader(reader)
    is_deeply_ok(points(reader), {}, 'nothing recorded before the first reader')

with subtest('Gauge'):
    metrics, reader, messages = metrics_of()
    gauge = metrics.meter('test').create_gauge('test.temperature', unit='Cel')
    gauge.set(20.5, {'room': 'a'})
    gauge.set(21, {'room': 'a'})
    gauge.set(19, {'room': 'b'})
    metric = points(reader)['test.temperature']
    isa_ok(metric.data, Pyjo.Metrics.Export.Gauge)
    is_deeply_ok(values(metric), [((('room', 'a'),), 21), ((('room', 'b'),), 19)], 'last values')

with subtest('Histogram'):
    metrics, reader, messages = metrics_of()
    meter = metrics.meter('test')
    histogram = meter.create_histogram('test.size', unit='By')
    is_deeply_ok(histogram.boundaries, Pyjo.Metrics.DEFAULT_BOUNDARIES, 'default boundaries')
    histogram = meter.create_histogram('test.duration', unit='s', explicit_bucket_boundaries_advisory=[1, 0.1])
    is_deeply_ok(histogram.boundaries, (0.1, 1.0), 'boundaries of the advice, sorted')
    for value in (0.05, 0.1, 0.5, 1, 7):
        histogram.record(value, {'step': 'pay'})
    histogram.record(0.2)
    metric = points(reader)['test.duration']
    isa_ok(metric.data, Pyjo.Metrics.Export.Histogram)
    point = next(p for p in metric.data.data_points if p.attributes == {'step': 'pay'})
    is_deeply_ok(point.bucket_counts, (2, 2, 1), 'a bound in the bucket that it ends')
    is_deeply_ok(point.explicit_bounds, (0.1, 1.0), 'right bounds')
    is_ok(point.count, 5, 'right count')
    is_ok(point.sum, 8.65, 'right sum')
    is_ok(point.min, 0.05, 'right min')
    is_ok(point.max, 7, 'right max')
    ok('test.size' not in points(reader), 'no data points, no metric')
    data = points(reader)['test.duration']
    histogram.record(0.3, {'step': 'pay'})
    is_deeply_ok(
        next(p for p in data.data.data_points if p.attributes == {'step': 'pay'}).bucket_counts,
        (2, 2, 1),
        'collected data does not change',
    )

with subtest('time'):
    metrics, reader, messages = metrics_of()
    histogram = metrics.meter('test').create_histogram('test.duration', unit='s')

    with histogram.time({'step': 'block'}):
        pass

    @histogram.time({'step': 'call'})
    def call(value):
        return value * 2

    @histogram.time({'step': 'coroutine'})
    async def coroutine(value):
        # The loop of asyncio may wake a sleep up early by the resolution of its clock, 15.6 ms on Windows before Python 3.13
        start = time.perf_counter()
        while time.perf_counter() - start < 0.01:
            await asyncio.sleep(0.001)
        return value * 3

    is_ok(call(2), 4, 'right result')
    is_ok(call.__name__, 'call', 'right name')
    is_ok(asyncio.run(coroutine(2)), 6, 'right result')

    def error():
        with histogram.time({'step': 'error'}):
            return 1 / 0

    throws_ok(error, ZeroDivisionError, 'raised')
    steps = {p.attributes['step']: p for p in points(reader)['test.duration'].data.data_points}
    is_deeply_ok(sorted(steps), ['block', 'call', 'coroutine', 'error'], 'each timed')
    ok(steps['coroutine'].sum >= 0.01, 'until the coroutine is done')
    ok(all(p.count == 1 for p in steps.values()), 'once each')

with subtest('Observable instruments'):
    metrics, reader, messages = metrics_of()
    meter = metrics.meter('test')
    total = [0]

    def queue(options):
        isa_ok(options, Pyjo.Metrics.CallbackOptions)
        return [Observation(3, {'queue': 'mail'}), Observation(5, {'queue': 'sms', 'tags': ['a', 'b']})]

    meter.create_observable_gauge('test.queue.size', callbacks=[queue])
    meter.create_observable_counter('test.cpu', callbacks=[lambda options: [Observation(total[0])]], unit='s')
    meter.create_observable_up_down_counter('test.connections', callbacks=[lambda options: [Observation(-2)]])
    meter.create_observable_gauge('test.broken', callbacks=[lambda options: 1 / 0])
    total[0] = 7
    collected = points(reader)
    isa_ok(collected['test.queue.size'].data, Pyjo.Metrics.Export.Gauge)
    is_deeply_ok(
        values(collected['test.queue.size']),
        [((('queue', 'mail'),), 3), ((('queue', 'sms'), ('tags', ('a', 'b'))), 5)],
        'observations with their attributes',
    )
    ok(collected['test.cpu'].data.is_monotonic, 'monotonic')
    is_deeply_ok(values(collected['test.cpu']), [((), 7)], 'observed at the collection')
    ok(not collected['test.connections'].data.is_monotonic, 'not monotonic')
    ok('test.broken' not in collected, 'a callback that fails gives nothing')
    like_ok(messages[-1], r'Callback of "test\.broken" failed: division by zero', 'logged')

with subtest('Meters and instruments'):
    metrics, reader, messages = metrics_of()
    meter = metrics.meter('test', version='1.0', attributes={'library': 'test'})
    is_ok(metrics.meter('test', version='1.0'), meter, 'same meter')
    is_ok(metrics.get_meter('test', '1.0'), meter, 'same meter of get_meter')
    isnt_ok(metrics.meter('test'), meter, 'another meter of another version')
    counter = meter.create_counter('test.counter')
    is_ok(meter.create_counter('Test.Counter'), counter, 'same instrument, ignoring the case')
    throws_ok(
        lambda: meter.create_gauge('test.counter'), "Instrument 'test.counter' is a Counter already", 'another kind'
    )
    for name in ('', '1st', 'with space', 'x' * 256):
        throws_ok(
            lambda name=name: meter.create_counter(name), re.compile(r'^Invalid name of an instrument'), 'invalid name'
        )
    meter.create_counter('a_b.c/d-e').add(1)
    counter.add(1)
    scopes = reader.collect().resource_metrics[0].scope_metrics
    is_ok(len(scopes), 1, 'only meters with metrics')
    is_deeply_ok(
        scopes[0].scope,
        Pyjo.Metrics.Export.InstrumentationScope('test', '1.0', None, {'library': 'test'}),
        'right scope',
    )
    is_deeply_ok([m.name for m in scopes[0].metrics], ['test.counter', 'a_b.c/d-e'], 'in the order of creation')

with subtest('Resource'):
    environ = dict(os.environ)
    try:
        os.environ.pop('OTEL_SERVICE_NAME', None)
        os.environ.pop('OTEL_RESOURCE_ATTRIBUTES', None)
        resource = Pyjo.Metrics.new().resource
        is_ok(resource['service.name'], 'unknown_service', 'default service')
        is_ok(resource['telemetry.sdk.name'], 'pyjoyment', 'right SDK')
        is_ok(resource['telemetry.sdk.language'], 'python', 'right language')
        os.environ['OTEL_RESOURCE_ATTRIBUTES'] = 'service.name=env,deployment.environment.name=prod%2Cblue, team = shop'
        resource = Pyjo.Metrics.new().resource
        is_ok(resource['service.name'], 'env', 'service of the attributes')
        is_ok(resource['deployment.environment.name'], 'prod,blue', 'decoded')
        is_ok(resource['team'], 'shop', 'stripped')
        os.environ['OTEL_SERVICE_NAME'] = 'service'
        is_ok(Pyjo.Metrics.new().resource['service.name'], 'service', 'OTEL_SERVICE_NAME first')
        metrics, reader, messages = metrics_of(resource={'service.name': 'shop'})
        is_ok(metrics.resource['service.name'], 'shop', 'constructor first')
        metrics.meter('test').create_counter('test.counter').add(1)
        is_ok(reader.collect().resource_metrics[0].resource.attributes['service.name'], 'shop', 'collected')
    finally:
        os.environ.clear()
        os.environ.update(environ)

with subtest('Threads'):
    metrics, reader, messages = metrics_of()
    meter = metrics.meter('test')
    counter = meter.create_counter('test.counter')
    histogram = meter.create_histogram('test.histogram', explicit_bucket_boundaries_advisory=[10])
    collected = []

    def work(n):
        for i in range(1000):
            counter.add(1, {'thread': n % 2})
            histogram.record(i % 20)
            if i % 100 == 0:
                collected.append(points(reader))

    threads = [threading.Thread(target=work, args=(n,)) for n in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    collected_ = points(reader)
    is_deeply_ok(values(collected_['test.counter']), [((('thread', 0),), 4000), ((('thread', 1),), 4000)], 'all added')
    point = collected_['test.histogram'].data.data_points[0]
    is_ok(point.count, 8000, 'all recorded')
    is_deeply_ok(point.bucket_counts, (4400, 3600), 'all counted')
    ok(
        all(sum(p.bucket_counts) == p.count for c in collected for p in c['test.histogram'].data.data_points),
        'consistent',
    )

with subtest('Singleton'):
    isa_ok(Pyjo.Metrics.singleton, Pyjo.Metrics.object)
    is_ok(Pyjo.Metrics.singleton.meter('test'), Pyjo.Metrics.singleton.meter('test'), 'same meter')

done_testing()
