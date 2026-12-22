"""
Pyjo.Metrics.Workers - The metrics of the workers of a server
=============================================================
::

    from Pyjo.Metrics.Workers import Workers

    # The manager, before it starts its workers
    manager = Workers(metrics)

    # Or import the module, as in Google Python Style Guide

    import Pyjo.Metrics.Workers

    # The manager, before it starts its workers
    manager = Pyjo.Metrics.Workers.new(metrics)

    # A worker, a process of its own
    worker = Pyjo.Metrics.Workers.new(metrics, dir=manager.dir, id=1, name='0')
    worker.save()

    # The metrics of the manager and of all the workers
    data = worker.collect()

    # The manager, once the worker has stopped, and at its end
    manager.stopped(1)
    manager.remove()

:mod:`Pyjo.Metrics.Workers` gives the metrics of the processes of a server as
the ones of one application, which :mod:`Pyjo.Server.Prefork` uses for a
:class:`~Pyjo.Metrics.Export.MetricReader` with
:attr:`~Pyjo.Metrics.Export.MetricReader.workers`.

Each worker saves its metrics, the whole of them, in a file of its own in a
directory of the manager, and the process that collects reads the files of the
others. The manager keeps what is left of the workers that have stopped in one
file with its own metrics, so that the number of the files is the one of the
workers.

- Counters, up-down counters and histograms are summed, the observable ones
  too, so a callback of them observes what its process has. The counters and
  the histograms of a worker that has stopped stay in the sum, and its up-down
  counters leave it.
- A gauge has a series for each worker, with the name of the worker in the
  attribute ``pyjo.server.worker``, until the worker stops. A gauge of the
  manager is not collected, as the workers have those that are set before they
  start.

The metrics of the other processes are as old as their last :meth:`save`.

See also
--------

:mod:`Pyjo.Metrics`, :mod:`Pyjo.Metrics.Export`, :mod:`Pyjo.Server.Prefork`.

It has no counterpart in Mojolicious.

Classes
-------
"""

import Pyjo.Base
import Pyjo.Collection
import Pyjo.Metrics

from Pyjo.Metrics import Export

import json
import os
import shutil
import tempfile
import threading
import time

from dataclasses import dataclass, field, replace
from typing import Any


type _Key = tuple[tuple[str, Any], ...]
type _Scope = tuple[str, str | None, str | None, _Key]
type _State = dict[_Scope, dict[str, _Series]]

_COUNTER, _GAUGE, _HISTOGRAM, _UP_DOWN_COUNTER = 'counter', 'gauge', 'histogram', 'up_down_counter'

# The kinds that a worker leaves when it stops, and the ones of the manager
_LEFT = (_COUNTER, _HISTOGRAM)
_MANAGER = (_COUNTER, _HISTOGRAM, _UP_DOWN_COUNTER)

# The attribute of a gauge with the name of its worker
_WORKER = 'pyjo.server.worker'

# The file of the manager, next to the ones of the workers, which have their IDs, and how many of the workers that have
# stopped last it names
_FILE = 'manager.json'
_STOPPED = 100


@dataclass
class _Series:
    # The points of an instrument by their attributes: a number, or the counts of the buckets, the sum, the minimum and
    # the maximum of a histogram, whose bounds all its points have
    kind: str
    name: str
    description: str
    unit: str
    bounds: tuple[float, ...] = ()
    points: dict[_Key, Any] = field(default_factory=dict[_Key, Any])


class Pyjo_Metrics_Workers(Pyjo.Base.object):
    """
    :mod:`Pyjo.Metrics.Workers` inherits all methods from :mod:`Pyjo.Base` and
    implements the following new ones.
    """

    def __init__(
        self,
        metrics: Pyjo.Metrics.object,
        *,
        dir: str | os.PathLike[str] | None = None,
        id: int | None = None,
        name: str = '',
    ) -> None:
        """::

            manager = Pyjo.Metrics.Workers.new(metrics)
            worker = Pyjo.Metrics.Workers.new(metrics, dir=manager.dir, id=1, name='0')

        Construct a new :mod:`Pyjo.Metrics.Workers` object, of the manager, which
        makes a temporary directory that only its user can read, or of a worker,
        with the directory of the manager, an ID that no other worker of the
        manager has had, higher than those before it, and a name for its gauges,
        which a worker that takes its place may have again.
        """
        self.metrics: Pyjo.Metrics.object = metrics
        """::

            metrics = workers.metrics

        The :mod:`Pyjo.Metrics` of the process.
        """

        self.id: int | None = id
        """::

            id = workers.id

        The ID of the worker, or ``None`` for the manager.
        """

        self.name: str = name
        """::

            name = workers.name

        The name of the worker, the value of ``pyjo.server.worker`` of its gauges.
        """

        self.dir: str = os.fspath(dir) if dir is not None else tempfile.mkdtemp(prefix='pyjo-metrics-')
        """::

            dir = workers.dir

        The directory of the files.
        """

        self._failed = False
        self._left: _State = {}
        self._lock = threading.Lock()
        self._saved: str | None = None
        self._skipped: set[str] = set()
        self._stopped: list[int] = []
        self._unlink: list[int] = []

    def collect(self) -> Export.MetricsData:
        """::

            data = workers.collect()

        Collect the metrics of all the processes, as
        :meth:`Pyjo.Metrics.Pyjo_Metrics.collect` does with ``workers``. The
        process saves its own first, so that a counter does not decrease in the
        next collection, when another process does it.
        """
        now = time.time_ns()
        with self._lock:
            own = self._save(True)

            # The files of the workers are read before the one of the manager, which has a worker that has stopped before
            # its file is removed: a worker is in one of them at least, and one that the manager names is not counted
            # again
            files: dict[int, dict[str, Any]] = {}
            for id in self._ids():
                if (file := own if id == self.id else self._read(f'{id}.json')) is not None:
                    files[id] = file
            if self.id is not None:
                files[self.id] = own
            manager = own if self.id is None else self._read(_FILE)

            state: _State = {}
            stopped: list[int] = []
            start = own['start']
            if manager is not None:
                stopped, start = manager['stopped'], manager['start']
                self._merge(state, _load(manager['scopes']), _MANAGER)
            for id, file in sorted(files.items()):
                if id not in stopped:
                    self._merge(state, _load(file['scopes']), None, file['name'])
        resource = Export.Resource(attributes={**self.metrics.resource})
        scopes = _scopes(state, start, now)
        return Export.MetricsData(resource_metrics=Pyjo.Collection.new(Export.ResourceMetrics(resource, scopes)))

    def remove(self) -> None:
        """::

            workers.remove()

        Remove the directory, as the manager does at its end.
        """
        shutil.rmtree(self.dir, ignore_errors=True)

    def save(self, observe: bool = True) -> None:
        """::

            workers.save()
            workers.save(observe=False)

        Save the metrics of the process in its file, with the values of the
        observable instruments, whose callbacks a worker calls, or the last
        values that they gave. The manager does not call them.
        """
        with self._lock:
            self._save(observe)

    def stopped(self, id: int) -> None:
        """::

            workers.stopped(1)

        Keep what is left of a worker that has stopped in the file of the
        manager, and remove the file of the worker.
        """
        with self._lock:
            if (file := self._read(f'{id}.json')) is not None:
                self._merge(self._left, _load(file['scopes']), _LEFT)
            self._stopped = [*self._stopped, id][-_STOPPED:]
            self._unlink.append(id)
            self._save(False)

    # The IDs of the workers that have a file
    def _ids(self) -> list[int]:
        try:
            names = os.listdir(self.dir)
        except OSError:
            return []
        return sorted(int(name[:-5]) for name in names if name.endswith('.json') and name[:-5].isdecimal())

    # The counters of a worker are added to the ones of the others, and its gauges get its name
    def _merge(self, into: _State, state: _State, kinds: tuple[str, ...] | None, name: str = '') -> None:
        for scope, metrics in state.items():
            for key, series in metrics.items():
                if kinds is not None and series.kind not in kinds:
                    continue
                target = into.setdefault(scope, {}).setdefault(key, replace(series, points={}))
                if target.kind != series.kind or target.bounds != series.bounds:
                    if key not in self._skipped:
                        self._skipped.add(key)
                        self.metrics.log.warn(f'Instrument "{series.name}" differs between the workers')
                    continue
                points = target.points
                for attributes, value in series.points.items():
                    if series.kind == _GAUGE:
                        points[tuple(sorted({**dict(attributes), _WORKER: name}.items()))] = value
                    elif (point := points.get(attributes)) is None:
                        points[attributes] = value
                    elif series.kind == _HISTOGRAM:
                        counts, sum, low, high = value
                        points[attributes] = (
                            [a + b for a, b in zip(point[0], counts, strict=True)],
                            point[1] + sum,
                            min(point[2], low),
                            max(point[3], high),
                        )
                    else:
                        points[attributes] = point + value

    def _read(self, name: str) -> dict[str, Any] | None:
        try:
            with open(os.path.join(self.dir, name), encoding='utf-8') as f:
                return json.load(f)
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as e:
            self.metrics.log.warn(f'Can\'t read the metrics of a worker from "{name}": {e}')
            return None

    # The metrics of the process as they are saved. A file is written next to the one before and renamed, so that whoever
    # reads it gets the whole of one of them
    def _save(self, observe: bool) -> dict[str, Any]:
        manager = self.id is None
        data = self.metrics._data(observe and not manager)  # pyright: ignore[reportPrivateUsage]
        state = _state(data)
        file: dict[str, Any] = {'name': self.name, 'start': self.metrics._start or 0}  # pyright: ignore[reportPrivateUsage]
        if manager:
            merged: _State = {}
            self._merge(merged, self._left, None)
            self._merge(merged, state, _MANAGER)
            state = merged
            file['stopped'] = self._stopped
        file['scopes'] = _dump(state)
        text = json.dumps(file, default=_plain)
        if text != self._saved:
            path = os.path.join(self.dir, _FILE if manager else f'{self.id}.json')
            try:
                with open(f'{path}.tmp', 'w', encoding='utf-8') as f:
                    f.write(text)
                os.replace(f'{path}.tmp', path)
            except OSError as e:
                if not self._failed:
                    self._failed = True
                    self.metrics.log.error(f"Can't save the metrics of the process: {e}")
                return json.loads(text)
            self._failed, self._saved = False, text

        # The files of the workers that have stopped, once the file of the manager has what is left of them
        while self._unlink:
            path = os.path.join(self.dir, f'{self._unlink.pop()}.json')
            for name in (path, f'{path}.tmp'):
                try:
                    os.unlink(name)
                except OSError:
                    pass
        return json.loads(text)


# The state of the metrics that a process has collected
def _state(data: Export.MetricsData) -> _State:
    state: _State = {}
    for resource_metrics in data.resource_metrics:
        for scope_metrics in resource_metrics.scope_metrics:
            scope = scope_metrics.scope
            metrics = state[scope.name, scope.version, scope.schema_url, _key(scope.attributes or {})] = {}
            for metric in scope_metrics.metrics:
                series = _Series(_GAUGE, metric.name, metric.description, metric.unit)
                if isinstance(metric.data, Export.Histogram):
                    series.kind = _HISTOGRAM
                    for point in metric.data.data_points:
                        series.bounds = point.explicit_bounds
                        series.points[_key(point.attributes)] = (point.bucket_counts, point.sum, point.min, point.max)
                else:
                    if isinstance(metric.data, Export.Sum):
                        series.kind = _COUNTER if metric.data.is_monotonic else _UP_DOWN_COUNTER
                    for point in metric.data.data_points:
                        series.points[_key(point.attributes)] = point.value
                metrics[metric.name.lower()] = series
    return state


# The state as JSON, with the attributes as lists, and back
def _dump(state: _State) -> list[Any]:
    return [
        [
            *scope,
            [[s.kind, s.name, s.description, s.unit, s.bounds, list(s.points.items())] for s in metrics.values()],
        ]
        for scope, metrics in state.items()
    ]


def _load(scopes: list[Any]) -> _State:
    return {
        (name, version, schema_url, _key(dict(attributes))): {
            metric.lower(): _Series(
                kind, metric, description, unit, tuple(bounds), {_key(dict(key)): value for key, value in points}
            )
            for kind, metric, description, unit, bounds, points in metrics
        }
        for name, version, schema_url, attributes, metrics in scopes
    }


# The attributes as Pyjo.Metrics has them for a key, with the sequences as tuples, which JSON has as lists
def _key(attributes: dict[str, Any]) -> _Key:
    return tuple(sorted((name, tuple(v) if isinstance(v, list) else v) for name, v in attributes.items()))  # pyright: ignore[reportUnknownArgumentType]


# A number that is not one of Python, as a decimal, and any other value of an attribute as a string
def _plain(value: Any) -> Any:
    try:
        return float(value)
    except (TypeError, ValueError):
        return str(value)


def _scopes(state: _State, start: int, now: int) -> Pyjo.Collection.object[Export.ScopeMetrics]:
    return Pyjo.Collection.object(
        Export.ScopeMetrics(
            scope=Export.InstrumentationScope(name, version, schema_url, dict(attributes) if attributes else None),
            metrics=Pyjo.Collection.object(
                Export.Metric(series.name, series.description, series.unit, _data(series, start, now))
                for series in metrics.values()
            ),
            schema_url=schema_url,
        )
        for (name, version, schema_url, attributes), metrics in state.items()
    )


def _data(series: _Series, start: int, now: int) -> Export.Sum | Export.Gauge | Export.Histogram:
    cumulative = Export.AggregationTemporality.CUMULATIVE
    if series.kind == _HISTOGRAM:
        return Export.Histogram(
            Pyjo.Collection.object(
                Export.HistogramDataPoint(
                    attributes=dict(key),
                    start_time_unix_nano=start,
                    time_unix_nano=now,
                    count=sum(counts),
                    sum=total,
                    bucket_counts=tuple(counts),
                    explicit_bounds=series.bounds,
                    min=low,
                    max=high,
                )
                for key, (counts, total, low, high) in series.points.items()
            ),
            cumulative,
        )
    points = Pyjo.Collection.object(
        Export.NumberDataPoint(dict(key), start, now, value) for key, value in series.points.items()
    )
    if series.kind == _GAUGE:
        return Export.Gauge(points)
    return Export.Sum(points, cumulative, series.kind == _COUNTER)


new = Pyjo_Metrics_Workers.new
object = Pyjo_Metrics_Workers
Workers = Pyjo_Metrics_Workers
