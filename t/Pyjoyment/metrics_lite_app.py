import os


os.environ['PYJO_MODE'] = 'development'

import Pyjo.IOLoop
import Pyjo.Metrics
import Pyjo.Metrics.Export
import Pyjo.Server.Daemon
import Pyjo.Test.Pyjo
import Pyjo.UserAgent

from Pyjo.Test import *
from Pyjoyment.Lite import app, get, under

import time


# Not in Mojolicious: the instrumentation of the servers, of the user agent and of the event loop with Pyjo.Metrics

app.log.level = 'fatal'

get('/users/:id', lambda c: c.render(text=f'User {c.param("id")}'))
get('/fail', lambda c: c.render(text='Oops', status=500))


# The requests in progress, while the request is in progress
@get('/active')
def active(c):
    point = by(collect(reader)['http.server.active_requests'], 'http.request.method')['GET',]
    c.render(text=str(point.value))


admin = under('/admin', lambda c: True)
admin.get('/:page', lambda c: c.render(text='Admin'))


def collect(reader):
    # The data points of the metrics by name
    return {
        metric.name: list(metric.data.data_points)
        for resource_metrics in reader.collect().resource_metrics
        for scope_metrics in resource_metrics.scope_metrics
        for metric in scope_metrics.metrics
    }


def by(points, *names):
    # The data points by some of their attributes
    return {tuple(p.attributes.get(name) for name in names): p for p in points}


app.metrics = Pyjo.Metrics.new()
t = Pyjo.Test.Pyjo.new()
t.ua.metrics = app.metrics

with subtest('Nothing is recorded without a reader'):
    t.get_ok('/users/1').status_is(200)
    reader = Pyjo.Metrics.Export.MetricReader.new()
    app.metrics.add_reader(reader)
    is_deeply_ok(collect(reader), {}, 'nothing recorded')

with subtest('Requests of the server'):
    t.get_ok('/users/1').status_is(200).content_is('User 1')
    t.get_ok('/users/2').status_is(200)
    t.post_ok('/users/3').status_is(404)
    t.get_ok('/fail').status_is(500)
    t.get_ok('/admin/settings').status_is(200)
    t.request_ok(t.ua.build_tx('BREW', '/users/4')).status_is(404)
    points = collect(reader)
    duration = by(
        points['http.server.request.duration'], 'http.request.method', 'http.route', 'http.response.status_code'
    )
    is_deeply_ok(
        sorted(duration, key=str),
        sorted(
            [
                ('GET', '/users/:id', 200),
                ('POST', None, 404),
                ('GET', '/fail', 500),
                ('GET', '/admin/:page', 200),
                ('_OTHER', None, 404),
            ],
            key=str,
        ),
        'series of the method, the pattern of the route and the status',
    )
    point = duration['GET', '/users/:id', 200]
    is_ok(point.count, 2, 'two requests, one series')
    ok(0 < point.sum < 5, 'right duration')
    is_deeply_ok(point.explicit_bounds, Pyjo.Metrics.HTTP_DURATION_BOUNDARIES, 'buckets of the semantic conventions')
    is_deeply_ok(
        point.attributes,
        {
            'http.request.method': 'GET',
            'http.response.status_code': 200,
            'http.route': '/users/:id',
            'network.protocol.version': '1.1',
            'url.scheme': 'http',
        },
        'attributes of the semantic conventions',
    )
    is_ok(duration['GET', '/fail', 500].attributes['error.type'], '500', 'error of the server')
    ok('error.type' not in duration['POST', None, 404].attributes, 'not an error of the server')
    active = by(points['http.server.active_requests'], 'http.request.method')
    is_ok(active['GET',].value, 0, 'no request in progress')

with subtest('Requests in progress'):
    t.get_ok('/active').status_is(200).content_is('1')
    is_ok(by(collect(reader)['http.server.active_requests'], 'http.request.method')['GET',].value, 0, 'finished')

with subtest('Requests of the user agent'):
    port = t.ua.server.url().port
    points = collect(reader)
    duration = by(points['http.client.request.duration'], 'http.request.method', 'http.response.status_code')
    point = duration['GET', 200]
    ok(point.count >= 3, 'requests')
    is_deeply_ok(
        point.attributes,
        {
            'http.request.method': 'GET',
            'http.response.status_code': 200,
            'network.protocol.version': '1.1',
            'server.address': '127.0.0.1',
            'server.port': port,
            'url.scheme': 'http',
        },
        'attributes of the semantic conventions',
    )
    is_ok(duration['GET', 500].attributes['error.type'], '500', 'error of the server')
    is_ok(duration['POST', 404].attributes['error.type'], '404', 'error of the client')

    # A connection that is refused
    with Pyjo.Server.Daemon.new(listen=['http://127.0.0.1'], silent=True) as daemon:
        closed = daemon.start().ports()[0]
    ua = Pyjo.UserAgent.new(metrics=app.metrics)
    tx = ua.get(f'http://127.0.0.1:{closed}/')
    ok(tx.error, 'connection refused')
    ua.close()
    point = by(collect(reader)['http.client.request.duration'], 'server.port')[closed,]
    is_ok(point.attributes['error.type'], '_OTHER', 'error without a response')
    ok('http.response.status_code' not in point.attributes, 'no status')

with subtest('Other metrics of the same server and user agent'):

    class Metrics(Pyjo.Metrics.object):
        # The metrics that count the lookups of a meter
        lookups = 0

        def meter(self, *args, **kwargs):
            self.lookups += 1
            return super().meter(*args, **kwargs)

    def count(reader, name):
        return sum(point.count for point in collect(reader).get(name, []))

    names = 'http.server.request.duration', 'http.client.request.duration'
    before = [count(reader, name) for name in names]
    other = Metrics.new()
    other.add_reader(other_reader := Pyjo.Metrics.Export.MetricReader.new())
    app.metrics, t.ua.metrics, metrics = other, other, app.metrics
    try:
        for _ in range(3):
            t.get_ok('/users/1').status_is(200)
    finally:
        app.metrics = t.ua.metrics = metrics
    is_deeply_ok([count(other_reader, name) for name in names], [3, 3], 'recorded to the other metrics')
    is_deeply_ok([count(reader, name) for name in names], before, 'not to the ones before')
    is_ok(other.lookups, 2, 'instruments of the server and of the user agent looked up once')
    t.get_ok('/users/1').status_is(200)
    is_deeply_ok([count(reader, name) for name in names], [n + 1 for n in before], 'recorded to the first ones again')
    is_deeply_ok([count(other_reader, name) for name in names], [3, 3], 'not to the other ones')

with subtest('Delay of the event loop'):
    other = Pyjo.Metrics.new()
    other.add_reader(other_reader := Pyjo.Metrics.Export.MetricReader.new())
    app.metrics, metrics = other, app.metrics
    try:
        with Pyjo.Server.Daemon.new(app=app, listen=['http://127.0.0.1'], silent=True) as daemon:
            # A callback that blocks the event loop when the timer of a second is due
            Pyjo.IOLoop.timer(0.9, lambda loop: time.sleep(0.4))
            Pyjo.IOLoop.timer(2.5, lambda loop: loop.stop())
            daemon.run()
    finally:
        app.metrics = metrics
    point = collect(other_reader)['pyjo.eventloop.delay'][0]
    is_ok(point.count, 2, 'each second')
    ok(point.max >= 0.2, 'delayed by the callback that blocks')
    ok(point.min < 0.1, 'not delayed otherwise')

app.metrics.remove_reader(reader)

done_testing()
