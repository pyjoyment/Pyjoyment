"""
Pyjo.Metrics.Export - The data of the metrics for exporters
===========================================================
::

    from Pyjo.Metrics.Export import MetricReader

    reader = MetricReader()

    # Or import the module, as in Google Python Style Guide

    import Pyjo.Metrics
    import Pyjo.Metrics.Export

    metrics = Pyjo.Metrics.new()
    reader = Pyjo.Metrics.Export.MetricReader.new()
    metrics.add_reader(reader)

    metrics.meter('shop').create_counter('shop.orders', unit='{order}').add(1, {'status': 'paid'})

    for resource_metrics in reader.collect().resource_metrics:
        for scope_metrics in resource_metrics.scope_metrics:
            for metric in scope_metrics.metrics:
                for point in metric.data.data_points:
                    print(metric.name, point.attributes, point.value)

:mod:`Pyjo.Metrics.Export` is the data model of the metrics of
OpenTelemetry, which a :class:`MetricReader` collects from
:mod:`Pyjo.Metrics` for an exporter, with the names of the SDK of
OpenTelemetry for Python, ``opentelemetry.sdk.metrics.export``, so that an
exporter of a distribution of its own, as the text format of Prometheus,
which a scrape reads, or OTLP, which an exporter pushes, maps them one to one.

The data is cumulative: each data point holds the value since
``start_time_unix_nano``, the moment that the first reader was added, or that
the worker of :mod:`Pyjo.Server.Prefork` started, and a
counter does not decrease from one collection to the next. The times are in
nanoseconds since the epoch, as OTLP has them.

See also
--------

:mod:`Pyjo.Metrics`, https://opentelemetry.io/docs/specs/otel/metrics/data-model/.

It has no counterpart in Mojolicious.

Classes
-------
"""

import Pyjo.Base
import Pyjo.Collection

import enum

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Self


if TYPE_CHECKING:
    import Pyjo.Metrics


class AggregationTemporality(enum.IntEnum):
    """
    The temporality of a :class:`Sum` or a :class:`Histogram`, with the values
    of OTLP. :mod:`Pyjo.Metrics` gives ``CUMULATIVE`` only.
    """

    UNSPECIFIED = 0
    DELTA = 1
    CUMULATIVE = 2


@dataclass(frozen=True)
class NumberDataPoint:
    """
    The value of a :class:`Sum` or a :class:`Gauge` with its attributes.
    """

    attributes: dict[str, Any]
    start_time_unix_nano: int
    time_unix_nano: int
    value: int | float


@dataclass(frozen=True)
class HistogramDataPoint:
    """
    The buckets of a :class:`Histogram` with its attributes: ``bucket_counts``
    has one count more than ``explicit_bounds``, of the values above the last
    bound, and a value equal to a bound is counted in the bucket that the bound
    ends.
    """

    attributes: dict[str, Any]
    start_time_unix_nano: int
    time_unix_nano: int
    count: int
    sum: int | float
    bucket_counts: tuple[int, ...]
    explicit_bounds: tuple[float, ...]
    min: int | float
    max: int | float


@dataclass(frozen=True)
class Sum:
    """
    The data of a counter, ``is_monotonic``, or of an up-down counter.
    """

    data_points: Pyjo.Collection.object[NumberDataPoint]
    aggregation_temporality: AggregationTemporality
    is_monotonic: bool


@dataclass(frozen=True)
class Gauge:
    """
    The data of a gauge, its last values.
    """

    data_points: Pyjo.Collection.object[NumberDataPoint]


@dataclass(frozen=True)
class Histogram:
    """
    The data of a histogram.
    """

    data_points: Pyjo.Collection.object[HistogramDataPoint]
    aggregation_temporality: AggregationTemporality


@dataclass(frozen=True)
class Metric:
    """
    The data of an instrument, with its name, its description and its unit.
    """

    name: str
    description: str
    unit: str
    data: Sum | Gauge | Histogram


@dataclass(frozen=True)
class InstrumentationScope:
    """
    The meter whose instruments made the metrics, with the name, the version,
    the schema and the attributes that :meth:`Pyjo.Metrics.Pyjo_Metrics.meter`
    got.
    """

    name: str
    version: str | None = None
    schema_url: str | None = None
    attributes: dict[str, Any] | None = None


@dataclass(frozen=True)
class ScopeMetrics:
    """
    The metrics of a meter.
    """

    scope: InstrumentationScope
    metrics: Pyjo.Collection.object[Metric]
    schema_url: str | None = None


@dataclass(frozen=True)
class Resource:
    """
    The entity that the metrics are of, the process with its service, as
    :attr:`Pyjo.Metrics.Pyjo_Metrics.resource` has it.
    """

    attributes: dict[str, Any]
    schema_url: str | None = None


@dataclass(frozen=True)
class ResourceMetrics:
    """
    The metrics of a resource, by meter.
    """

    resource: Resource
    scope_metrics: Pyjo.Collection.object[ScopeMetrics]
    schema_url: str | None = None


@dataclass(frozen=True)
class MetricsData:
    """
    The metrics of a collection, which :meth:`MetricReader.collect` returns.
    """

    resource_metrics: Pyjo.Collection.object[ResourceMetrics]


class MetricReader(Pyjo.Base.object):
    """
    A reader of the metrics of :mod:`Pyjo.Metrics`, which an exporter has, as
    the ``MetricReader`` of the SDK of OpenTelemetry. The instruments record
    only while a reader is added, so that they cost nothing without an
    exporter.
    """

    def __init__(self, *, workers: bool = False) -> None:
        """::

            reader = Pyjo.Metrics.Export.MetricReader.new()
            reader = Pyjo.Metrics.Export.MetricReader.new(workers=True)

        Construct a new reader, which :meth:`Pyjo.Metrics.Pyjo_Metrics.add_reader`
        adds.
        """
        self.metrics: Pyjo.Metrics.object | None = None
        """::

            metrics = reader.metrics

        The :mod:`Pyjo.Metrics` that the reader is added to, or ``None``.
        """

        self.workers = workers
        """::

            boolean = reader.workers
            reader.workers = True

        Collect the metrics of all the workers of :mod:`Pyjo.Server.Prefork`, for
        an exporter that a scrape reads, defaults to a false value, the metrics
        of the process, for an exporter that pushes, which each worker has. It is
        set before the server starts its workers.
        """

    def collect(self) -> MetricsData:
        """::

            data = reader.collect()

        Collect the metrics, with the values of the observable instruments,
        whose callbacks it calls, of the process, or of all the :attr:`workers`.
        """
        if (metrics := self.metrics) is None:
            raise RuntimeError('The reader is not added to metrics')
        return metrics.collect(workers=self.workers)

    def shutdown(self) -> Self:
        """::

            reader = reader.shutdown()

        Remove the reader from its metrics.
        """
        if (metrics := self.metrics) is not None:
            metrics.remove_reader(self)
        return self
