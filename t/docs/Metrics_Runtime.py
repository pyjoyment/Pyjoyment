from Pyjo.Test import *


with subtest('Synopsis'):
    import Pyjo.Metrics
    import Pyjo.Metrics.Export
    import Pyjoyment

    from Pyjo.Metrics.Runtime import Runtime

    app = Pyjoyment.new()
    app.metrics = Pyjo.Metrics.new().add_reader(Pyjo.Metrics.Export.MetricReader.new())

    Runtime(app.metrics)

    # Or import the module, as in Google Python Style Guide

    import Pyjo.Metrics.Runtime

    Pyjo.Metrics.Runtime.new(app.metrics)

    # The metrics that the module lists are those that it adds
    meter = app.metrics.meter('Pyjo.Metrics.Runtime')
    for name in meter._instruments:
        like_ok(Pyjo.Metrics.Runtime.__doc__, rf'(?m)^``.*{name}``', f'metric {name}')
    names = {m.name for m in app.metrics.collect().resource_metrics[0].scope_metrics[0].metrics}
    ok({'process.cpu.time', 'process.uptime', 'python.info'} <= names, 'collected')

with subtest('new'):
    runtime = Pyjo.Metrics.Runtime.new()
    is_ok(runtime.metrics, Pyjo.Metrics.singleton, 'the global metrics')
    runtime = Pyjo.Metrics.Runtime.new(app.metrics)
    ok(runtime, 'new')

with subtest('metrics'):
    metrics = runtime.metrics
    is_ok(metrics, app.metrics, 'right metrics')

done_testing()
