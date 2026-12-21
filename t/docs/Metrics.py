from Pyjo.Test import *

import asyncio
import time


def collected(metrics):
    # The data points of the metrics by name, with their attributes and their values
    return {
        metric.name: [(p.attributes, p.value if hasattr(p, 'value') else p.count) for p in metric.data.data_points]
        for resource_metrics in metrics.collect().resource_metrics
        for scope_metrics in resource_metrics.scope_metrics
        for metric in scope_metrics.metrics
    }


def pay():
    return 'paid'


with subtest('Synopsis'):
    from Pyjo.Metrics import Metrics, Observation

    metrics = Metrics()
    isa_ok(metrics, Metrics)
    is_ok(Observation(1).value, 1, 'observation')

    # Or import the module, as in Google Python Style Guide

    import Pyjo.Metrics
    import Pyjo.Metrics.Export

    metrics = Pyjo.Metrics.new()
    metrics.add_reader(Pyjo.Metrics.Export.MetricReader.new())
    meter = metrics.meter('shop')

    # Count
    orders = meter.create_counter('shop.orders', unit='{order}', description='Orders.')
    orders.add(1, {'status': 'paid'})

    # Measure
    duration = meter.create_histogram('shop.payment.duration', unit='s')
    with duration.time({'step': 'pay'}):
        pay()

    # Observe
    queue = []
    meter.create_observable_gauge('shop.queue.size', callbacks=[lambda options: [Pyjo.Metrics.Observation(len(queue))]])

    is_deeply_ok(
        collected(metrics),
        {
            'shop.orders': [({'status': 'paid'}, 1)],
            'shop.payment.duration': [({'step': 'pay'}, 1)],
            'shop.queue.size': [({}, 0)],
        },
        'right metrics',
    )

with subtest('Observation'):
    observation = Pyjo.Metrics.Observation(42, {'queue': 'mail'})
    is_ok(observation.value, 42, 'right value')
    is_deeply_ok(observation.attributes, {'queue': 'mail'}, 'right attributes')

with subtest('log'):
    import Pyjo.Log

    metrics = Pyjo.Metrics.new()
    log = metrics.log
    isa_ok(log, Pyjo.Log.object)
    metrics.log = Pyjo.Log.new()
    isnt_ok(metrics.log, log, 'set')

with subtest('resource'):
    metrics = Pyjo.Metrics.new()
    attributes = metrics.resource
    ok('service.name' in attributes, 'service')
    metrics.resource['service.version'] = '1.0.0'
    is_ok(metrics.resource['service.version'], '1.0.0', 'set')

with subtest('new'):
    metrics = Pyjo.Metrics.new()
    isa_ok(metrics, Pyjo.Metrics.object)
    metrics = Pyjo.Metrics.new(resource={'service.name': 'shop'})
    is_ok(metrics.resource['service.name'], 'shop', 'right service')

with subtest('add_reader'):
    metrics = Pyjo.Metrics.new()
    is_ok(metrics.add_reader(Pyjo.Metrics.Export.MetricReader.new()), metrics, 'returns the metrics')
    ok(metrics.recording, 'recording')

with subtest('collect'):
    metrics = Pyjo.Metrics.new().add_reader(Pyjo.Metrics.Export.MetricReader.new())
    metrics.meter('shop').create_counter('shop.orders').add(1)
    data = metrics.collect()
    isa_ok(data, Pyjo.Metrics.Export.MetricsData)
    is_deeply_ok(collected(metrics), {'shop.orders': [({}, 1)]}, 'right metrics')

with subtest('get_meter'):
    metrics = Pyjo.Metrics.new()
    meter = metrics.get_meter('shop')
    is_ok(meter, metrics.meter('shop'), 'same meter')

with subtest('meter'):
    metrics = Pyjo.Metrics.new()
    meter = metrics.meter('shop')
    is_ok(meter.name, 'shop', 'right name')
    meter = metrics.meter('Pyjo.UserAgent', version='0.7.0')
    is_ok(meter.version, '0.7.0', 'right version')

with subtest('recording'):
    metrics = Pyjo.Metrics.new()
    recording = metrics.recording
    is_ok(recording, False, 'not recording')

with subtest('remove_reader'):
    reader = Pyjo.Metrics.Export.MetricReader.new()
    metrics = Pyjo.Metrics.new().add_reader(reader)
    is_ok(metrics.remove_reader(reader), metrics, 'returns the metrics')
    ok(not metrics.recording, 'not recording')

with subtest('Meter'):
    metrics = Pyjo.Metrics.new().add_reader(Pyjo.Metrics.Export.MetricReader.new())
    meter = metrics.meter('shop')

    counter = meter.create_counter('shop.orders', unit='{order}', description='Orders.')
    isa_ok(counter, Pyjo.Metrics.Counter)

    gauge = meter.create_gauge('shop.temperature', unit='Cel')
    isa_ok(gauge, Pyjo.Metrics.Gauge)

    histogram = meter.create_histogram('shop.payment.duration', unit='s')
    is_deeply_ok(histogram.boundaries, Pyjo.Metrics.DEFAULT_BOUNDARIES, 'default buckets')
    histogram = meter.create_histogram(
        'shop.payment.duration', unit='s', explicit_bucket_boundaries_advisory=[0.1, 0.5, 1, 5]
    )
    is_deeply_ok(histogram.boundaries, (0.1, 0.5, 1.0, 5.0), 'buckets of the advice')

    meter.create_observable_counter(
        'process.cpu.time', callbacks=[lambda options: [Pyjo.Metrics.Observation(time.process_time())]], unit='s'
    )

    meter.create_observable_gauge('shop.queue.size', callbacks=[lambda options: [Pyjo.Metrics.Observation(0)]])

    meter.create_observable_up_down_counter(
        'shop.connections', callbacks=[lambda options: [Pyjo.Metrics.Observation(3)]]
    )

    active = meter.create_up_down_counter('shop.active_requests', unit='{request}')
    isa_ok(active, Pyjo.Metrics.UpDownCounter)

    data = collected(metrics)
    ok(data['process.cpu.time'][0][1] > 0, 'observed counter')
    is_deeply_ok(data['shop.queue.size'], [({}, 0)], 'observed gauge')
    is_deeply_ok(data['shop.connections'], [({}, 3)], 'observed up-down counter')

with subtest('Counter'):
    metrics = Pyjo.Metrics.new().add_reader(Pyjo.Metrics.Export.MetricReader.new())
    counter = metrics.meter('shop').create_counter('shop.orders')
    counter.add(1)
    counter.add(1, {'status': 'paid'})
    is_deeply_ok(collected(metrics), {'shop.orders': [({}, 1), ({'status': 'paid'}, 1)]}, 'added')

with subtest('UpDownCounter'):
    metrics = Pyjo.Metrics.new().add_reader(Pyjo.Metrics.Export.MetricReader.new())
    active = metrics.meter('shop').create_up_down_counter('shop.active_requests')
    active.add(1)
    active.add(-1)
    is_deeply_ok(collected(metrics), {'shop.active_requests': [({}, 0)]}, 'added')

with subtest('Gauge'):
    metrics = Pyjo.Metrics.new().add_reader(Pyjo.Metrics.Export.MetricReader.new())
    gauge = metrics.meter('shop').create_gauge('shop.temperature')
    gauge.set(21.5)
    is_deeply_ok(collected(metrics), {'shop.temperature': [({}, 21.5)]}, 'set')

with subtest('Histogram'):
    metrics = Pyjo.Metrics.new().add_reader(Pyjo.Metrics.Export.MetricReader.new())
    histogram = metrics.meter('shop').create_histogram('shop.payment.duration', unit='s')
    histogram.record(0.25)
    histogram.record(0.25, {'step': 'pay'})
    is_deeply_ok(collected(metrics), {'shop.payment.duration': [({}, 1), ({'step': 'pay'}, 1)]}, 'recorded')

with subtest('time'):
    metrics = Pyjo.Metrics.new().add_reader(Pyjo.Metrics.Export.MetricReader.new())
    histogram = metrics.meter('shop').create_histogram('shop.payment.duration', unit='s')

    with histogram.time({'step': 'pay'}):
        pay()

    @histogram.time({'step': 'pay'})
    def pay_now():
        return 'paid'

    @histogram.time({'step': 'pay'})
    async def pay_later():
        return 'paid'

    is_ok(pay_now(), 'paid', 'called')
    is_ok(asyncio.run(pay_later()), 'paid', 'awaited')
    is_deeply_ok(collected(metrics), {'shop.payment.duration': [({'step': 'pay'}, 3)]}, 'timed')

with subtest('HTTP_DURATION_BOUNDARIES'):
    meter = Pyjo.Metrics.new().meter('shop')
    histogram = meter.create_histogram(
        'shop.request.duration', unit='s', explicit_bucket_boundaries_advisory=Pyjo.Metrics.HTTP_DURATION_BOUNDARIES
    )
    is_ok(histogram.boundaries[0], 0.005, 'from 5 milliseconds')
    is_ok(histogram.boundaries[-1], 10, 'to 10 seconds')

with subtest('http_method'):
    method = Pyjo.Metrics.http_method('GET')
    is_ok(method, 'GET', 'known')
    is_ok(Pyjo.Metrics.http_method('post'), 'POST', 'upper case')
    is_ok(Pyjo.Metrics.http_method('BREW'), '_OTHER', 'other')

with subtest('singleton'):
    meter = Pyjo.Metrics.singleton.meter('shop')
    is_ok(meter, Pyjo.Metrics.singleton.meter('shop'), 'same meter')

done_testing()
