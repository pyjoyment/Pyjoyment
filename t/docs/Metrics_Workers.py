from Pyjo.Test import *

import os


with subtest('Synopsis'):
    import Pyjo.Metrics
    import Pyjo.Metrics.Export

    from Pyjo.Metrics.Workers import Workers

    metrics = Pyjo.Metrics.new().add_reader(Pyjo.Metrics.Export.MetricReader.new())
    metrics.meter('shop').create_counter('shop.orders').add(1)

    # The manager, before it starts its workers
    manager = Workers(metrics)
    manager.remove()

    # Or import the module, as in Google Python Style Guide

    import Pyjo.Metrics.Workers

    # The manager, before it starts its workers
    manager = Pyjo.Metrics.Workers.new(metrics)
    ok(os.path.isdir(manager.dir), 'a directory')

    # A worker, a process of its own
    worker = Pyjo.Metrics.Workers.new(metrics, dir=manager.dir, id=1, name='0')
    worker.save()
    is_deeply_ok(os.listdir(manager.dir), ['1.json'], 'a file of the worker')

    # The metrics of the manager and of all the workers
    data = worker.collect()
    is_ok(data.resource_metrics[0].scope_metrics[0].metrics[0].data.data_points[0].value, 1, 'right value')

    # The manager, once the worker has stopped, and at its end
    manager.stopped(1)
    is_deeply_ok(os.listdir(manager.dir), ['manager.json'], 'the file of the manager only')
    manager.remove()
    ok(not os.path.exists(manager.dir), 'removed')

with subtest('Attributes'):
    manager = Pyjo.Metrics.Workers.new(metrics)
    worker = Pyjo.Metrics.Workers.new(metrics, dir=manager.dir, id=1, name='0')
    is_ok(worker.metrics, metrics, 'right metrics')
    is_deeply_ok([manager.id, worker.id], [None, 1], 'right IDs')
    is_deeply_ok([manager.name, worker.name], ['', '0'], 'right names')
    is_ok(worker.dir, manager.dir, 'right directory')

with subtest('save'):
    worker.save()
    worker.save(observe=False)
    ok(os.path.exists(os.path.join(manager.dir, '1.json')), 'saved')
    manager.remove()

done_testing()
