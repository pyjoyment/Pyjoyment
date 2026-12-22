from Pyjo.Test import *

import contextlib
import io


with subtest('Synopsis'):
    from Pyjo.Metrics.Export import MetricReader

    reader = MetricReader()
    is_ok(reader.metrics, None, 'not added')

    # Or import the module, as in Google Python Style Guide

    import Pyjo.Metrics
    import Pyjo.Metrics.Export

    metrics = Pyjo.Metrics.new()
    reader = Pyjo.Metrics.Export.MetricReader.new()
    metrics.add_reader(reader)

    metrics.meter('shop').create_counter('shop.orders', unit='{order}').add(1, {'status': 'paid'})

    with contextlib.redirect_stdout(io.StringIO()) as stdout:
        for resource_metrics in reader.collect().resource_metrics:
            for scope_metrics in resource_metrics.scope_metrics:
                for metric in scope_metrics.metrics:
                    for point in metric.data.data_points:
                        print(metric.name, point.attributes, point.value)
    is_ok(stdout.getvalue(), "shop.orders {'status': 'paid'} 1\n", 'printed')

with subtest('AggregationTemporality'):
    is_ok(int(Pyjo.Metrics.Export.AggregationTemporality.CUMULATIVE), 2, 'value of OTLP')
    is_ok(int(Pyjo.Metrics.Export.AggregationTemporality.DELTA), 1, 'value of OTLP')

with subtest('HistogramDataPoint'):
    metrics = Pyjo.Metrics.new().add_reader(Pyjo.Metrics.Export.MetricReader.new())
    histogram = metrics.meter('shop').create_histogram('shop.duration', explicit_bucket_boundaries_advisory=[1, 2])
    for value in (1, 1.5, 3):
        histogram.record(value)
    point = metrics.collect().resource_metrics[0].scope_metrics[0].metrics[0].data.data_points[0]
    isa_ok(point, Pyjo.Metrics.Export.HistogramDataPoint)
    is_deeply_ok(point.bucket_counts, (1, 1, 1), 'one count more than the bounds')

with subtest('MetricReader'):
    reader = Pyjo.Metrics.Export.MetricReader.new()
    metrics = reader.metrics
    is_ok(metrics, None, 'not added')
    metrics = Pyjo.Metrics.new().add_reader(reader)
    is_ok(reader.metrics, metrics, 'added')
    data = reader.collect()
    isa_ok(data, Pyjo.Metrics.Export.MetricsData)
    is_ok(reader.shutdown(), reader, 'returns the reader')
    is_ok(reader.metrics, None, 'removed')
    is_ok(reader.workers, False, 'the metrics of the process')
    reader.workers = True
    is_ok(Pyjo.Metrics.Export.MetricReader.new(workers=True).workers, True, 'the metrics of all the workers')

done_testing()
