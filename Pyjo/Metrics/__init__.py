"""
Pyjo.Metrics - Metrics with the API of OpenTelemetry
====================================================
::

    from Pyjo.Metrics import Metrics, Observation

    metrics = Metrics()

    # Or import the module, as in Google Python Style Guide

    import Pyjo.Metrics

    metrics = Pyjo.Metrics.new()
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
    meter.create_observable_gauge(
        'shop.queue.size', callbacks=[lambda options: [Pyjo.Metrics.Observation(len(queue))]]
    )

:mod:`Pyjo.Metrics` keeps the metrics of the toolkit and of an application,
with the API of OpenTelemetry for Python, ``opentelemetry-api``, so that code
written for it, or for the API of OpenTelemetry of JavaScript or of Perl,
ports with few changes. It has no backend: an exporter of a distribution of
its own reads the metrics with a :class:`~Pyjo.Metrics.Export.MetricReader`
of :mod:`Pyjo.Metrics.Export`, in the data model of OpenTelemetry, as the
text format of Prometheus, which a scrape reads, or OTLP, which it pushes.

The instruments record only while a reader is added, so that an
instrumentation costs nothing in an application without an exporter. Their
state is cumulative and safe for threads, as the threads of
:mod:`Pyjo.Server.Prethread` and the free-threaded build of Python share it.
Each process has its own state, as the section Workers has it.

A value of an attribute is a string, a boolean, an integer, a float or a
sequence of one of them, as OpenTelemetry has them. Each combination of the
attributes of an instrument is a series of its own, so an attribute does not
take a value that has no bound, as the ID of a user or the path of a request
with its placeholders.

Instrumentation
---------------

The toolkit records its own metrics, with the semantic conventions of
OpenTelemetry where they have them, so that their dashboards work, and an
exporter of Prometheus names them as the compatibility of OpenTelemetry and
Prometheus has it, as ``http_server_request_duration_seconds``.

``http.server.request.duration``
    A histogram of the durations of the requests of every server, in seconds,
    from the start of a transaction to its finish, of
    :attr:`Pyjo.Transaction.Pyjo_Transaction.times`, with
    ``http.request.method``, ``url.scheme``,
    ``http.response.status_code``, ``network.protocol.version``,
    ``http.route``, the pattern of the route of
    :attr:`Pyjo.Transaction.Pyjo_Transaction.route` rather than the path,
    and ``error.type`` for a status of ``500`` and more, recorded to the
    ``metrics`` of the application.

``http.server.active_requests``
    An up-down counter of the requests in progress of every server, with
    ``http.request.method`` and ``url.scheme``. A WebSocket counts until the
    end of its handshake.

``http.client.request.duration``
    A histogram of the durations of the requests of :mod:`Pyjo.UserAgent`,
    with ``http.request.method``, ``url.scheme``, ``server.address``,
    ``server.port``, which a UNIX domain socket, whose path is the address,
    does not have, ``http.response.status_code``,
    ``network.protocol.version``, and ``error.type`` for a status of ``400``
    and more, or ``_OTHER`` for a request without a response, recorded to
    :attr:`Pyjo.UserAgent.Pyjo_UserAgent.metrics`.

``pyjo.eventloop.delay``
    A histogram of how late a timer of a second comes in the event loop of a
    server and of each of its workers, in seconds, as a callback that blocks
    the event loop delays every other one.

``pyjo.server.connection.count`` and ``pyjo.server.connection.max``
    Observable up-down counters of the connections that a server has accepted
    and that are open, also those that are kept alive between two requests
    and the WebSockets, which ``http.server.active_requests`` does not count,
    and of how many it can have, ``max_clients`` of
    :attr:`Pyjo.Server.Daemon.Pyjo_Server_Daemon.max_clients`, after which it
    stops accepting new ones, which wait. They are those of all the event
    loops of the server, the workers of the application of
    :mod:`Pyjo.Server.Prethread`, without the one of management, and those of
    :mod:`Pyjo.Server.Prefork` once they are summed, so that the ratio of the
    two tells how close the server is to its limit. A server of one process
    counts the connections of its listen locations of management too, which take
    a place of the limit.

``pyjo.server.workers.ready``
    An observable gauge of the workers of the application of
    :mod:`Pyjo.Server.Prefork` and :mod:`Pyjo.Server.Prethread` that are
    ready, in the metrics of the worker of management, as
    :attr:`~Pyjo.Server.Prefork.Pyjo_Server_Prefork.ready` has them.

``pyjo.prove``
    The results of the test scripts that an application runs, as a check of a
    live service, which :mod:`Pyjo.Prove` lists.

The metrics of the process and of its Python, as the CPU time, the memory and
the garbage collector, are those of :mod:`Pyjo.Metrics.Runtime`, which an
application adds with ``Pyjo.Metrics.Runtime.new(app.metrics)``.

The method of a request is one that the semantic conventions name, or
``_OTHER``, as :func:`http_method` gives it, and the durations of HTTP have
the buckets of :data:`HTTP_DURATION_BOUNDARIES`.

Workers
-------

The workers of :mod:`Pyjo.Server.Prefork`, and of :mod:`Pyjo.Server.Hot`, are
processes, whose counters start from zero, and an exporter reads them in one
of two ways.

An exporter that a scrape reads, as the one of Prometheus, gets one of the
processes, so its reader has
:attr:`~Pyjo.Metrics.Export.MetricReader.workers`, and collects the metrics of
all of them, whichever one answers: the counters, the up-down counters and the
histograms are summed, and a gauge has a series for each worker, with the
attribute ``pyjo.server.worker``, the number of its place, which the worker
that starts after it takes, or ``management``. A worker saves its metrics
every
:attr:`~Pyjo.Server.Prefork.Pyjo_Server_Prefork.heartbeat_interval` and when it
stops, so the ones of the other workers are up to that old, and what a worker
that is killed has recorded since is lost. The reader is added before the
server starts its workers, to the ``metrics`` of its application, the metrics
that are shared, which are :data:`singleton` by default, as those of
:attr:`Pyjo.UserAgent.Pyjo_UserAgent.metrics`. The counters start again with
the manager, also in a hot deployment, which Prometheus takes as a reset.

An exporter that pushes, as the one of OTLP, runs in each of the workers, and
its reader collects the metrics of its own process only, which it gives with
an instance of the service of its own, ``service.instance.id``, as a backend
would sum the metrics of all of them again.

The threads of :mod:`Pyjo.Server.Prethread` and a server of one process, as
:mod:`Pyjo.Server.Daemon` in each container of a cluster that scales the
containers, have one state, which both readers collect.

See also
--------

:mod:`Pyjo.Metrics.Export`, :mod:`Pyjo.Metrics.Runtime`,
:mod:`Pyjo.Metrics.Workers`,
https://opentelemetry.io/docs/specs/otel/metrics/api/.

It has no counterpart in Mojolicious.

Classes
-------
"""

import Pyjo.Base
import Pyjo.Collection
import Pyjo.Log

from Pyjo.Metrics import Export

import bisect
import functools
import importlib.metadata
import inspect
import os
import re
import threading
import time
import urllib.parse

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from types import TracebackType
from typing import TYPE_CHECKING, Any, Self


if TYPE_CHECKING:
    import Pyjo.Metrics.Workers


type AttributeValue = str | bool | int | float | Sequence[str] | Sequence[bool] | Sequence[int] | Sequence[float]
type Attributes = Mapping[str, AttributeValue] | None
type _Key = tuple[tuple[str, Any], ...]

# The default buckets of a histogram of OpenTelemetry
DEFAULT_BOUNDARIES: tuple[float, ...] = (0, 5, 10, 25, 50, 75, 100, 250, 500, 750, 1000, 2500, 5000, 7500, 10000)

HTTP_DURATION_BOUNDARIES: tuple[float, ...] = (
    0.005,
    0.01,
    0.025,
    0.05,
    0.075,
    0.1,
    0.25,
    0.5,
    0.75,
    1,
    2.5,
    5,
    7.5,
    10,
)
"""
The buckets of the durations of HTTP of the semantic conventions of
OpenTelemetry, in seconds. ::

    histogram = meter.create_histogram(
        'shop.request.duration', unit='s', explicit_bucket_boundaries_advisory=Pyjo.Metrics.HTTP_DURATION_BOUNDARIES
    )
"""

# The methods of HTTP that the semantic conventions name, the others are _OTHER
_HTTP_METHODS = frozenset(('CONNECT', 'DELETE', 'GET', 'HEAD', 'OPTIONS', 'PATCH', 'POST', 'PUT', 'QUERY', 'TRACE'))

# The name of an instrument, as the API of OpenTelemetry has it
_NAME = re.compile(r'[A-Za-z][A-Za-z0-9_./-]{0,254}')

# The types of the values of the attributes that a key of a series has as they are
_PLAIN = frozenset((bool, float, int, str))


@dataclass(frozen=True)
class Observation:
    """
    A value of an observable instrument with its attributes, which a callback
    of the instrument gives. ::

        observation = Pyjo.Metrics.Observation(42, {'queue': 'mail'})
    """

    value: int | float
    attributes: Attributes = None


@dataclass(frozen=True)
class CallbackOptions:
    """
    The options of a collection that a callback of an observable instrument
    gets, as in OpenTelemetry.
    """

    timeout_millis: float = 10000


type Callback = Callable[[CallbackOptions], Iterable[Observation]]


class Pyjo_Metrics(Pyjo.Base.object):
    """
    :mod:`Pyjo.Metrics` inherits all methods from :mod:`Pyjo.Base` and
    implements the following new ones.
    """

    def __init__(self, *, log: Pyjo.Log.object | None = None, resource: Attributes = None) -> None:
        """::

            metrics = Pyjo.Metrics.new()
            metrics = Pyjo.Metrics.new(resource={'service.name': 'shop'})

        Construct a new :mod:`Pyjo.Metrics` object, which is the
        ``MeterProvider`` of OpenTelemetry.
        """
        self.log: Pyjo.Log.object = log if log is not None else Pyjo.Log.new()
        """::

            log = metrics.log
            metrics.log = Pyjo.Log.new()

        The log of a callback that fails and of a value that an instrument
        rejects, defaults to a :mod:`Pyjo.Log` object.
        """

        self.resource: dict[str, Any] = _resource(resource)
        """::

            attributes = metrics.resource
            metrics.resource['service.version'] = '1.0.0'

        The attributes of the resource of the metrics, the process: the
        attributes of the constructor, ``service.name`` of the environment
        variable ``OTEL_SERVICE_NAME``, and the attributes of
        ``OTEL_RESOURCE_ATTRIBUTES``, as ``key1=value1,key2=value2``, in this
        order, and the ``telemetry.sdk`` of Pyjoyment, with ``service.name``
        ``unknown_service`` by default, as OpenTelemetry has it.
        """

        self._lock = threading.Lock()
        self._meters: dict[tuple[str, str | None, str | None], Meter] = {}
        self._readers: list[Export.MetricReader] = []
        self._start: int | None = None
        self._workers: Pyjo.Metrics.Workers.object | None = None

    def add_reader(self, reader: Export.MetricReader) -> Self:
        """::

            metrics = metrics.add_reader(Pyjo.Metrics.Export.MetricReader.new())

        Add a reader, after which the instruments record, from the moment that
        the first one is added.
        """
        with self._lock:
            if reader not in self._readers:
                if self._start is None:
                    self._start = time.time_ns()
                self._readers.append(reader)
                reader.metrics = self
        return self

    def collect(self, workers: bool = False) -> Export.MetricsData:
        """::

            data = metrics.collect()
            data = metrics.collect(workers=True)

        Collect the metrics of all the meters, as a reader does, with the values
        of the observable instruments, whose callbacks it calls, of the process,
        or of all the workers of its server.
        """
        if workers and (shared := self._workers) is not None:
            return shared.collect()
        return self._data()

    # The metrics of the process, with the last values of the observable instruments when their callbacks are not called
    def _data(self, observe: bool = True) -> Export.MetricsData:
        now, start = time.time_ns(), self._start or time.time_ns()
        with self._lock:
            meters = list(self._meters.values())
        scopes = Pyjo.Collection.object(
            Export.ScopeMetrics(scope=meter.scope, metrics=collected, schema_url=meter.schema_url)
            for meter in meters
            if (collected := meter._collect(start, now, observe))  # pyright: ignore[reportPrivateUsage]
        )
        resource = Export.Resource(attributes=dict(self.resource))
        return Export.MetricsData(resource_metrics=Pyjo.Collection.new(Export.ResourceMetrics(resource, scopes)))

    # The process is a fork, whose counters start from zero, as the ones before it are those of its parent, with locks of
    # its own, as a thread of the parent may have held one
    def _forked(self) -> None:
        self._lock, self._workers = threading.Lock(), None
        if self._start is not None:
            self._start = time.time_ns()
        for meter in self._meters.values():
            meter._lock = threading.Lock()  # pyright: ignore[reportPrivateUsage]
            for instrument in meter._instruments.values():  # pyright: ignore[reportPrivateUsage]
                instrument._forked()  # pyright: ignore[reportPrivateUsage]

    def get_meter(
        self,
        name: str,
        version: str | None = None,
        schema_url: str | None = None,
        attributes: Attributes = None,
    ) -> 'Meter':
        """::

            meter = metrics.get_meter('shop')

        The same as :meth:`meter`, under the name of the ``MeterProvider`` of
        OpenTelemetry.
        """
        return self.meter(name, version, schema_url, attributes)

    def meter(
        self,
        name: str,
        version: str | None = None,
        schema_url: str | None = None,
        attributes: Attributes = None,
    ) -> 'Meter':
        """::

            meter = metrics.meter('shop')
            meter = metrics.meter('Pyjo.UserAgent', version='0.7.0')

        The meter of a name, the instrumentation scope of OpenTelemetry, as the
        name of a library or of a part of an application, the same for the same
        name, version and schema.
        """
        key = (name, version, schema_url)
        with self._lock:
            if (meter := self._meters.get(key)) is None:
                meter = self._meters[key] = Meter(self, name, version, schema_url, attributes)
        return meter

    @property
    def recording(self) -> bool:
        """::

            recording = metrics.recording

        True while a reader is added, so that the instruments record.
        """
        return bool(self._readers)

    def remove_reader(self, reader: Export.MetricReader) -> Self:
        """::

            metrics = metrics.remove_reader(reader)

        Remove a reader. The instruments stop recording once the last one is
        removed, and keep their state, but an :class:`UpDownCounter`, which
        keeps counting.
        """
        with self._lock:
            if reader in self._readers:
                self._readers.remove(reader)
                reader.metrics = None
        return self


class Meter:
    """
    A meter, which creates the instruments of its name, as the ``Meter`` of
    OpenTelemetry. A name of an instrument starts with a letter, has up to 255
    letters, digits, ``_``, ``.``, ``/`` and ``-``, and is the same instrument
    for the same name, ignoring the case.
    """

    def __init__(
        self,
        metrics: Pyjo_Metrics,
        name: str,
        version: str | None = None,
        schema_url: str | None = None,
        attributes: Attributes = None,
    ) -> None:
        self.metrics = metrics
        self.name = name
        self.version = version
        self.schema_url = schema_url
        self.scope = Export.InstrumentationScope(
            name, version, schema_url, dict(_key(attributes)) if attributes else None
        )
        self._instruments: dict[str, _Instrument] = {}
        self._lock = threading.Lock()

    def create_counter(self, name: str, unit: str = '', description: str = '') -> 'Counter':
        """::

            counter = meter.create_counter('shop.orders', unit='{order}', description='Orders.')

        A counter, whose values only increase, as the requests that a server
        has served.
        """
        return self._create(Counter, name, unit, description)

    def create_gauge(self, name: str, unit: str = '', description: str = '') -> 'Gauge':
        """::

            gauge = meter.create_gauge('shop.temperature', unit='Cel')

        A gauge, whose value is set, as a temperature.
        """
        return self._create(Gauge, name, unit, description)

    def create_histogram(
        self,
        name: str,
        unit: str = '',
        description: str = '',
        explicit_bucket_boundaries_advisory: Sequence[float] | None = None,
    ) -> 'Histogram':
        """::

            histogram = meter.create_histogram('shop.payment.duration', unit='s')
            histogram = meter.create_histogram(
                'shop.payment.duration', unit='s', explicit_bucket_boundaries_advisory=[0.1, 0.5, 1, 5]
            )

        A histogram, which counts the values in buckets, as the durations of
        the requests, with the bounds of its buckets, defaults to those of
        OpenTelemetry, from ``0`` to ``10000``.
        """
        histogram = self._create(Histogram, name, unit, description)
        if explicit_bucket_boundaries_advisory is not None and not histogram._points:  # pyright: ignore[reportPrivateUsage]
            histogram.boundaries = tuple(float(bound) for bound in sorted(explicit_bucket_boundaries_advisory))
        return histogram

    def create_observable_counter(
        self, name: str, callbacks: Sequence[Callback] | None = None, unit: str = '', description: str = ''
    ) -> 'ObservableCounter':
        """::

            meter.create_observable_counter(
                'process.cpu.time', callbacks=[lambda options: [Pyjo.Metrics.Observation(time.process_time())]], unit='s'
            )

        An observable counter, whose callbacks give the totals at each
        collection, which only increase.
        """
        return self._create(ObservableCounter, name, unit, description, callbacks)

    def create_observable_gauge(
        self, name: str, callbacks: Sequence[Callback] | None = None, unit: str = '', description: str = ''
    ) -> 'ObservableGauge':
        """::

            meter.create_observable_gauge('shop.queue.size', callbacks=[lambda options: [Pyjo.Metrics.Observation(0)]])

        An observable gauge, whose callbacks give the values at each
        collection.
        """
        return self._create(ObservableGauge, name, unit, description, callbacks)

    def create_observable_up_down_counter(
        self, name: str, callbacks: Sequence[Callback] | None = None, unit: str = '', description: str = ''
    ) -> 'ObservableUpDownCounter':
        """::

            meter.create_observable_up_down_counter(
                'shop.connections', callbacks=[lambda options: [Pyjo.Metrics.Observation(3)]]
            )

        An observable up-down counter, whose callbacks give the totals at each
        collection, which increase and decrease.
        """
        return self._create(ObservableUpDownCounter, name, unit, description, callbacks)

    def create_up_down_counter(self, name: str, unit: str = '', description: str = '') -> 'UpDownCounter':
        """::

            active = meter.create_up_down_counter('shop.active_requests', unit='{request}')

        An up-down counter, whose values increase and decrease, as the requests
        in progress.
        """
        return self._create(UpDownCounter, name, unit, description)

    def _collect(self, start: int, now: int, observe: bool) -> Pyjo.Collection.object[Export.Metric]:
        with self._lock:
            instruments = list(self._instruments.values())
        return Pyjo.Collection.object(
            metric
            for instrument in instruments
            if (metric := instrument._metric(start, now, observe)) is not None  # pyright: ignore[reportPrivateUsage]
        )

    def _create[I: _Instrument](
        self, cls: type[I], name: str, unit: str, description: str, callbacks: Sequence[Callback] | None = None
    ) -> I:
        if not _NAME.fullmatch(name):
            raise ValueError(f'Invalid name of an instrument: {name!r}')
        with self._lock:
            instrument = self._instruments.get(key := name.lower())
            if instrument is None:
                instrument = self._instruments[key] = cls(self, name, unit, description)
        if not isinstance(instrument, cls):
            raise ValueError(f'Instrument {name!r} is a {type(instrument).__name__} already')
        if callbacks:
            instrument._callbacks.extend(callbacks)  # pyright: ignore[reportPrivateUsage]
        return instrument


class _Instrument:
    def __init__(self, meter: Meter, name: str, unit: str = '', description: str = '') -> None:
        self.name = name
        self.unit = unit
        self.description = description
        self._callbacks: list[Callback] = []
        self._lock = threading.Lock()
        self._metrics = meter.metrics
        self._points: dict[_Key, Any] = {}
        self._readers = meter.metrics._readers  # pyright: ignore[reportPrivateUsage]

    def _metric(self, start: int, now: int, observe: bool = True) -> Export.Metric | None:
        with self._lock:
            points = dict(self._points)
        if not points:
            return None
        return Export.Metric(self.name, self.description, self.unit, self._data(points, start, now))

    def _forked(self) -> None:
        self._lock = threading.Lock()
        self._points = {}

    def _data(self, points: dict[_Key, Any], start: int, now: int) -> Export.Sum | Export.Gauge | Export.Histogram:
        return Export.Gauge(_numbers(points, start, now))


class Counter(_Instrument):
    """
    A counter, which :meth:`Meter.create_counter` creates.
    """

    def add(self, amount: int | float, attributes: Attributes = None) -> None:
        """::

            counter.add(1)
            counter.add(1, {'status': 'paid'})

        Add a value that is not negative.
        """
        if not self._readers:
            return
        if amount < 0:
            self._metrics.log.warn(f'Counter "{self.name}" does not add negative {amount}')
            return
        key = _key(attributes)
        with self._lock:
            self._points[key] = self._points.get(key, 0) + amount

    def _data(self, points: dict[_Key, Any], start: int, now: int) -> Export.Sum:
        return Export.Sum(_numbers(points, start, now), _CUMULATIVE, True)


class UpDownCounter(_Instrument):
    """
    An up-down counter, which :meth:`Meter.create_up_down_counter` creates.
    """

    def add(self, amount: int | float, attributes: Attributes = None) -> None:
        """::

            active.add(1)
            active.add(-1)

        Add a value, which may be negative. Once a reader has been added, the
        values are added also while none is, so that a decrement is not lost
        when the last reader is removed between it and its increment.
        """
        if self._metrics._start is None:  # pyright: ignore[reportPrivateUsage]
            return
        key = _key(attributes)
        with self._lock:
            self._points[key] = self._points.get(key, 0) + amount

    def _data(self, points: dict[_Key, Any], start: int, now: int) -> Export.Sum:
        return Export.Sum(_numbers(points, start, now), _CUMULATIVE, False)


class Gauge(_Instrument):
    """
    A gauge, which :meth:`Meter.create_gauge` creates.
    """

    def set(self, amount: int | float, attributes: Attributes = None) -> None:
        """::

            gauge.set(21.5)

        Set the value.
        """
        if not self._readers:
            return
        key = _key(attributes)
        with self._lock:
            self._points[key] = amount

    # A value that is set before the fork, as the one of the version of an application, is the one of the fork too
    def _forked(self) -> None:
        self._lock = threading.Lock()


class Histogram(_Instrument):
    """
    A histogram, which :meth:`Meter.create_histogram` creates.
    """

    def __init__(self, meter: Meter, name: str, unit: str = '', description: str = '') -> None:
        super().__init__(meter, name, unit, description)
        self.boundaries: tuple[float, ...] = DEFAULT_BOUNDARIES

    def record(self, amount: int | float, attributes: Attributes = None) -> None:
        """::

            histogram.record(0.25)
            histogram.record(0.25, {'step': 'pay'})

        Record a value.
        """
        if not self._readers:
            return
        key = _key(attributes)
        with self._lock:
            point: _Buckets | None = self._points.get(key)
            if point is None:
                point = self._points[key] = _Buckets(len(self.boundaries), amount)
            point.counts[bisect.bisect_left(self.boundaries, amount)] += 1
            point.sum += amount
            point.count += 1
            if amount < point.min:
                point.min = amount
            if amount > point.max:
                point.max = amount

    def time(self, attributes: Attributes = None) -> '_Timer':
        """::

            with histogram.time({'step': 'pay'}):
                pay()

            @histogram.time({'step': 'pay'})
            def pay(): ...

            @histogram.time({'step': 'pay'})
            async def pay(): ...

        Record the seconds that a block of ``with`` or a call of a function,
        or of a coroutine function until its coroutine is done, take, for a
        histogram of the unit ``s``. Not in the API of OpenTelemetry.
        """
        return _Timer(self, attributes)

    def _data(self, points: dict[_Key, Any], start: int, now: int) -> Export.Histogram:
        return Export.Histogram(
            Pyjo.Collection.object(
                Export.HistogramDataPoint(
                    attributes=dict(key),
                    start_time_unix_nano=start,
                    time_unix_nano=now,
                    count=point.count,
                    sum=point.sum,
                    bucket_counts=tuple(point.counts),
                    explicit_bounds=self.boundaries,
                    min=point.min,
                    max=point.max,
                )
                for key, point in points.items()
            ),
            _CUMULATIVE,
        )

    def _metric(self, start: int, now: int, observe: bool = True) -> Export.Metric | None:
        # The buckets of a point are copied, as a record changes them in place
        with self._lock:
            points = {key: point.copy() for key, point in self._points.items()}
        if not points:
            return None
        return Export.Metric(self.name, self.description, self.unit, self._data(points, start, now))


class _Buckets:
    # The state of a histogram for its attributes
    __slots__ = ('count', 'counts', 'max', 'min', 'sum')

    def __init__(self, bounds: int, amount: int | float) -> None:
        self.counts = [0] * (bounds + 1)
        self.count = 0
        self.sum: int | float = 0
        self.min = self.max = amount

    def copy(self) -> '_Buckets':
        copy = _Buckets(0, self.min)
        copy.counts, copy.count, copy.sum, copy.max = list(self.counts), self.count, self.sum, self.max
        return copy


class _Observable(_Instrument):
    def _metric(self, start: int, now: int, observe: bool = True) -> Export.Metric | None:
        # The observations of the callbacks, the last one for each attributes
        points: dict[_Key, Any] = {} if observe else self._points
        options = CallbackOptions()
        for cb in list(self._callbacks) if observe else ():
            try:
                for observation in cb(options):
                    points[_key(observation.attributes)] = observation.value
            except Exception as e:
                self._metrics.log.warn(f'Callback of "{self.name}" failed: {e}')
        self._points = points
        if not points:
            return None
        return Export.Metric(self.name, self.description, self.unit, self._data(points, start, now))


class ObservableCounter(_Observable):
    """
    An observable counter, which :meth:`Meter.create_observable_counter`
    creates.
    """

    def _data(self, points: dict[_Key, Any], start: int, now: int) -> Export.Sum:
        return Export.Sum(_numbers(points, start, now), _CUMULATIVE, True)


class ObservableUpDownCounter(_Observable):
    """
    An observable up-down counter, which
    :meth:`Meter.create_observable_up_down_counter` creates.
    """

    def _data(self, points: dict[_Key, Any], start: int, now: int) -> Export.Sum:
        return Export.Sum(_numbers(points, start, now), _CUMULATIVE, False)


class ObservableGauge(_Observable):
    """
    An observable gauge, which :meth:`Meter.create_observable_gauge` creates.
    """


class _Timer:
    # The time of a block or of a call, as a context manager and a decorator
    def __init__(self, histogram: Histogram, attributes: Attributes) -> None:
        self._histogram = histogram
        self._attributes = attributes
        self._starts: list[float] = []

    def __enter__(self) -> Self:
        self._starts.append(time.perf_counter())
        return self

    def __exit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: TracebackType | None
    ) -> None:
        self._histogram.record(time.perf_counter() - self._starts.pop(), self._attributes)

    def __call__[**P, R](self, func: Callable[P, R]) -> Callable[P, R]:
        histogram, attributes = self._histogram, self._attributes

        if inspect.iscoroutinefunction(func):

            @functools.wraps(func)
            async def timed_async(*args: P.args, **kwargs: P.kwargs) -> Any:
                start = time.perf_counter()
                try:
                    return await func(*args, **kwargs)  # pyright: ignore[reportGeneralTypeIssues]
                finally:
                    histogram.record(time.perf_counter() - start, attributes)

            return timed_async  # pyright: ignore[reportReturnType]

        @functools.wraps(func)
        def timed(*args: P.args, **kwargs: P.kwargs) -> R:
            start = time.perf_counter()
            try:
                return func(*args, **kwargs)
            finally:
                histogram.record(time.perf_counter() - start, attributes)

        return timed


_CUMULATIVE = Export.AggregationTemporality.CUMULATIVE


# The attributes as a key of a series, the same in any order, with the sequences as tuples
def _key(attributes: Attributes) -> _Key:
    if not attributes:
        return ()
    # Each measurement makes a key, and a check of a type is much cheaper than the one of an abstract class
    if _PLAIN.issuperset(map(type, attributes.values())):
        return tuple(sorted(attributes.items()))
    return tuple(
        sorted(
            (name, tuple(value) if isinstance(value, Sequence) and not isinstance(value, str) else value)
            for name, value in attributes.items()
        )
    )


def _numbers(points: dict[_Key, Any], start: int, now: int) -> Pyjo.Collection.object[Export.NumberDataPoint]:
    return Pyjo.Collection.object(Export.NumberDataPoint(dict(key), start, now, value) for key, value in points.items())


# The resource of the process, from the constructor, the environment of OpenTelemetry and the defaults, in this order
def _resource(attributes: Attributes) -> dict[str, Any]:
    resource: dict[str, Any] = {
        'service.name': 'unknown_service',
        'telemetry.sdk.language': 'python',
        'telemetry.sdk.name': 'pyjoyment',
    }
    try:
        resource['telemetry.sdk.version'] = importlib.metadata.version('Pyjoyment')
    except importlib.metadata.PackageNotFoundError:
        pass
    for pair in os.environ.get('OTEL_RESOURCE_ATTRIBUTES', '').split(','):
        name, sep, value = pair.partition('=')
        if sep and (name := urllib.parse.unquote(name.strip())):
            resource[name] = urllib.parse.unquote(value.strip())
    if service := os.environ.get('OTEL_SERVICE_NAME'):
        resource['service.name'] = service
    resource.update(dict(_key(attributes)))
    return resource


def http_method(method: str) -> str:
    """::

        method = Pyjo.Metrics.http_method('GET')

    The value of the attribute ``http.request.method`` of the semantic
    conventions of OpenTelemetry for a method of HTTP: a known method in upper
    case, and ``_OTHER`` for any other, so that a request with a method that
    a client makes up does not make a series of its own.
    """
    return upper if (upper := method.upper()) in _HTTP_METHODS else '_OTHER'


singleton = Pyjo_Metrics()
"""
The global :mod:`Pyjo.Metrics` object, the ``MeterProvider`` of the process,
which the instrumentation of the toolkit records to. ::

    meter = Pyjo.Metrics.singleton.meter('shop')
"""

new = Pyjo_Metrics.new
object = Pyjo_Metrics
Metrics = Pyjo_Metrics
