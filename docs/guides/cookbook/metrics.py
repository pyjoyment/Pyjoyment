import Pyjo.Metrics
import Pyjo.Metrics.Export
import Pyjo.Metrics.Runtime

from Pyjoyment.Lite import *


# The instruments of the application, created once
meter = app.metrics.meter('shop')
orders = meter.create_counter('shop.orders', unit='{order}', description='Orders.')
payment = meter.create_histogram(
    'shop.payment.duration', unit='s', explicit_bucket_boundaries_advisory=[0.1, 0.5, 1, 5]
)
queue = []
meter.create_observable_gauge(
    'shop.queue.size', callbacks=[lambda options: [Pyjo.Metrics.Observation(len(queue))]], unit='{order}'
)

# The metrics of the process and of Python
Pyjo.Metrics.Runtime.new(app.metrics)


def pay(order):
    # The payment of an order, as a request to a payment gateway
    return order.get('amount', 0) > 0


@post('/orders')
def order(c):
    with payment.time({'step': 'pay'}):
        paid = pay(c.req.json() or {})
    orders.add(1, {'status': 'paid' if paid else 'declined'})
    queue.append(c.req.json())
    c.render(json={'paid': paid}, status=201)


# A reader, as an exporter adds one, and the metrics of all the workers that it collects as JSON, on the port of
# management
reader = Pyjo.Metrics.Export.MetricReader.new(workers=True)
app.metrics.add_reader(reader)


def point(p):
    if isinstance(p, Pyjo.Metrics.Export.HistogramDataPoint):
        return {'attributes': p.attributes, 'count': p.count, 'sum': p.sum}
    return {'attributes': p.attributes, 'value': p.value}


def metrics(c):
    collected = reader.collect()
    c.render(
        json={
            metric.name: [point(p) for p in metric.data.data_points]
            for resource_metrics in collected.resource_metrics
            for scope_metrics in resource_metrics.scope_metrics
            for metric in scope_metrics.metrics
        }
    )


get('/metrics', metrics).requires(management=True)

app.start()
