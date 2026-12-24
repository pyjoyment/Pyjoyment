"""
Pyjo.Metrics.Runtime - Metrics of the process and of Python
===========================================================
::

    from Pyjo.Metrics.Runtime import Runtime

    Runtime(app.metrics)

    # Or import the module, as in Google Python Style Guide

    import Pyjo.Metrics.Runtime

    Pyjo.Metrics.Runtime.new(app.metrics)

:mod:`Pyjo.Metrics.Runtime` adds the metrics of the process and of its Python
to :mod:`Pyjo.Metrics`, as the ``process_`` and ``go_`` metrics of a program in
Go: whether the garbage collector, the CPU or the memory is behind a server
that is slow, whether it leaks memory or file descriptors, and whether it has
been started again. An application adds them once, before its server starts.

They are observable instruments, which cost nothing between two collections of
an exporter. Their names are those of the semantic conventions of
OpenTelemetry, where they have them, and an exporter of Prometheus names them
as ``process_cpu_time_seconds_total``. A metric that the platform does not give
is left out.

``cpython.gc.collections``, ``cpython.gc.collected_objects`` and ``cpython.gc.uncollectable_objects``
    Counters of the collections of the garbage collector, of the objects that
    it has collected and of those that it could not, with
    ``cpython.gc.generation``, on CPython.

``pyjo.gc.time``
    A counter of the time that the garbage collector has taken, in seconds,
    with ``cpython.gc.generation``, on CPython 3.15 and newer.

``pyjo.info``
    A gauge that is always ``1``, with the ``version`` of Pyjoyment and the
    ``reactor`` in its attributes, as ``Pyjo.Reactor.Asyncio``, the one that
    :meth:`Pyjo.Reactor.Pyjo_Reactor.detect` gives, which is not the one of
    ``PYJO_REACTOR`` when that does not load.

``process.context_switches``
    A counter of the context switches, with ``process.context_switch.type``,
    ``voluntary`` for those that wait, as for I/O, and ``involuntary`` for those
    of a CPU that other threads and processes need, everywhere but on Windows.

``process.cpu.time``
    A counter of the CPU time, in seconds, with ``cpu.mode``, ``user`` or
    ``system``.

``process.memory.usage``
    An up-down counter of the physical memory in use, in bytes, on Linux.

``process.paging.faults``
    A counter of the page faults, with ``system.paging.fault.type``, ``major``
    for those that read a disk, or ``minor``, everywhere but on Windows.

``process.thread.count``
    An up-down counter of the threads, those of the libraries in C too, on
    Linux.

``process.unix.file_descriptor.count``
    An up-down counter of the open file descriptors, on Linux and macOS.

``process.uptime``
    A gauge of the time since the module was loaded, or since the worker of
    :mod:`Pyjo.Server.Prefork` was started, in seconds.

``python.info``
    A gauge that is always ``1``, with the version of Python in its attributes
    ``implementation``, ``version``, ``major``, ``minor`` and ``patchlevel``, which
    is ``python_info`` in Prometheus, as its client for Python has it.

The resource of the metrics gets ``process.runtime.name``,
``process.runtime.version`` and ``process.runtime.description`` too, unless it
has them, as the ones of ``OTEL_RESOURCE_ATTRIBUTES``.

The workers of :mod:`Pyjo.Server.Prefork` are processes with metrics of their
own, without what the manager had before it started them. For an exporter that
collects all of them, as the section Workers of :mod:`Pyjo.Metrics` has it, the
counters and the up-down counters are the sum of the workers, without the
manager, so ``process.memory.usage`` counts the memory that the workers share
once for each of them, and the gauges have a series for each worker.

See also
--------

:mod:`Pyjo.Metrics`,
https://opentelemetry.io/docs/specs/semconv/system/process-metrics/,
https://opentelemetry.io/docs/specs/semconv/runtime/cpython-metrics/.

It has no counterpart in Mojolicious.

Classes
-------
"""

import Pyjo.Base
import Pyjo.Metrics
import Pyjo.Reactor

from Pyjo.Metrics import CallbackOptions, Observation
from Pyjo.Util import steady_time

import gc
import importlib.metadata
import os
import platform
import sys

from typing import Any, cast


if sys.platform != 'win32':
    import resource


_version: str | None = None
try:
    _version = importlib.metadata.version('Pyjoyment')
except importlib.metadata.PackageNotFoundError:
    pass

# When the process started, as far as its metrics know, and the statistics of the garbage collector that it had then, as
# a fork has those of its parent, where the kernel starts its CPU time from zero
_started = steady_time()
_inherited: list[dict[str, Any]] = []


class Pyjo_Metrics_Runtime(Pyjo.Base.object):
    """
    :mod:`Pyjo.Metrics.Runtime` inherits all methods from :mod:`Pyjo.Base` and
    implements the following new ones.
    """

    def __init__(self, metrics: Pyjo.Metrics.object | None = None) -> None:
        """::

            runtime = Pyjo.Metrics.Runtime.new()
            runtime = Pyjo.Metrics.Runtime.new(app.metrics)

        Construct a new :mod:`Pyjo.Metrics.Runtime` object, and add the metrics
        of the process to the given :mod:`Pyjo.Metrics` object, or to
        :data:`Pyjo.Metrics.singleton`, which keeps them, so the object itself
        does not have to be kept.
        """
        self.metrics: Pyjo.Metrics.object = metrics if metrics is not None else Pyjo.Metrics.singleton
        """::

            metrics = runtime.metrics

        The :mod:`Pyjo.Metrics` object that has the metrics.
        """

        for name, value in _runtime().items():
            self.metrics.resource.setdefault(name, value)

        meter = self.metrics.meter('Pyjo.Metrics.Runtime')
        counter, gauge = meter.create_observable_counter, meter.create_observable_gauge
        up_down_counter = meter.create_observable_up_down_counter

        counter('cpython.gc.collections', [_gc('collections')], '{collection}', 'Collections of the garbage collector.')
        counter('cpython.gc.collected_objects', [_gc('collected')], '{object}', 'Objects that were collected.')
        counter(
            'cpython.gc.uncollectable_objects', [_gc('uncollectable')], '{object}', 'Objects that were uncollectable.'
        )
        counter('pyjo.gc.time', [_gc('duration')], 's', 'Time that the garbage collector has taken.')
        counter('process.context_switches', [_context_switches], '{context_switch}', 'Context switches.')
        counter('process.cpu.time', [_cpu_time], 's', 'CPU time.')
        counter('process.paging.faults', [_paging_faults], '{fault}', 'Page faults.')
        up_down_counter('process.memory.usage', [_memory_usage], 'By', 'Physical memory in use.')
        up_down_counter('process.thread.count', [_thread_count], '{thread}', 'Threads.')
        up_down_counter(
            'process.unix.file_descriptor.count', [_file_descriptors], '{file_descriptor}', 'Open file descriptors.'
        )
        gauge('process.uptime', [_uptime], 's', 'Time since the process was started.')
        gauge('pyjo.info', [_pyjo_info], '', 'The version of Pyjoyment and its reactor.')
        gauge('python.info', [_python_info], '', 'The version of Python.')


# The callbacks of the instruments, which observe nothing where the platform does not give the metric


# PyPy gives an object in the place of the list, and a Python before 3.15 no duration
def _gc(key: str) -> Pyjo.Metrics.Callback:
    def observe(options: CallbackOptions) -> list[Observation]:
        return [
            Observation(
                stats[key] - (_inherited[generation][key] if _inherited else 0), {'cpython.gc.generation': generation}
            )
            for generation, stats in enumerate(_gc_stats())
            if key in stats
        ]

    return observe


def _gc_stats() -> list[dict[str, Any]]:
    stats: Any = gc.get_stats()
    return cast(list[dict[str, Any]], stats) if isinstance(stats, list) else []


def _context_switches(options: CallbackOptions) -> list[Observation]:
    if sys.platform == 'win32':
        return []
    usage = resource.getrusage(resource.RUSAGE_SELF)
    return [
        Observation(usage.ru_nvcsw, {'process.context_switch.type': 'voluntary'}),
        Observation(usage.ru_nivcsw, {'process.context_switch.type': 'involuntary'}),
    ]


# os.times() counts in ticks of the clock, of 10 ms, which hide the CPU time of a process with little to do
def _cpu_time(options: CallbackOptions) -> list[Observation]:
    if sys.platform == 'win32':
        times = os.times()
        user, system = times.user, times.system
    else:
        usage = resource.getrusage(resource.RUSAGE_SELF)
        user, system = usage.ru_utime, usage.ru_stime
    return [Observation(user, {'cpu.mode': 'user'}), Observation(system, {'cpu.mode': 'system'})]


def _paging_faults(options: CallbackOptions) -> list[Observation]:
    if sys.platform == 'win32':
        return []
    usage = resource.getrusage(resource.RUSAGE_SELF)
    return [
        Observation(usage.ru_majflt, {'system.paging.fault.type': 'major'}),
        Observation(usage.ru_minflt, {'system.paging.fault.type': 'minor'}),
    ]


# The second number of statm is the resident pages. The peak, which getrusage has on the other platforms, is not the
# memory in use
def _memory_usage(options: CallbackOptions) -> list[Observation]:
    if (statm := _proc('statm')) is None:
        return []
    return [Observation(int(statm.split()[1]) * os.sysconf('SC_PAGE_SIZE'))]


def _thread_count(options: CallbackOptions) -> list[Observation]:
    for line in (_proc('status') or b'').splitlines():
        if line.startswith(b'Threads:'):
            return [Observation(int(line.split()[1]))]
    return []


# Without the descriptor that reads the directory. /dev/fd of another system may have the standard streams only
def _file_descriptors(options: CallbackOptions) -> list[Observation]:
    try:
        return [Observation(len(os.listdir('/dev/fd' if sys.platform == 'darwin' else '/proc/self/fd')) - 1)]
    except FileNotFoundError:
        return []


def _uptime(options: CallbackOptions) -> list[Observation]:
    return [Observation(steady_time() - _started)]


# The version is left out, as in the resource, when Pyjoyment is not installed
def _pyjo_info(options: CallbackOptions) -> list[Observation]:
    attributes = {'reactor': Pyjo.Reactor.detect()}
    if _version is not None:
        attributes['version'] = _version
    return [Observation(1, attributes)]


def _python_info(options: CallbackOptions) -> list[Observation]:
    major, minor, patchlevel = platform.python_version_tuple()
    return [
        Observation(
            1,
            {
                'implementation': platform.python_implementation(),
                'version': platform.python_version(),
                'major': major,
                'minor': minor,
                'patchlevel': patchlevel,
            },
        )
    ]


def _proc(name: str) -> bytes | None:
    try:
        with open(f'/proc/self/{name}', 'rb') as f:
            return f.read()
    except FileNotFoundError:
        return None


# The attributes of the resource, with the values that the semantic conventions give for Python
def _runtime() -> dict[str, str]:
    version = sys.implementation.version
    final = version.releaselevel == 'final' and not version.serial
    return {
        'process.runtime.name': sys.implementation.name,
        'process.runtime.version': '.'.join(str(part) for part in (version[:3] if final else version)),
        'process.runtime.description': sys.version,
    }


def _after_fork_in_child() -> None:
    global _inherited, _started
    _inherited, _started = _gc_stats(), steady_time()


if hasattr(os, 'register_at_fork'):
    os.register_at_fork(after_in_child=_after_fork_in_child)


new = Pyjo_Metrics_Runtime.new
object = Pyjo_Metrics_Runtime
Runtime = Pyjo_Metrics_Runtime
