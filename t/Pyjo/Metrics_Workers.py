import Pyjo.Log
import Pyjo.Metrics
import Pyjo.Metrics.Export
import Pyjo.Metrics.Workers

from Pyjo.File import path
from Pyjo.Metrics import Observation
from Pyjo.Test import *

import math
import os
import sys


# Not in Mojolicious: Pyjo.Metrics.Workers, the metrics of the workers of a server, each of which is a process: here each
# has a Pyjo.Metrics of its own


def process(manager=None, id=None, name=''):
    # The metrics of a process with their reader, and the messages of their log
    metrics = Pyjo.Metrics.new(log=Pyjo.Log.new(level='warn')).add_reader(Pyjo.Metrics.Export.MetricReader.new())
    messages = []
    metrics.log.unsubscribe('message').on('message', lambda log, level, *lines: messages.append(' '.join(lines)))
    dir = None if manager is None else manager.dir
    return Pyjo.Metrics.Workers.new(metrics, dir=dir, id=id, name=name), metrics.meter('test'), messages


def metrics_of(workers):
    return {
        metric.name: metric.data
        for resource_metrics in workers.collect().resource_metrics
        for scope_metrics in resource_metrics.scope_metrics
        for metric in scope_metrics.metrics
    }


def values(data):
    return sorted((tuple(sorted(p.attributes.items())), p.value) for p in data.data_points)


with subtest('Sum of the counters'):
    manager, meter, _ = process()
    meter.create_counter('hits').add(1, {'code': 200})
    manager.save()
    one, meter1, _ = process(manager, 1, '0')
    two, meter2, _ = process(manager, 2, '1')
    hits1, hits2 = meter1.create_counter('hits'), meter2.create_counter('hits')
    hits1.add(2, {'code': 200})
    hits2.add(4, {'code': 200})
    hits2.add(0.5, {'code': 500, 'tags': ['a', 'b']})
    active1, active2 = meter1.create_up_down_counter('active'), meter2.create_up_down_counter('active')
    active1.add(3)
    active2.add(2)
    one.save()

    expected = [((('code', 200),), 7), ((('code', 500), ('tags', ('a', 'b'))), 0.5)]
    data = metrics_of(two)
    is_deeply_ok(values(data['hits']), expected, 'the manager and the workers, with the attributes')
    ok(data['hits'].is_monotonic, 'a counter')
    is_deeply_ok(values(data['active']), [((), 5)], 'sum of the up-down counters')
    ok(not data['active'].is_monotonic, 'an up-down counter')
    is_ok(data['hits'].data_points[0].start_time_unix_nano, manager.metrics._start, 'since the start of the manager')

    # The process that collects has saved its own metrics, which any other process then gives
    hits1.add(10, {'code': 200})
    is_deeply_ok(values(metrics_of(one)['hits'])[0], ((('code', 200),), 17), 'its own ones are current')
    is_deeply_ok(values(metrics_of(two)['hits'])[0], ((('code', 200),), 17), 'not lower in another process')
    is_deeply_ok(values(metrics_of(manager)['hits'])[0], ((('code', 200),), 17), 'the manager')

    # A worker that has stopped
    manager.stopped(1)
    data = metrics_of(two)
    is_deeply_ok(values(data['hits'])[0], ((('code', 200),), 17), 'its counters stay')
    is_deeply_ok(values(data['active']), [((), 2)], 'its up-down counters do not')
    is_deeply_ok(sorted(os.listdir(manager.dir)), ['2.json', 'manager.json'], 'its file is removed')
    manager.stopped(3)
    is_deeply_ok(values(metrics_of(two)['hits'])[0], ((('code', 200),), 17), 'a worker without a file')

    # A file that is still there, as between the write of the file of the manager and its removal
    one._saved = None
    one.save()
    is_deeply_ok(values(metrics_of(two)['hits'])[0], ((('code', 200),), 17), 'not counted twice')
    manager.remove()
    is_deeply_ok(values(metrics_of(two)['hits'])[0], ((('code', 200),), 4), 'without the directory, the process alone')

with subtest('Histograms'):
    manager, _, _ = process()
    one, meter1, _ = process(manager, 1, '0')
    two, meter2, messages = process(manager, 2, '1')
    for meter, amounts in ((meter1, (0.5, 5)), (meter2, (1.5, 7, 9))):
        histogram = meter.create_histogram('duration', explicit_bucket_boundaries_advisory=[1, 6])
        for amount in amounts:
            histogram.record(amount)
    one.save()
    point = metrics_of(two)['duration'].data_points[0]
    is_deeply_ok(tuple(point.bucket_counts), (1, 2, 2), 'sum of the buckets')
    is_deeply_ok((point.count, point.sum, point.min, point.max), (5, 23, 0.5, 9), 'right count, sum and bounds')
    is_deeply_ok(tuple(point.explicit_bounds), (1, 6), 'right boundaries')
    manager.stopped(1)
    is_ok(metrics_of(two)['duration'].data_points[0].count, 5, 'the worker that has stopped')

    # Another instrument with the same name
    three, meter3, _ = process(manager, 3, '0')
    meter3.create_histogram('duration', explicit_bucket_boundaries_advisory=[2]).record(1)
    three.save()
    is_ok(metrics_of(two)['duration'].data_points[0].count, 5, 'other boundaries are left out')
    metrics_of(two)
    is_deeply_ok(messages, ['Instrument "duration" differs between the workers'], 'one warning')
    manager.remove()

with subtest('Gauges'):
    manager, meter, _ = process()
    meter.create_gauge('info').set(9)
    manager.save()
    one, meter1, _ = process(manager, 1, '0')
    two, meter2, _ = process(manager, 2, 'management')
    meter1.create_gauge('info').set(1, {'version': '1'})
    meter2.create_gauge('info').set(1, {'version': '1'})
    one.save()
    expected = [
        ((('pyjo.server.worker', '0'), ('version', '1')), 1),
        ((('pyjo.server.worker', 'management'), ('version', '1')), 1),
    ]
    is_deeply_ok(values(metrics_of(two)['info']), expected, 'one for each worker')
    manager.stopped(1)
    is_deeply_ok(values(metrics_of(two)['info']), expected[1:], 'until the worker stops')
    three, meter3, _ = process(manager, 3, '0')
    meter3.create_gauge('info').set(5, {'version': '1'})
    three.save()
    is_deeply_ok(values(metrics_of(two)['info'])[0], (expected[0][0], 5), 'the worker in its place')
    manager.remove()

with subtest('Observable instruments'):
    manager, _, _ = process()
    one, meter, _ = process(manager, 1, '0')
    calls = []

    def callback(options):
        calls.append(1)
        return [Observation(len(calls))]

    meter.create_observable_counter('observed', callbacks=[callback])
    one.save()
    one.save(observe=False)
    is_ok(len(calls), 1, 'the last values without the callbacks')
    is_deeply_ok(values(metrics_of(manager)['observed']), [((), 1)], 'saved')
    manager.stopped(1)
    is_deeply_ok(values(metrics_of(manager)['observed']), [((), 1)], 'the worker that has stopped')
    manager.remove()

with subtest('Values that JSON does not have'):
    manager, _, _ = process()
    one, meter, _ = process(manager, 1, '0')
    meter.create_gauge('infinite').set(math.inf)
    meter.create_gauge('object').set(1, {'path': path('a')})
    one.save()
    data = metrics_of(manager)
    is_ok(data['infinite'].data_points[0].value, math.inf, 'infinity')
    is_ok(data['object'].data_points[0].attributes['path'], 'a', 'as a string')
    manager.remove()

with subtest('Files that fail'):
    manager, _, _ = process()
    one, meter, messages = process(manager, 1, '0')
    hits = meter.create_counter('hits')
    hits.add(1)
    path(manager.dir).child('2.json').spurt('{')
    is_deeply_ok(values(metrics_of(one)['hits']), [((), 1)], 'without the file that is broken')
    like_ok(messages[0], r'^Can\'t read the metrics of a worker from "2\.json"', 'logged')
    messages.clear()
    manager.remove()
    for _ in range(2):
        hits.add(1)
        is_deeply_ok(values(metrics_of(one)['hits'])[0][0], (), 'the metrics of the process')
    is_ok(len(messages), 1, 'logged once')
    like_ok(messages[0], r"^Can't save the metrics of the process", 'right message')

with subtest('Directory'):
    manager, _, _ = process()
    if sys.platform == 'win32':
        skip('no mode of a directory on Windows', 1)
    else:
        is_ok(os.stat(manager.dir).st_mode & 0o777, 0o700, 'for its user only')
    manager.remove()
    manager.remove()
    pass_ok('removed twice')

with subtest('Fork'):
    metrics = Pyjo.Metrics.new().add_reader(Pyjo.Metrics.Export.MetricReader.new())
    meter = metrics.meter('test')
    hits, info = meter.create_counter('hits'), meter.create_gauge('info')
    hits.add(5)
    info.set(1)
    metrics._forked()
    hits.add(1)
    data = {m.name: m.data for m in metrics.collect().resource_metrics[0].scope_metrics[0].metrics}
    is_deeply_ok(values(data['hits']), [((), 1)], 'a counter starts from zero')
    is_deeply_ok(values(data['info']), [((), 1)], 'a gauge keeps its value')

with subtest('Reader of the workers'):
    manager, _, _ = process()
    one, meter, _ = process(manager, 1, '0')
    meter.create_counter('hits').add(1)
    one.save()
    metrics, reader = manager.metrics, Pyjo.Metrics.Export.MetricReader.new(workers=True)
    metrics.add_reader(reader)

    def count(data):
        return len(data.resource_metrics[0].scope_metrics)

    is_ok(count(reader.collect()), 0, 'the process alone, as nothing is shared')
    metrics._workers = manager
    is_ok(count(reader.collect()), 1, 'all the workers')
    is_ok(count(metrics.collect(workers=True)), 1, 'without the reader')
    is_ok(count(metrics.collect()), 0, 'the process alone by default')
    manager.remove()

done_testing()
