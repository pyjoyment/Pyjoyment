r"""
Pyjo.Prove - Run test scripts
=============================
::

    $ python -m Pyjo.Prove t/Pyjo t/docs
    $ python -m Pyjo.Prove -r -j 4 t
    $ pyjo-prove -v t/Pyjo/URL.py

:mod:`Pyjo.Prove` runs test scripts which print the
`Test Anything Protocol <https://testanything.org/>`_ (TAP), such as the ones
written with :mod:`Pyjo.Test`, and reports their results. It is inspired by
Perl's ``prove`` and accepts the options of it that make sense for Python.

A directory runs every script with the extension ``.py`` in it, and with
``-r`` in its subdirectories too. Without arguments it runs ``t``.

A test script passes when it exits with status ``0``, declares a plan, runs as
many tests as planned and none of them fails, except the ``TODO`` tests. A
plan of ``1..0 # SKIP reason`` skips the whole script. ``Bail out!`` stops the
whole run. Indented lines belong to subtests and are not parsed: the parent
test point stands for the whole subtest.

A script with the inline metadata of
`PEP 723 <https://peps.python.org/pep-0723/>`_ is skipped without running when
the Python that runs it does not satisfy its ``requires-python``, as a script
with the syntax of a newer Python, which an older one cannot compile, so that
the script cannot skip itself. ::

    # /// script
    # requires-python = ">=3.14"
    # ///

The summary ends with ``Result: PASS`` when every test script passed,
``Result: FAIL`` when one did not, and ``Result: NOTESTS`` when they passed
without running a test, as when every one of them was skipped. The exit status is ``0`` when every test script passed and ``1`` otherwise.
Ctrl-C (``SIGINT``) stops the run: the test scripts that are running are
killed, with the processes they started, and the harness dies of the signal,
or with ``--trap`` prints the summary of the test scripts that have finished.

Options
-------

``-r``, ``--recurse``
    Run the test scripts in subdirectories too.

``-j N``, ``--jobs N``
    Run up to N test scripts at the same time, or with ``0`` as many as the
    processors that the harness may use. ::

        $ python -m Pyjo.Prove -j 0 -r t

    ``prove`` has no such value.

``-v``, ``--verbose``
    Print the TAP output of each test script, and set the environment
    variable ``PYJO_HARNESS_IS_VERBOSE`` of the test scripts to ``1``, as
    ``prove`` sets ``HARNESS_IS_VERBOSE``, which tells :mod:`Pyjo.Test.Pyjo`
    to log everything.

``-I DIR``, ``--include DIR``
    Add the directory to ``PYTHONPATH`` of the test scripts. Can be repeated.

``-l``, ``--lib``
    Add the current directory to ``PYTHONPATH`` of the test scripts, as
    ``-I .`` does, where ``prove`` adds ``lib``.

``--ext EXT``
    Extension of the test scripts in a directory, ``.py`` by default.

``--exec CMD``
    Command that runs a test script, the current Python interpreter by default.
    A script whose command cannot start fails with the reason.

``--ignore PATH``
    Leave the file or the directory of the path out of the test scripts found
    in a directory, as ``--ignore`` of pytest does, as a directory of modules
    that the test scripts share. Can be repeated. ::

        $ python -m Pyjo.Prove -r --ignore t/lib t

    It is not in the results at all, where a script that the options below
    skip is reported as skipped. A script or a directory that the command
    line names runs anyway, and a path that does not exist warns on the
    standard error.
    ``prove`` has no such option, nor the one below.

``--ignore-glob PATTERN``
    The same for the files and the directories whose path matches the pattern
    of a shell, from the current directory, as ``--ignore-glob`` of pytest
    does, where ``*`` matches ``/`` too, so that a pattern that starts with it
    is for every directory. Can be repeated. ::

        $ python -m Pyjo.Prove -r --ignore-glob '*/lib' --ignore-glob '*_helper.py' t

``--skip-file FILE``
    Skip the test script of the path without running it, as a script whose
    plan skips it, with the option in the reason of its line, so that a script
    is skipped for a while without being removed or changed. Can be
    repeated. ::

        t/Pyjo/UserAgent_online.py ........ skipped: --skip-file

    A path is compared as :func:`find_scripts` gives it, with ``/`` between
    its levels and without ``./``, also the one of a script that the command
    line names, and a path that is no file warns on the standard error, as a
    script that was renamed would skip nothing. ``prove`` has no such option,
    nor the two below.

``--skip-pattern PATTERN``
    Skip the test scripts whose path the regular expression matches, as
    :func:`re.search` does. Can be repeated. ::

        $ python -m Pyjo.Prove -r --skip-pattern '_online\.py$' --skip-pattern '^t/servers/' t

``--skip-list FILE``
    Skip the test scripts of the file, a path on each line, from the current
    directory, where a line that starts with ``#`` is a comment and an empty
    line is nothing, so that the reason of each goes into the comment above
    it. Can be repeated. ::

        # The remote hosts are down
        t/Pyjo/UserAgent_online.py

``--timeout SECONDS``
    The most time a test script may run, no limit by default. A test script
    that runs longer is killed, with the processes it started, and fails.

``--trap``
    Print the summary of the test scripts that have finished when Ctrl-C
    interrupts the run.

``--capture-stderr``
    Keep the standard error of each test script and print it after the line of
    its result, each line after the name of the script, instead of letting it
    through as the script writes it, where the scripts that run at the same
    time with ``-j`` mix it. ::

        t/Pyjo/URL.py ........ ok
        t/Pyjo/URL.py: ResourceWarning: unclosed <socket.socket ...>

    ``prove`` has no such option: its ``--merge`` puts the standard error into
    the TAP output, which shows it with ``-v`` only.

``--stderr-lines N``
    With ``--capture-stderr``, print at most N lines of the standard error of
    a test script, no limit by default: the first half of them and the last
    half, which ends with what the script said last, and between them a line
    that tells how many were left out. ::

        t/Pyjo/URL.py: [922554 lines left out]

``--count``, ``--no-count``, ``--nocount``
    Show the X/Y count of the tests of a test script while it runs or not,
    renewed once a second. By default it is shown when the output goes to a
    terminal, and never with ``-v``. With ``-j``, a line shows the number of
    the tests of all the test scripts, the seconds of the run and the count of
    each test script that runs. ::

        t/Pyjo/URL.py ........ 12/?
        ===(     158;3  12/?  40/40  3/? )======================================

    ``prove`` shows it on a terminal only, even with ``--count``.

``-c``, ``--color``, ``--no-color``, ``--nocolor``
    Color the output or not. By default it is colored when it goes to a
    terminal, unless ``NO_COLOR`` is set or ``TERM`` is ``dumb``: the result of
    a test script that passed and the summary of a run that passed are green,
    what failed is red, what was skipped and the ``TODO`` tests are yellow, and
    so is ``NOTESTS``. With ``--capture-stderr``, the standard error of a
    test script is red.

``--formatter NAME[=FILE]``
    Write the results as the formatter ``NAME`` to the file, or in the place
    of the usual output without one, which only one formatter can do. Can be
    repeated. The formatters are:

    ``console``
        The usual output, a line for each test script and the summary, which
        goes to the standard output unless another formatter writes there.
    ``junit``
        The JUnit XML of the results, which the reporters of CI systems read,
        as :func:`junit` makes it.
    ``markdown``
        The summary of the results in Markdown, as the one of a job of GitHub
        Actions, with a table of what failed and the diagnostics of each test
        script that did not pass, as :func:`markdown` makes it.
    ``Module.Name``
        What the function ``format`` of a module makes of the results, a
        formatter of another distribution, or of the project, which a
        directory of ``-I`` may have. The function takes the list of
        :class:`Result` and the seconds of the run, and returns a string. ::

            # MyApp/Formatter.py, for --formatter MyApp.Formatter
            def format(results, elapsed):
                return ''.join(f'{result.path} {result.time:.3f}\n' for result in results)

    The file has the whole of the results at once, as it is written to a
    temporary file next to it, which is renamed, so that whoever reads the
    file while the tests run again and again, as a collector of metrics, does
    not read a half of it. A file that is not a regular one, as a pipe, and one
    whose directory takes no other file, is written directly. The one of
    ``console`` is written while the tests run.

    The diagnostics of the failures come from the standard error of the test
    scripts, which ``--capture-stderr`` captures. ::

        $ python -m Pyjo.Prove --formatter junit -r t > report.xml
        $ python -m Pyjo.Prove --capture-stderr --formatter junit=report.xml \\
            --formatter "markdown=$GITHUB_STEP_SUMMARY" -r t

    ``prove`` takes the class of one formatter, which writes in the place of
    the usual output while the tests run, as ``TAP::Formatter::JUnit``.

Metrics
-------

A test script that runs again and again against a live service, in an
application that calls :func:`run_script_p` with a timer, is a check of
monitoring, whose results are metrics of :mod:`Pyjo.Metrics`, which
:func:`run`, :func:`run_script` and their non-blocking forms record to
:data:`Pyjo.Metrics.singleton`, or to the option ``metrics``, while an exporter
reads them, and :func:`record` records. They are gauges of the last run of each
script, with the attribute ``script``, its path, and ``test``, the name of the
test point, a subtest as one, whose time is the one of a step of a scenario. A
test point without a name has its number, and the ones after the first of the
same name have ``(2)``, ``(3)`` and so on after it. A test point that the last
run did not reach has no value.

``pyjo.prove.script.success``
    ``1`` for a script that passed, and ``0`` for one that did not. A script
    that was skipped as a whole has none, as it has checked nothing.

``pyjo.prove.script.error``
    ``1`` for a script that went wrong as a whole, as one that died, ran out of
    its time or had a bad plan, and ``0`` for the others, also for one whose
    tests failed only.

``pyjo.prove.script.skipped``
    ``1`` for a script that was skipped as a whole, and ``0`` otherwise.

``pyjo.prove.script.duration``
    The time that the script took, in seconds.

``pyjo.prove.script.last_run.timestamp``
    The time of the end of the last run, in seconds since the epoch, as a
    service that runs no scripts anymore has the values of the last one still.

``pyjo.prove.test.success``
    ``1`` for a test point that passed, and ``0`` for one that failed. One that
    was skipped, or a ``TODO`` test that failed, as expected, has none.

``pyjo.prove.test.skipped``
    ``1`` for a test point that was skipped, or a ``TODO`` test that failed, and
    ``0`` otherwise.

``pyjo.prove.test.duration``
    The time that the test point took, since the line before it, in seconds.

Environment
-----------

``PYJO_PROVE_OPTS``
    Options that go before the ones of the command line, which override them,
    split as a shell splits words, as the command of ``--exec`` is, where a
    backslash is kept on Windows, as in its paths. The test scripts do not
    get it, so that a test script that runs :mod:`Pyjo.Prove` itself runs it
    without them. ::

        $ PYJO_PROVE_OPTS='-l -j 4' python -m Pyjo.Prove -r t

    ``prove`` reads its options from ``.proverc`` instead.

``PYJO_HARNESS_ACTIVE``
    Set to ``1`` for the test scripts, as ``prove`` sets ``HARNESS_ACTIVE``,
    which tells :mod:`Pyjoyment.Commands` not to list the commands.

Functions
---------
"""

import Pyjo.IOLoop
import Pyjo.IOLoop.ChildProcess
import Pyjo.Metrics
import Pyjo.Promise
import Pyjo.Reactor.Poll

from Pyjo.Loader import load_class

import argparse
import collections
import contextlib
import fnmatch
import glob
import io
import operator
import os
import re
import shlex
import signal
import stat
import sys
import time
import tomllib
import weakref

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, TextIO, TypedDict, Unpack, cast


if TYPE_CHECKING:
    import Pyjo.DOM


__all__ = [
    'Point',
    'Result',
    'RunOptions',
    'ScriptOptions',
    'find_scripts',
    'finish',
    'junit',
    'main',
    'markdown',
    'parse',
    'record',
    'run',
    'run_p',
    'run_script',
    'run_script_p',
]


RE_VERSION = re.compile(r'TAP version (\d+)\s*$')
RE_PLAN = re.compile(r'1\.\.(\d+)\s*(?:#\s*(.*?))?\s*$')
RE_TEST = re.compile(
    r'(not )?ok\b\s*(\d+)?\s*(?:-\s*)?((?:\\.|[^#\\])*?)\s*(?:#\s*(skip|todo)\b\s*(.*?))?\s*$',
    re.IGNORECASE,
)
RE_BAIL_OUT = re.compile(r'Bail out!\s*(.*?)\s*$')
RE_SKIP = re.compile(r'skip\b\s*(.*)', re.IGNORECASE)
RE_METADATA = re.compile(r'(?m)^# /// (?P<type>[a-zA-Z0-9-]+)$\s(?P<content>(^#(| .*)$\s)+)^# ///$')
RE_FAILED = re.compile(r'#\s+Failed (?:\(TODO\) )?test\b')
RE_AT = re.compile(r'\bat (.+?) line (\d+)\.?$')
RE_ANSI = re.compile(r'\x1b\[[0-9;?]*[A-Za-z]')
RE_NOT_XML = re.compile(r'[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]')
RE_SPECIFIER = re.compile(r'\s*(~=|===|==|!=|<=|>=|<|>)\s*v?(\d+(?:\.\d+)*)(\.\*)?\s*')


@dataclass
class Point:
    """
    A test point of the TAP output of a test script, with the lines of its
    subtest and the diagnostics after it when it fails.
    """

    number: int
    name: str = ''
    ok: bool = True
    directive: str | None = None
    reason: str = ''
    time: float = 0.0
    diagnostics: list[str] = field(default_factory=lambda: [])

    @property
    def failed(self) -> bool:
        """::

            failed = point.failed

        True if the test point failed, and is not a ``TODO`` test.
        """
        return not self.ok and self.directive != 'todo'

    @property
    def skipped(self) -> bool:
        """::

            skipped = point.skipped

        True if the test point was skipped, or is a ``TODO`` test that failed,
        as expected.
        """
        return self.directive == 'skip' or (not self.ok and self.directive == 'todo')


@dataclass
class Result:
    """
    Result of a test script: what its TAP output says and how it exited.
    """

    path: str
    planned: int | None = None
    skip_all: str | None = None
    tests: int = 0
    failed: list[int] = field(default_factory=lambda: [])
    todo_passed: list[int] = field(default_factory=lambda: [])
    skipped: int = 0
    bail_out: str | None = None
    exit_status: int = 0
    timed_out: float | None = None
    errors: list[str] = field(default_factory=lambda: [])
    output: list[str] = field(default_factory=lambda: [])
    stderr: list[str] = field(default_factory=lambda: [])
    stderr_left_out: int = 0
    points: list[Point] = field(default_factory=lambda: [])
    time: float = 0.0
    pending: list[str] = field(default_factory=lambda: [])
    mark: float | None = None

    @property
    def passed(self) -> bool:
        """::

            ok = result.passed

        True if the test script passed.
        """
        return not self.failed and not self.errors and self.bail_out is None


def parse(result: Result, line: str, at: float | None = None) -> None:
    """::

        result = Result('t/test.py')
        for line in output.splitlines():
            parse(result, line)
        parse(result, line, at=time.monotonic())

    Parse a line of TAP output into the result, which came at the time ``at``,
    of :func:`time.monotonic`, for the time of its test point.
    """
    result.output.append(line)

    # The lines of a subtest, and its name, belong to the test point that follows them, and a comment to the one before
    # it, as the diagnostics of a failure come after it
    if not line or line[0].isspace() or line.startswith('# Subtest'):
        if line:
            result.pending.append(line)
        return
    if line.startswith('#'):
        if result.points and not result.points[-1].ok:
            result.points[-1].diagnostics.append(line)
        return

    if m := RE_TEST.match(line):
        not_ok, number, name, directive, reason = m.groups()
        result.tests += 1
        point = Point(
            result.tests,
            re.sub(r'\\(.)', r'\1', name or ''),
            not not_ok,
            (directive or '').lower() or None,
            reason or '',
        )
        if at is not None:
            point.time = max(at - (result.mark if result.mark is not None else at), 0.0)
            result.mark = at
        if not_ok:
            point.diagnostics = result.pending
        result.pending = []
        result.points.append(point)
        if number is not None and int(number) != result.tests:
            result.errors.append(f'Tests out of sequence.  Found ({number}) but expected ({result.tests})')
        directive = (directive or '').lower()
        if directive == 'skip':
            result.skipped += 1
        if not_ok and directive != 'todo':
            result.failed.append(result.tests)
        if not not_ok and directive == 'todo':
            result.todo_passed.append(result.tests)
        return

    if m := RE_PLAN.match(line):
        if result.planned is not None:
            result.errors.append('More than one plan found in TAP output')
            return
        result.planned = int(m.group(1))
        if result.planned == 0 and (skip := RE_SKIP.match(m.group(2) or '')):
            result.skip_all = skip.group(1)
        return

    if m := RE_BAIL_OUT.match(line):
        result.bail_out = m.group(1)
        return

    if RE_VERSION.match(line) and len(result.output) > 1:
        result.errors.append('TAP version must be the first line of the output')


def finish(result: Result) -> None:
    """::

        finish(result)

    Check the result once the test script has exited: the plan, the number of
    tests and the exit status. The diagnostics of the failures in the standard
    error that was captured, as :mod:`Pyjo.Test` and ``Test::More`` write them,
    go to the test points that failed, in their order, with the diagnostics of
    the subtest before each of them.
    """
    _diagnostics(result)
    if result.bail_out is not None:
        return
    if result.timed_out is not None:
        result.errors.append(f'Timed out after {result.timed_out:g} seconds')
        return
    if result.planned is None:
        result.errors.append('No plan found in TAP output')
    elif result.planned != result.tests:
        result.errors.append(f'Bad plan.  You planned {result.planned} tests but ran {result.tests}.')
    if result.exit_status:
        result.errors.append(f'Non-zero exit status: {result.exit_status}')


class ScriptOptions(TypedDict, total=False):
    """
    The options of :func:`run_script` and :func:`run_script_p`.
    """

    verbose: bool
    stream: bool
    timeout: float | None
    capture_stderr: bool
    stderr_lines: int | None
    color: bool
    progress: Callable[[Result], object] | None
    cwd: str | None
    metrics: Pyjo.Metrics.object | None


def run_script(path: str, command: Sequence[str], env: dict[str, str], **options: Unpack[ScriptOptions]) -> Result:
    """::

        result = run_script('t/test.py', [sys.executable], dict(os.environ))
        result = run_script('t/test.py', [sys.executable], dict(os.environ), timeout=60)
        result = run_script('t/test.py', [sys.executable], dict(os.environ), capture_stderr=True)
        result = run_script('t/test.py', [sys.executable], dict(os.environ), capture_stderr=True, stderr_lines=100)
        result = run_script('t/test.py', [sys.executable], dict(os.environ), progress=print)
        result = run_script('t/test.py', [sys.executable], dict(os.environ), cwd='project')
        result = run_script('t/test.py', [sys.executable], dict(os.environ), metrics=Pyjo.Metrics.new())

    Run a test script and parse its TAP output, and block until it has ended,
    in an event loop of its own, on :mod:`Pyjo.Reactor.Poll`, apart from the
    reactor of ``PYJO_REACTOR``, which the scripts get, so that a defect of
    the reactor that they test does not take the harness down with them. The
    standard error of the script goes to the standard error of this process,
    or with ``capture_stderr`` to the lines of :attr:`Result.stderr`, at most
    ``stderr_lines`` of them, the first half and the last half, with the
    number of the lines between them in :attr:`Result.stderr_left_out`. With
    ``verbose`` and ``stream``, the TAP output is printed as it comes, colored
    with ``color``. ``progress`` is called with the result when the script
    starts and after each of its tests. A script that runs longer than
    ``timeout`` seconds is killed, with the processes it started. A script
    whose ``requires-python`` the Python of the command does not satisfy is
    skipped without running. The script runs in the directory ``cwd``, the
    current one by default, which its path is relative to. The result is
    recorded to ``metrics``, :data:`Pyjo.Metrics.singleton` by default, as
    :func:`record` does.
    """
    loop = _loop()
    results: list[Result] = []
    _wait(run_script_p(path, command, env, ioloop=loop, **options).then(results.append), loop)
    return results[0]


def run_script_p(
    path: str,
    command: Sequence[str],
    env: dict[str, str],
    *,
    ioloop: Pyjo.IOLoop.object | None = None,
    **options: Unpack[ScriptOptions],
) -> Pyjo.Promise.object:
    """::

        promise = run_script_p('t/test.py', [sys.executable], dict(os.environ))
        loop = Pyjo.IOLoop.new()
        promise = run_script_p('t/test.py', [sys.executable], dict(os.environ), ioloop=loop)

    Same as :func:`run_script`, but non-blocking, in the event loop
    ``ioloop``, :data:`Pyjo.IOLoop.singleton` by default, with the scripts
    in processes of :mod:`Pyjo.IOLoop.ChildProcess`, and returns a
    :mod:`Pyjo.Promise` object, which is fulfilled with the :class:`Result`.
    ::

        # A test script in an application, on any reactor
        result = await run_script_p('t/scenario.py', [sys.executable], dict(os.environ), timeout=60)
    """
    promise = _script_p(path, command, env, ioloop or Pyjo.IOLoop.singleton, options)
    metrics = options.get('metrics') or Pyjo.Metrics.singleton
    if not metrics.recording:
        return promise

    def recorded(result: Result) -> Result:
        record([result], metrics)
        return result

    return promise.then(recorded)


def _script_p(
    path: str, command: Sequence[str], env: dict[str, str], loop: Pyjo.IOLoop.object, options: ScriptOptions
) -> Pyjo.Promise.object:
    promise = Pyjo.Promise.new()
    promise.ioloop = loop
    result = Result(path)
    try:
        cwd = options.get('cwd')
        requires = _requires_python(os.path.join(cwd, path) if cwd is not None else path)
    except ValueError as e:
        result.errors.append(f'Invalid script metadata: {e}')
        return promise.resolve(result)
    if requires is None:
        _spawn(promise, result, loop, command, env, options)
        return promise

    def check(version: tuple[int, ...] | None) -> None:
        try:
            unsatisfied = version is not None and not _satisfies(version, requires)
        except ValueError as e:
            result.errors.append(f'Invalid script metadata: {e}')
            promise.resolve(result)
            return
        if unsatisfied:
            result.planned = 0
            result.skip_all = f'requires Python {requires}'
            promise.resolve(result)
        else:
            _spawn(promise, result, loop, command, env, options)

    _python_p(command, loop).then(check).catch(promise.reject)
    return promise


# The test scripts that run, which an interrupted run kills
_CHILDREN: 'weakref.WeakSet[Pyjo.IOLoop.ChildProcess.object]' = weakref.WeakSet()


# The script leads a process group of its own, or on Windows a job, so that the processes it starts are killed with it,
# as ChildProcess runs a detached process; its standard input is the one of the harness, its output a pipe, and its error
# too when the harness captures it; a command that cannot start fails the script with the reason, and the run goes on
def _spawn(
    promise: Pyjo.Promise.object,
    result: Result,
    loop: Pyjo.IOLoop.object,
    command: Sequence[str],
    env: dict[str, str],
    options: ScriptOptions,
) -> None:
    verbose, stream, color = options.get('verbose', False), options.get('stream', False), options.get('color', False)
    progress, timeout = options.get('progress'), options.get('timeout')
    limit = options.get('stderr_lines')
    head = None if limit is None else _head(limit)
    tail = collections.deque[str](maxlen=None if limit is None else limit // 2)
    out, err = bytearray(), bytearray()
    timers: list[str] = []

    def line(raw: bytes) -> None:
        text = raw.decode('utf-8', 'replace').rstrip('\r\n')
        tests = result.tests
        parse(result, text, at=time.monotonic())
        if progress is not None and result.tests != tests:
            progress(result)
        if verbose and stream:
            print(_tap_line(text, color), flush=True)

    # The first half of the lines of the standard error, and the last half in a queue that leaves out the lines before
    def error_line(raw: bytes) -> None:
        text = raw.decode('utf-8', 'replace').rstrip('\r\n')
        if head is None or len(result.stderr) < head:
            result.stderr.append(text)
            return
        if len(tail) == tail.maxlen:
            result.stderr_left_out += 1
        tail.append(text)

    def lines(buffer: bytearray, chunk: bytes, cb: Callable[[bytes], None]) -> None:
        buffer.extend(chunk)
        while (end := buffer.find(b'\n')) >= 0:
            raw = bytes(buffer[: end + 1])
            del buffer[: end + 1]
            cb(raw)

    def output(stream: Any, chunk: bytes) -> None:
        lines(out, chunk, line)

    def errors(stream: Any, chunk: bytes) -> None:
        lines(err, chunk, error_line)

    def failed(child: Any, e: BaseException) -> None:
        result.errors.append(f"Can't run {command[0]}: {getattr(e, 'strerror', None) or e}")
        promise.resolve(result)

    # A process that the script started may keep its output or its error open after it exits
    def exited(child: Any, code: int | None, signal: int | None) -> None:
        result.exit_status = code if code is not None else -(signal or 0)
        timers.append(loop.timer(5, held))

    def held(loop: Any) -> None:
        for stream in (child.stdout, child.stderr):
            if stream is not None:
                stream.close()

    def closed(child: Any, code: int | None, signal: int | None) -> None:
        _CHILDREN.discard(child)
        for timer in timers:
            loop.remove(timer)
        if out:
            line(bytes(out))
        if err:
            error_line(bytes(err))
        result.stderr.extend(tail)
        result.time = time.monotonic() - started
        finish(result)
        promise.resolve(result)

    def timed_out(loop: Any) -> None:
        result.timed_out = timeout
        _kill(child)

    child = Pyjo.IOLoop.ChildProcess.new(ioloop=loop)
    child.on('error', failed)
    child.on('exit', exited)
    child.on('close', closed)
    stderr = 'pipe' if options.get('capture_stderr') else 'inherit'
    child.spawn(
        [*command, result.path],
        cwd=options.get('cwd'),
        env=env,
        detached=True,
        stdio=['inherit', 'pipe', stderr],
    )
    started = result.mark = time.monotonic()
    if child.stdout is None:
        return
    _CHILDREN.add(child)
    child.stdout.on('read', output)
    if child.stderr is not None:
        child.stderr.on('read', errors)
    if progress is not None:
        progress(result)
    if timeout is not None:
        timers.append(loop.timer(timeout, timed_out))


# The event loop of the harness, on a reactor of its own
def _loop() -> Pyjo.IOLoop.object:
    return Pyjo.IOLoop.new(reactor=Pyjo.Reactor.Poll.new())


# The event loop until the promise settles, which kills the test scripts of the loop that run when Ctrl-C interrupts it,
# with the processes they started, and waits for them, so that they do not outlive the harness
def _wait(promise: Pyjo.Promise.object, loop: Pyjo.IOLoop.object) -> None:
    errors: list[Any] = []
    try:
        promise.catch(errors.append).wait()
    except KeyboardInterrupt:
        _stop(loop)
        raise
    if errors:
        raise errors[0] if isinstance(errors[0], BaseException) else RuntimeError(errors[0])


def _stop(loop: Pyjo.IOLoop.object) -> None:
    children = [child for child in _CHILDREN if child.ioloop is loop]
    for child in children:
        _kill(child)
    deadline = time.monotonic() + 5
    while any(child in _CHILDREN for child in children) and time.monotonic() < deadline:
        loop.one_tick()


# The process group of a script, or its job on Windows, which has no SIGKILL
def _kill(child: Pyjo.IOLoop.ChildProcess.object) -> None:
    if sys.platform == 'win32':
        child.kill()
    else:
        child.kill(signal.SIGKILL)


def find_scripts(
    paths: Sequence[str], ext: str, recurse: bool, ignore: Sequence[str] = (), ignore_glob: Sequence[str] = ()
) -> list[str]:
    """::

        scripts = find_scripts(['t'], '.py', recurse=True)
        scripts = find_scripts(['t'], '.py', recurse=True, ignore=['t/lib'])
        scripts = find_scripts(['t'], '.py', recurse=True, ignore_glob=['*_helper.py'])

    Expand directories into the test scripts in them, sorted by name. The
    names of the scripts found in a directory have ``/`` between their
    levels on every system, as ``prove`` gives them. The files and the
    directories of ``ignore``, and the ones that a pattern of ``ignore_glob``
    matches, are left out of a directory, but a path of ``paths`` is not.
    """
    left_out = {os.path.abspath(path) for path in ignore}
    # From the current directory, whose own name is no pattern
    cwd = glob.escape(os.getcwd())
    patterns = [os.path.normpath(os.path.join(cwd, pattern)) for pattern in ignore_glob]

    def ignored(path: str) -> bool:
        return path in left_out or any(fnmatch.fnmatch(path, pattern) for pattern in patterns)

    scripts: list[str] = []
    for path in paths:
        if not os.path.isdir(path):
            scripts.append(path)
            continue
        found: list[str] = []
        for root, dirs, files in os.walk(path):
            # Not in prove: what --ignore and --ignore-glob leave out, with the directory itself, whose subdirectories
            # are not read
            if left_out or patterns:
                here = os.path.abspath(root)
                if root != path and ignored(here):
                    dirs.clear()
                    continue
                files = [f for f in files if not ignored(os.path.join(here, f))]
            dirs.sort()
            # The names with /, as prove gives them on every system
            found.extend(os.path.join(root, f).replace(os.sep, '/') for f in files if f.endswith(ext))
            if not recurse:
                break
        scripts.extend(sorted(found))
    return scripts


class RunOptions(TypedDict, total=False):
    """
    The options of :func:`run` and :func:`run_p`.
    """

    jobs: int
    verbose: bool
    timeout: float | None
    capture_stderr: bool
    stderr_lines: int | None
    color: bool | None
    count: bool | None
    console: bool
    skip: Mapping[str, str] | None
    metrics: Pyjo.Metrics.object | None


def run(
    scripts: Sequence[str],
    command: Sequence[str] | None = None,
    env: dict[str, str] | None = None,
    *,
    trap: bool = False,
    **options: Unpack[RunOptions],
) -> list[Result]:
    """::

        results = run(['t/a.py', 't/b.py'], jobs=2)
        results = run(['t/a.py', 't/b.py'], jobs=0)
        results = run(['t/a.py', 't/b.py'], timeout=60, trap=True)
        results = run(['t/a.py', 't/b.py'], jobs=2, capture_stderr=True)
        results = run(['t/a.py', 't/b.py'], jobs=2, capture_stderr=True, stderr_lines=1000)
        results = run(['t/a.py', 't/b.py'], color=False)
        results = run(['t/a.py', 't/b.py'], count=False)
        results = run(['t/a.py', 't/b.py'], console=False)
        results = run(['t/a.py', 't/b.py'], skip={'t/b.py': 'not now'})
        results = run(['t/a.py', 't/b.py'], metrics=Pyjo.Metrics.new())

    Run the test scripts, up to ``jobs`` of them at the same time, or with
    ``0`` as many as the processors that the process may use, print a line
    for each of them and a summary, and return the results in the order of
    the scripts, in an event loop of its own, as :func:`run_script` does.
    Ctrl-C kills the test scripts that run, with the processes they started,
    and with ``trap`` prints the summary and returns the results of the test
    scripts that have finished, or raises :exc:`KeyboardInterrupt` without.
    The output is colored with ``color``, and the tests of the test scripts
    are counted while they run with ``count``, both by default when the output
    goes to a terminal, the count without ``verbose`` only. Without
    ``console``, nothing goes to the standard output, as when another
    formatter writes there, and the standard error that was captured still
    goes to the standard error. A test script of ``skip`` is skipped without
    running, with the reason of its path, as :func:`main` skips the ones of
    ``--skip-file``, ``--skip-pattern`` and ``--skip-list``. The results are
    recorded to ``metrics``, :data:`Pyjo.Metrics.singleton` by default, as
    :func:`record` does.
    """
    loop = _loop()
    harness = _Harness(scripts, command, env, loop, options)
    try:
        _wait(harness.start(), loop)
    except KeyboardInterrupt:
        if not trap:
            raise
        harness.interrupt()
    return harness.done()


def run_p(
    scripts: Sequence[str],
    command: Sequence[str] | None = None,
    env: dict[str, str] | None = None,
    *,
    ioloop: Pyjo.IOLoop.object | None = None,
    **options: Unpack[RunOptions],
) -> Pyjo.Promise.object:
    """::

        promise = run_p(['t/a.py', 't/b.py'], jobs=2)
        loop = Pyjo.IOLoop.new()
        promise = run_p(['t/a.py', 't/b.py'], jobs=2, ioloop=loop)

    Same as :func:`run`, but non-blocking, in the event loop ``ioloop``,
    :data:`Pyjo.IOLoop.singleton` by default, and returns a
    :mod:`Pyjo.Promise` object, which is fulfilled with the results. ::

        # The test scripts in an application, on any reactor
        results = await run_p(['t/a.py', 't/b.py'], jobs=2, console=False)
    """
    return _Harness(scripts, command, env, ioloop or Pyjo.IOLoop.singleton, options).start()


# The run of the test scripts, up to the number of jobs at a time, with the line of each and the summary
class _Harness:
    def __init__(
        self,
        scripts: Sequence[str],
        command: Sequence[str] | None,
        env: dict[str, str] | None,
        loop: Pyjo.IOLoop.object,
        options: RunOptions,
    ) -> None:
        self.scripts = list(scripts)
        self.command = list(command or [sys.executable])
        env = dict(os.environ if env is None else env)
        self.loop = loop
        self.verbose = options.get('verbose', False)
        self.timeout = options.get('timeout')
        self.capture_stderr = options.get('capture_stderr', False)
        self.stderr_lines = options.get('stderr_lines')
        self.console = options.get('console', True)
        self.skip = options.get('skip') or {}
        self.metrics = options.get('metrics') or Pyjo.Metrics.singleton
        # Not in prove: no number of jobs, which is as many as the processors that the process may use
        jobs = options.get('jobs', 1)
        self.jobs = _cpu_count() if jobs == 0 else jobs
        # Not in prove: PYJO_HARNESS_ACTIVE and PYJO_HARNESS_IS_VERBOSE, where prove sets HARNESS_ACTIVE and
        # HARNESS_IS_VERBOSE
        env['PYJO_HARNESS_ACTIVE'] = '1'
        if self.verbose:
            env['PYJO_HARNESS_IS_VERBOSE'] = '1'
        self.env = env
        self.width = max((len(s) for s in self.scripts), default=0) + 3
        color, count = options.get('color'), options.get('count')
        self.out_color = _color_default(sys.stdout) if color is None else color
        self.err_color = _color_default(sys.stderr) if color is None else color
        self.counter = (
            _Count(self.width, self.jobs > 1, self.out_color)
            if self.console and not self.verbose and (_tty(sys.stdout) if count is None else count)
            else None
        )
        self.finished: dict[int, Result] = {}
        self.queue = list(enumerate(self.scripts))
        self.running = 0
        self.bailed_out = False
        self.interrupted = False
        self.started = time.monotonic()
        self.promise = Pyjo.Promise.new()
        self.promise.ioloop = loop

    def start(self) -> Pyjo.Promise.object:
        self.started = time.monotonic()
        self._next()
        return self.promise

    # The results of the test scripts that have finished, after the summary
    def done(self) -> list[Result]:
        return [self.finished[i] for i in sorted(self.finished)]

    # Ctrl-C, after which the test scripts that ran are killed, as _wait does
    def interrupt(self) -> None:
        self.interrupted = True
        if self.counter is not None:
            self.counter.clear()
        if self.console:
            print(flush=True)
            _summary(self.done(), time.monotonic() - self.started, True, color=self.out_color, err_color=self.err_color)

    def _next(self) -> None:
        while self.queue and self.running < max(self.jobs, 1) and not self.bailed_out:
            i, path = self.queue.pop(0)
            self.running += 1
            self._one(i, path)
        if not self.running and (not self.queue or self.bailed_out):
            done = self.done()
            if self.console:
                elapsed = time.monotonic() - self.started
                _summary(done, elapsed, color=self.out_color, err_color=self.err_color)
            self.promise.resolve(done)

    def _one(self, i: int, path: str) -> None:
        stream = self.jobs <= 1
        if stream and self.verbose and self.console:
            print(f'{path} ..', flush=True)

        def finished(result: Result) -> None:
            self._finished(i, path, result)

        # Not in prove: a script skipped without running, as one whose plan skips it
        if path in self.skip:
            result = Result(path, planned=0, skip_all=self.skip[path])
            record([result], self.metrics)
            self.loop.next_tick(lambda loop: self._finished(i, path, result))
            return
        run_script_p(
            path,
            self.command,
            self.env,
            ioloop=self.loop,
            verbose=self.verbose and self.console,
            stream=stream,
            timeout=self.timeout,
            capture_stderr=self.capture_stderr,
            stderr_lines=self.stderr_lines,
            color=self.out_color,
            progress=self.counter.update if self.counter is not None else None,
            metrics=self.metrics,
        ).then(finished).catch(self.promise.reject)

    def _finished(self, i: int, path: str, result: Result) -> None:
        if self.interrupted:
            return
        stream = self.jobs <= 1
        if self.counter is not None:
            self.counter.finish(result)
        if self.verbose and not stream and self.console:
            print(f'{path} ..', *(_tap_line(line, self.out_color) for line in result.output), sep='\n', flush=True)
        if self.console:
            print(_status_line(result, self.width, self.out_color), flush=True)
        lines = [f'{path}: {line}' for line in result.stderr]
        if result.stderr_left_out:
            lines.insert(_head(self.stderr_lines or 0), f'{path}: [{result.stderr_left_out} lines left out]')
        for line in lines:
            print(_paint(line, 'red', self.err_color), file=sys.stderr, flush=True)
        if self.counter is not None:
            self.counter.show(refresh=True)
        if result.bail_out is not None:
            self.bailed_out = True
        self.finished[i] = result
        self.running -= 1
        self._next()


def record(results: Sequence[Result], metrics: Pyjo.Metrics.object | None = None) -> None:
    """::

        record(results)
        record(results, Pyjo.Metrics.new())

    Record the results of test scripts to :mod:`Pyjo.Metrics`,
    :data:`Pyjo.Metrics.singleton` by default, as the gauges of the section
    Metrics, in the place of the ones of the last run of each script, unless
    nothing reads the metrics. ::

        # The metrics of a run in the text format of Prometheus, of a formatter
        def format(results, elapsed):
            metrics = Pyjo.Metrics.new().add_reader(prometheus := Pyjo.Prometheus.new())
            record(results, metrics)
            return prometheus.render()
    """
    metrics = metrics or Pyjo.Metrics.singleton
    if not metrics.recording:
        return
    if (runs := _RUNS.get(metrics)) is None:
        runs = _RUNS[metrics] = _Runs(metrics)
    now = time.time()
    for result in results:
        runs.scripts[result.path] = _values(result, now)


# The values of the last run of each script, by the metric, with the test points of the ones that have them
type _Values = dict[str, list[tuple[str | None, int | float]]]

_GAUGES = {
    'script.success': ('', 'Whether the last run of the test script passed.'),
    'script.error': ('', 'Whether the last run of the test script went wrong as a whole.'),
    'script.skipped': ('', 'Whether the last run of the test script was skipped.'),
    'script.duration': ('s', 'Duration of the last run of the test script.'),
    'script.last_run.timestamp': ('s', 'Time of the end of the last run of the test script since the epoch.'),
    'test.success': ('', 'Whether the test point passed in the last run.'),
    'test.skipped': ('', 'Whether the test point was skipped in the last run.'),
    'test.duration': ('s', 'Duration of the test point in the last run.'),
}


# The gauges are observable, whose callbacks give the values of the last run only, where a gauge that is set would keep
# the value of a test point that the last run did not reach
class _Runs:
    def __init__(self, metrics: Pyjo.Metrics.object) -> None:
        self.scripts: dict[str, _Values] = {}
        meter = metrics.meter('Pyjo.Prove')
        for name, (unit, description) in _GAUGES.items():
            meter.create_observable_gauge(f'pyjo.prove.{name}', [self._callback(name)], unit, description)

    def _callback(self, name: str) -> Callable[[Pyjo.Metrics.CallbackOptions], list[Pyjo.Metrics.Observation]]:
        def observe(options: Pyjo.Metrics.CallbackOptions) -> list[Pyjo.Metrics.Observation]:
            return [
                Pyjo.Metrics.Observation(
                    value, {'script': script} if test is None else {'script': script, 'test': test}
                )
                for script, values in list(self.scripts.items())
                for test, value in values.get(name, ())
            ]

        return observe


_RUNS: 'weakref.WeakKeyDictionary[Pyjo.Metrics.object, _Runs]' = weakref.WeakKeyDictionary()


def _values(result: Result, now: float) -> _Values:
    skipped = result.skip_all is not None and result.passed
    values: _Values = {
        'script.error': [(None, int(bool(_problems(result))))],
        'script.skipped': [(None, int(skipped))],
        'script.duration': [(None, result.time)],
        'script.last_run.timestamp': [(None, now)],
        'test.success': [],
        'test.skipped': [],
        'test.duration': [],
    }
    if not skipped:
        values['script.success'] = [(None, int(result.passed))]
    seen: set[str] = set()
    for point in result.points:
        name = base = point.name or str(point.number)
        # A series of its own for each test point of the same name, also when another one is named so already
        number = 1
        while name in seen:
            number += 1
            name = f'{base} ({number})'
        seen.add(name)
        if not point.skipped:
            values['test.success'].append((name, int(not point.failed)))
        values['test.skipped'].append((name, int(point.skipped)))
        values['test.duration'].append((name, point.time))
    return values


def junit(results: Sequence[Result]) -> 'Pyjo.DOM.object':
    """::

        report = junit(results)
        Path('report.xml').write_text(str(report))

    The JUnit XML of the results, as the reporters of CI systems read it, as a
    :mod:`Pyjo.DOM` object: a ``testsuite`` for each test script, with a
    ``testcase`` for each of its test points, whose ``failure`` has the
    diagnostics of a test point that failed, the lines of its subtest and the
    comments after it, and whose ``skipped`` has the reason of a test point
    that was skipped, or is a ``TODO`` test that failed. A ``testcase`` named
    after the script stands for what the script did wrong as a whole, as an
    ``error``, as dying, a bad plan or a timeout, or for all its tests that it
    skipped. A test case has the ``line`` of the first ``at FILE line N`` of
    its diagnostics, which :mod:`Pyjo.Test` writes, where the reporters
    annotate the failure. The TAP output of a script that did not pass, and
    the standard error that was captured, are its ``system-out`` and
    ``system-err``.
    """
    import Pyjo.DOM

    report = Pyjo.DOM.new('<?xml version="1.0" encoding="UTF-8"?>\n<testsuites/>')
    root = report.at('testsuites')
    assert root is not None
    totals: collections.Counter[str] = collections.Counter()
    for result in results:
        counts: collections.Counter[str] = collections.Counter()
        cases: list[Pyjo.DOM.object] = []
        for point in result.points:
            name = _point_name(point)
            case = report.new_tag(
                'testcase', classname=result.path, name=_xml(name), file=result.path, time=f'{point.time:.3f}'
            )
            if point.failed:
                counts['failures'] += 1
                _junit_line(case, point.diagnostics)
                _junit_child(case, 'failure', '\n'.join(point.diagnostics), message=f'not ok {name}', type='TAP')
            elif point.skipped:
                counts['skipped'] += 1
                reason = point.reason or ('TODO' if point.directive == 'todo' else 'skipped')
                _junit_child(case, 'skipped', None, message=reason)
            cases.append(case)
        problems = _problems(result)
        if problems or result.skip_all is not None:
            case = report.new_tag('testcase', classname=result.path, name=result.path, file=result.path, time='0.000')
            if problems:
                counts['errors'] += 1
                _junit_child(case, 'error', '\n'.join([*problems, *result.pending]), message=problems[0], type='TAP')
            else:
                counts['skipped'] += 1
                _junit_child(case, 'skipped', None, message=result.skip_all or 'skipped')
            cases.append(case)
        suite = report.new_tag(
            'testsuite',
            name=result.path,
            tests=str(len(cases)),
            failures=str(counts['failures']),
            errors=str(counts['errors']),
            skipped=str(counts['skipped']),
            time=f'{result.time:.3f}',
            file=result.path,
        )
        tag = suite.at('testsuite')
        assert tag is not None
        for case in cases:
            tag.append_content(case)
        if not result.passed:
            _junit_child(suite, 'system-out', '\n'.join(result.output))
        if result.stderr:
            stderr = list(result.stderr)
            if result.stderr_left_out:
                stderr.insert(_head(len(stderr)), f'[{result.stderr_left_out} lines left out]')
            _junit_child(suite, 'system-err', '\n'.join(stderr))
        root.append_content(suite).append_content('\n')
        totals.update(counts, tests=len(cases))
    root.attr(
        name='Pyjo.Prove',
        tests=str(totals['tests']),
        failures=str(totals['failures']),
        errors=str(totals['errors']),
        skipped=str(totals['skipped']),
        time=f'{sum(result.time for result in results):.3f}',
    )
    return report


def markdown(results: Sequence[Result], elapsed: float, title: str = 'Pyjo.Prove') -> str:
    """::

        summary = markdown(results, 37.2)
        summary = markdown(results, 37.2, title='Tests of Pyjo')

    The summary of the results in Markdown, as GitHub Actions shows it as the
    summary of a job: the numbers of the files and of the tests that passed,
    were skipped and failed, as the test cases of :func:`junit` count them,
    with a test script that skipped all its tests or failed as a whole as one
    of them, the time, and the result, ``PASS``,
    ``FAIL`` or ``NOTESTS``, with a table of what failed, and the diagnostics
    and the standard error of each test script that did not pass, folded.
    """
    points = [point for result in results for point in result.points]
    failed = [result for result in results if not result.passed]
    failures = sum(point.failed for point in points) + sum(bool(_problems(result)) for result in results)
    skipped = sum(point.skipped for point in points) + sum(r.skip_all is not None for r in results)
    passed = sum(not point.failed and not point.skipped for point in points)
    status = 'FAIL' if failed else 'PASS' if points else 'NOTESTS'
    lines = [
        f'### {title}',
        '',
        '| Files | Tests | Passed ✅ | Skipped ⚠️ | Failed ❌ | Time ⏱️ |',
        '| ---: | ---: | ---: | ---: | ---: | ---: |',
        f'| {len(results)} | {passed + skipped + failures} | {passed} | {skipped} | {failures} | {elapsed:.0f}s |',
        '',
        f'Result: **{status}**',
    ]
    if failed:
        lines += ['', '| Test | Result |', '| :--- | :--- |']
        for result in failed:
            path = _cell(result.path)
            lines += [f'| {path} {_cell(_point_name(point))} | ❌ failed |' for point in result.points if point.failed]
            lines += [f'| {path} | ❌ {_cell(problem)} |' for problem in _problems(result)]
        for result in failed:
            # The diagnostics of the failures, and the standard error but them, as warnings and tracebacks
            details = [line for point in result.points if point.failed for line in point.diagnostics]
            details += [*result.pending, *(line for line in result.stderr if not line.lstrip().startswith('#'))]
            details = [RE_ANSI.sub('', line) for line in details]
            if len(details) > _DETAILS:
                details[_DETAILS // 2 : -_DETAILS // 2] = [f'[{len(details) - _DETAILS} lines left out]']
            if details:
                fence = '`' * max([4, *(len(m) + 1 for m in re.findall(r'`{3,}', '\n'.join(details)))])
                lines += ['', f'<details><summary>{_html(result.path)}</summary>', '', f'{fence}text', *details]
                lines += [fence, '', '</details>']
    return '\n'.join(lines) + '\n'


def main(argv: Sequence[str] | None = None) -> int:
    """::

        sys.exit(main(['-r', 't']))

    Command line interface: parse the options, after the ones of
    ``PYJO_PROVE_OPTS``, run the test scripts and return the exit status.
    """
    parser = argparse.ArgumentParser(prog='pyjo-prove', description='Run test scripts which print TAP.')
    parser.add_argument('-r', '--recurse', action='store_true', help='run the test scripts in subdirectories too')
    parser.add_argument('-j', '--jobs', type=int, default=1, metavar='N', help='run up to N test scripts at once')
    parser.add_argument('-v', '--verbose', action='store_true', help='print the TAP output of each test script')
    parser.add_argument(
        '-I', '--include', action='append', default=[], metavar='DIR', help='add the directory to PYTHONPATH'
    )
    # Unlike prove: the current directory, where the modules of a project of Python are, as prove adds lib
    parser.add_argument(
        '-l', '--lib', dest='include', action='append_const', const='.', help='add the current directory to PYTHONPATH'
    )
    parser.add_argument('--ext', default='.py', help='extension of the test scripts, .py by default')
    parser.add_argument('--exec', dest='command', metavar='CMD', help='command that runs a test script')
    # Not in prove: what is no test script, as --ignore and --ignore-glob of pytest
    parser.add_argument(
        '--ignore',
        action='append',
        default=[],
        metavar='PATH',
        help='leave the file or the directory out of the test scripts found in a directory',
    )
    parser.add_argument(
        '--ignore-glob',
        action='append',
        default=[],
        metavar='PATTERN',
        help='leave out the files and the directories whose path the pattern of a shell matches',
    )
    # Not in prove: the test scripts that a run skips without running them
    parser.add_argument(
        '--skip-file', action='append', default=[], metavar='FILE', help='skip the test script without running it'
    )
    parser.add_argument(
        '--skip-pattern',
        action='append',
        default=[],
        type=_pattern,
        metavar='PATTERN',
        help='skip the test scripts whose path the regular expression matches',
    )
    parser.add_argument(
        '--skip-list', action='append', default=[], metavar='FILE', help='skip the test scripts of the file'
    )
    parser.add_argument(
        '--timeout', type=float, metavar='SECONDS', help='the most time a test script may run, no limit by default'
    )
    parser.add_argument('--trap', action='store_true', help='print the summary when Ctrl-C interrupts the run')
    # Not in prove: --capture-stderr, as --merge of prove shows the standard error with -v only, among the TAP output
    parser.add_argument(
        '--capture-stderr', action='store_true', help='print the standard error of a test script after its result'
    )
    # Not in prove: --stderr-lines, for --capture-stderr
    parser.add_argument(
        '--stderr-lines',
        type=_lines,
        metavar='N',
        help='print at most N lines of the standard error of a test script with --capture-stderr',
    )
    parser.add_argument(
        '--count', action='store_const', const=True, help='show the X/Y count of the tests, by default on a terminal'
    )
    parser.add_argument(
        '--no-count', '--nocount', dest='count', action='store_const', const=False, help='do not show the count'
    )
    parser.add_argument(
        '-c', '--color', action='store_const', const=True, help='color the output, by default on a terminal'
    )
    # Both forms, which Getopt::Long of prove accepts for its --nocolor
    parser.add_argument('--no-color', '--nocolor', dest='color', action='store_const', const=False, help='do not color')
    # Unlike prove: a formatter writes to a file too, so that there are several, as the one of --formatter of prove,
    # which is a class, writes in the place of the output
    parser.add_argument(
        '--formatter',
        action='append',
        default=[],
        metavar='NAME[=FILE]',
        help='write the results as console, junit, markdown or the module NAME, to FILE or in the place of the output',
    )
    parser.add_argument('paths', nargs='*', default=['t'], help='test scripts and directories, t by default')
    # Not in prove: PYJO_PROVE_OPTS, where prove reads .proverc
    try:
        opts = _split(os.environ.get('PYJO_PROVE_OPTS', ''))
    except ValueError as e:
        parser.error(f'PYJO_PROVE_OPTS: {e}')
    args = parser.parse_args([*opts, *(sys.argv[1:] if argv is None else argv)])
    formatters: list[tuple[str, str | None]] = []
    formats: dict[str, Callable[[Sequence[Result], float], str]] = {
        'junit': lambda results, elapsed: f'{junit(results)}\n',
        'markdown': markdown,
    }
    for value in args.formatter:
        name, _, file = value.partition('=')
        if name != 'console' and name not in formats:
            formats[name] = _formatter(parser, name, args.include)
        formatters.append((name, file or None))
    names, files = [name for name, _ in formatters], [file for _, file in formatters]
    if files.count(None) > 1:
        parser.error('--formatter: one formatter writes in the place of the output, not more')
    # The console in the place of the output, unless another formatter writes there
    if None not in files and 'console' not in names:
        formatters.insert(0, ('console', None))

    ext = args.ext if args.ext.startswith('.') else f'.{args.ext}'
    for path in args.ignore:
        if not os.path.exists(path):
            print(f'{parser.prog}: --ignore {path}: no such file or directory', file=sys.stderr)
    scripts = find_scripts(args.paths, ext, args.recurse, args.ignore, args.ignore_glob)
    if not scripts:
        print('No tests found.', file=sys.stderr)
        return 1
    skip = _skip(parser, scripts, args.skip_file, args.skip_pattern, args.skip_list)

    # A test script that runs the harness does not get the options of this one, as prove leaves out HARNESS_OPTIONS
    env = {name: value for name, value in os.environ.items() if name != 'PYJO_PROVE_OPTS'}
    if args.include:
        env['PYTHONPATH'] = os.pathsep.join([*args.include, *filter(None, [env.get('PYTHONPATH')])])

    command = _split(args.command) if args.command else [sys.executable]
    console = [file for name, file in formatters if name == 'console']
    started = time.monotonic()
    with contextlib.ExitStack() as stack:
        if console and console[0] is not None:
            stack.enter_context(contextlib.redirect_stdout(stack.enter_context(_open(console[0]))))
        try:
            results = run(
                scripts,
                command,
                env,
                jobs=args.jobs,
                verbose=args.verbose,
                timeout=args.timeout,
                trap=args.trap,
                capture_stderr=args.capture_stderr,
                stderr_lines=args.stderr_lines,
                color=args.color,
                count=args.count,
                console=bool(console),
                skip=skip,
            )
        except KeyboardInterrupt:
            # Die of the signal, as a process that does not handle it does, without a traceback
            signal.signal(signal.SIGINT, signal.SIG_DFL)
            os.kill(os.getpid(), signal.SIGINT)
            raise
    elapsed = time.monotonic() - started
    for name, file in formatters:
        if name == 'console':
            continue
        report = formats[name](results, elapsed)
        if file is None:
            # In UTF-8, as the file of a formatter and as the JUnit XML declares, not in the encoding of the locale, as
            # cp1252 of Windows before Python 3.15, which has no marks of the summary in Markdown
            stdout: TextIO = sys.stdout
            if isinstance(stdout, io.TextIOWrapper):
                stdout.reconfigure(encoding='utf-8')
            stdout.write(report)
            stdout.flush()
        else:
            _write(file, report)
    return 0 if len(results) == len(scripts) and all(r.passed for r in results) else 1


# The formatters of --formatter, the console, which writes the usual output, first
_FORMATTERS = ('console', 'junit', 'markdown')


# The function format of a module, loaded before the tests run, so that a mistake does not cost a run
def _formatter(
    parser: argparse.ArgumentParser, name: str, include: Sequence[str]
) -> Callable[[Sequence[Result], float], str]:
    if '.' not in name:
        parser.error(f'--formatter: unknown formatter {name!r}, one of {", ".join(_FORMATTERS)}, or a module')
    sys.path[:0] = [path for path in include if path not in sys.path]
    if e := load_class(name):
        parser.error(f'--formatter: {f"cannot load {name}: {e}" if isinstance(e, Exception) else f"no module {name}"}')
    if not callable(cb := getattr(sys.modules[name], 'format', None)):
        parser.error(f'--formatter: the module {name} has no function format')
    return cast(Callable[[Sequence[Result], float], str], cb)


# The file of a formatter, whose lines end with LF on every system, where the text mode of Windows writes CRLF
def _open(path: str, mode: str = 'w') -> TextIO:
    return cast(TextIO, open(path, mode, encoding='utf-8', newline='\n'))


# The whole file at once, with a rename, for whoever reads it at any moment, as the textfile collector of node_exporter,
# with the mode that the file has or that a new one gets, which a file of tempfile, only for its owner, would not have.
# A pipe or a terminal is no file to replace, and neither is a file mounted into a container on its own, or one in a
# directory that is not writable
def _write(path: str, text: str) -> None:
    target = os.path.realpath(path)
    if not os.path.exists(target) or os.path.isfile(target):
        # The name of a new file, which does not end with the extension that a collector looks for
        temporary = f'{target}.{os.getpid()}.tmp'
        try:
            with _open(temporary, 'x') as output:
                output.write(text)
            with contextlib.suppress(FileNotFoundError):
                os.chmod(temporary, stat.S_IMODE(os.stat(target).st_mode))
            os.replace(temporary, target)
            return
        except OSError:
            with contextlib.suppress(OSError):
                os.unlink(temporary)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(temporary)
            raise
    with _open(path) as output:
        output.write(text)


# The version of the Python that a command runs, asked once for a command other than this Python, and kept once it is
# known, so that the scripts that ask at the same time ask it each, rather than getting no version
_PYTHONS: dict[tuple[str, ...], tuple[int, ...] | None] = {}

_OPERATORS: dict[str, Callable[[tuple[int, ...], tuple[int, ...]], bool]] = {
    '===': operator.eq,
    '==': operator.eq,
    '!=': operator.ne,
    '<=': operator.le,
    '>=': operator.ge,
    '<': operator.lt,
    '>': operator.gt,
}


def _python_p(command: Sequence[str], loop: Pyjo.IOLoop.object) -> Pyjo.Promise.object:
    key = tuple(command)
    promise = Pyjo.Promise.new()
    promise.ioloop = loop
    if key not in _PYTHONS and list(command) == [sys.executable]:
        _PYTHONS[key] = tuple(sys.version_info[:3])
    if key in _PYTHONS:
        return promise.resolve(_PYTHONS[key])
    out = bytearray()

    def closed(child: Any, code: int | None, signal: int | None) -> None:
        version = None
        try:
            if code == 0 and len(numbers := tuple(int(n) for n in out.split())) == 3:
                version = numbers
        except ValueError:
            pass
        _PYTHONS[key] = version
        promise.resolve(version)

    def failed(child: Any, e: BaseException) -> None:
        _PYTHONS[key] = None
        promise.resolve(None)

    def read(stream: Any, chunk: bytes) -> None:
        out.extend(chunk)

    child = Pyjo.IOLoop.ChildProcess.new(ioloop=loop)
    child.on('close', closed)
    child.on('error', failed)
    child.spawn([*command, '-c', 'import sys; print(*sys.version_info[:3])'], stdio=['ignore', 'pipe', 'ignore'])
    if child.stdout is not None:
        child.stdout.on('read', read)
    return promise


def _cpu_count() -> int:
    # The processors that the process may use, as its affinity limits them, which Python 3.12 reports on Linux only
    if sys.version_info >= (3, 13):
        count = os.process_cpu_count()
    elif sys.platform == 'linux':
        count = len(os.sched_getaffinity(0))
    else:
        count = os.cpu_count()
    return count or 1


# The requires-python of the inline metadata of PEP 723, as its reference implementation reads it
def _requires_python(path: str) -> str | None:
    try:
        with open(path, encoding='utf-8', errors='replace') as f:
            source = f.read()
    except OSError:
        return None
    blocks = [m for m in RE_METADATA.finditer(source) if m.group('type') == 'script']
    if not blocks:
        return None
    if len(blocks) > 1:
        raise ValueError('Multiple script blocks found')
    content = ''.join(
        line[2:] if line.startswith('# ') else line[1:] for line in blocks[0].group('content').splitlines(keepends=True)
    )
    requires = tomllib.loads(content).get('requires-python')
    if requires is not None and not isinstance(requires, str):
        raise ValueError('requires-python is not a string')
    return requires


# The version specifiers of PEP 440 for a release, without pre-, post- and development releases
def _satisfies(version: tuple[int, ...], specifier: str) -> bool:
    satisfied = True
    for clause in specifier.split(','):
        if (m := RE_SPECIFIER.fullmatch(clause)) is None or (m.group(3) and m.group(1) not in ('==', '!=')):
            raise ValueError(f'Invalid requires-python: {specifier}')
        op, release, wildcard = m.groups()
        want = tuple(int(n) for n in release.split('.'))
        if wildcard:
            satisfied = satisfied and (version[: len(want)] == want) == (op == '==')
        elif op == '~=':
            if len(want) < 2:
                raise ValueError(f'Invalid requires-python: {specifier}')
            satisfied = (
                satisfied and _pad(version, want) >= _pad(want, version) and version[: len(want) - 1] == want[:-1]
            )
        else:
            satisfied = satisfied and _OPERATORS[op](_pad(version, want), _pad(want, version))
    return satisfied


def _pad(version: tuple[int, ...], other: tuple[int, ...]) -> tuple[int, ...]:
    return version + (0,) * (len(other) - len(version))


def _name(path: str, width: int) -> str:
    return f'{path} {"." * (width - len(path))}'


def _status_line(result: Result, width: int, color: bool = False) -> str:
    name = _name(result.path, width)
    if result.bail_out is not None:
        return f'{name} {_paint(f"Bailout called.  Further testing stopped:  {result.bail_out}", "red", color)}'
    if result.timed_out is not None:
        return f'{name} {_paint("Timed out", "red", color)}'
    if result.passed and result.skip_all is not None:
        return f'{name} {_paint(f"skipped: {result.skip_all}", "yellow", color)}'
    if result.passed:
        return f'{name} {_paint("ok", "green", color)}'
    if result.failed:
        return f'{name} {_paint(f"Failed {len(result.failed)}/{result.tests} subtests", "red", color)}'
    return f'{name} {_paint("Dubious", "red", color)}'


# A test point of the TAP output, at any level of subtests: one that failed is red, one with a directive yellow
def _tap_line(line: str, color: bool) -> str:
    if color and (m := RE_TEST.match(line.lstrip())):
        if m.group(4):
            return _paint(line, 'yellow', color)
        if m.group(1):
            return _paint(line, 'red', color)
    return line


_COLORS = {'green': '32', 'red': '31', 'yellow': '33'}


def _paint(text: str, name: str, color: bool) -> str:
    return f'\033[{_COLORS[name]}m{text}\033[0m' if color else text


# Not in prove: NO_COLOR (https://no-color.org) and TERM=dumb, which turn off the colors of Python itself too
def _color_default(stream: TextIO | None) -> bool:
    return _tty(stream) and not os.environ.get('NO_COLOR') and os.environ.get('TERM') != 'dumb'


def _tty(stream: TextIO | None) -> bool:
    try:
        return stream is not None and stream.isatty()
    except (OSError, ValueError):
        return False


# The width of the line of prove for the count of the test scripts that run at the same time
_RULER_WIDTH = 72
_RULER_TRAILER = '... )==='


class _Count:
    # The X/Y count of the tests of the test scripts that run, on a line that a carriage return renews, at most once a
    # second, as prove does: the count of the one test script that runs, or with jobs, a line of all of them
    def __init__(self, width: int, parallel: bool, color: bool) -> None:
        self.width = width
        self.parallel = parallel
        self.color = color
        self.active: dict[int, Result] = {}
        self.counted: dict[int, int] = {}
        self.tests = 0
        self.started = time.monotonic()
        self.second: int | None = None
        self.length = 0

    def update(self, result: Result) -> None:
        key = id(result)
        if key not in self.active:
            self.active[key] = result
            self.counted[key] = 0
            if not self.parallel:
                self.second = None
                self._write(f'{_name(result.path, self.width)} ')
            else:
                self.show(refresh=True)
            return
        self.tests += result.tests - self.counted[key]
        self.counted[key] = result.tests
        self.show()

    def finish(self, result: Result) -> None:
        self.active.pop(id(result), None)
        self.counted.pop(id(result), None)
        self.clear()

    def show(self, refresh: bool = False) -> None:
        second = int(time.monotonic())
        if not self.active or (second == self.second and not refresh):
            return
        self.second = second
        if not self.parallel:
            result = next(iter(self.active.values()))
            name = f'{_name(result.path, self.width)} '
            count = f'{result.tests}/{result.planned or "?"} '
            self._write(f'{name}{_paint(count, "red", self.color and bool(result.failed))}', len(name) + len(count))
            return
        ruler = f'===( {self.tests:7d};{int(time.monotonic() - self.started)}  '
        for r in self.active.values():
            planned = str(r.planned or '?')
            ruler += f'{r.tests:{len(planned)}d}/{planned}  '
        ruler = f'{ruler[:-1]})==='
        if len(ruler) > _RULER_WIDTH:
            ruler = ruler[: _RULER_WIDTH - len(_RULER_TRAILER)] + _RULER_TRAILER
        self._write(ruler.ljust(_RULER_WIDTH, '='))

    def clear(self) -> None:
        if self.length:
            sys.stdout.write(f'\r{" " * self.length}\r')
            sys.stdout.flush()
            self.length = 0

    # The length is the one on the screen, without the escape sequences of the colors
    def _write(self, line: str, length: int | None = None) -> None:
        sys.stdout.write(f'\r{line}')
        sys.stdout.flush()
        self.length = len(line) if length is None else length


def _head(limit: int) -> int:
    return (limit + 1) // 2


# Not in prove: the words of a command line of Windows, whose paths have backslashes, which a shell of POSIX takes for
# escapes, so they are split as there, and the quotes around a word are removed
def _split(line: str) -> list[str]:
    if sys.platform != 'win32':
        return shlex.split(line)
    return [re.sub(r'\A(["\'])(.*)\1\Z', r'\2', word, flags=re.S) for word in shlex.split(line, posix=False)]


def _lines(value: str) -> int:
    if (lines := int(value)) < 0:
        raise argparse.ArgumentTypeError(f'invalid number of lines: {value}')
    return lines


def _pattern(value: str) -> re.Pattern[str]:
    try:
        return re.compile(value)
    except re.error as e:
        raise argparse.ArgumentTypeError(f'invalid regular expression {value!r}: {e}') from e


# The path of a script as find_scripts gives it, with / and without ./, as the paths of --skip-file and --skip-list are
# compared with it
def _script_path(path: str) -> str:
    return os.path.normpath(path).replace(os.sep, '/')


# The reasons of the scripts that --skip-file, --skip-pattern and --skip-list skip, the option that skips each, and a
# warning of a path that is no file, as a script that was renamed would skip nothing
def _skip(
    parser: argparse.ArgumentParser,
    scripts: Sequence[str],
    files: Sequence[str],
    patterns: Sequence[re.Pattern[str]],
    lists: Sequence[str],
) -> dict[str, str]:
    paths = [(file, '--skip-file', f'--skip-file {file}') for file in files]
    for name in lists:
        try:
            with open(name, encoding='utf-8') as f:
                lines = f.read().splitlines()
        except OSError as e:
            parser.error(f"--skip-list: can't read {name}: {e.strerror}")
        reason = f'--skip-list {name}'
        paths += [(line, reason, f'{reason}: {line}') for line in map(str.strip, lines) if line and line[0] != '#']
    reasons: dict[str, str] = {}
    for path, reason, where in paths:
        if not os.path.isfile(path):
            print(f'{parser.prog}: {where}: no such file', file=sys.stderr)
        reasons.setdefault(_script_path(path), reason)
    skip: dict[str, str] = {}
    for script in scripts:
        path = _script_path(script)
        if path in reasons:
            skip[script] = reasons[path]
        elif pattern := next((p for p in patterns if p.search(path)), None):
            skip[script] = f'--skip-pattern {pattern.pattern}'
    return skip


# The diagnostics of the failures in the standard error, which go to the test points that failed, as Pyjo.Test writes
# them apart from the TAP output, with the ones of a subtest before the one of the test point of the subtest
def _diagnostics(result: Result) -> None:
    failed = iter([point for point in result.points if point.failed])
    nested: list[str] = []
    current: list[str] | None = None
    for line in result.stderr:
        if RE_FAILED.match(line):
            current = point.diagnostics if (point := next(failed, None)) is not None else None
            if current is not None:
                current += [*nested, line]
            nested = []
        elif line[:1].isspace():
            nested.append(line)
            current = None
        elif current is not None and line.startswith('#') and not line.startswith('# Looks like'):
            current.append(line)
        else:
            current = None


# The lines of the diagnostics and of the standard error of a test script in the summary in Markdown, at most
_DETAILS = 200


def _cell(text: str) -> str:
    # The text of a cell of a table of Markdown, with its pipes escaped
    return _html(text).replace('|', '\\|')


def _html(text: str) -> str:
    return text.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def _junit_child(parent: 'Pyjo.DOM.object', name: str, text: str | None, **attrs: str) -> None:
    # An element in the element of a fragment that new_tag has made
    tag = parent.children().first()
    assert tag is not None
    values = {key: _xml(value) for key, value in attrs.items()}
    tag.append_content(parent.new_tag(name, _xml(text), **values) if text else parent.new_tag(name, **values))


def _junit_line(case: 'Pyjo.DOM.object', diagnostics: list[str]) -> None:
    # The line of the first place of the diagnostics, which is the one of the assertion that failed in a subtest
    for line in diagnostics:
        if m := RE_AT.search(line):
            if (tag := case.children().first()) is not None:
                tag.attr(line=m.group(2))
            return


# What a test script did wrong as a whole, without the exit status of the number of its failures, which Pyjo.Test and
# Test::More exit with, up to 254
def _problems(result: Result) -> list[str]:
    problems = [f'Bail out!  {result.bail_out}'] if result.bail_out is not None else []
    status = f'Non-zero exit status: {min(len(result.failed), 254)}' if result.failed else None
    return problems + [error for error in result.errors if error != status]


def _point_name(point: Point) -> str:
    return f'{point.number} - {point.name}' if point.name else str(point.number)


def _xml(text: str | None) -> str | None:
    # Text without the escapes of the terminal and the characters that XML 1.0 does not allow
    return RE_NOT_XML.sub('', RE_ANSI.sub('', text)) if text is not None else None


def _summary(
    results: list[Result], elapsed: float, interrupted: bool = False, *, color: bool = False, err_color: bool = False
) -> None:
    failed = [r for r in results if not r.passed]
    tests = sum(r.tests for r in results)

    if interrupted:
        print(_paint('Test run interrupted!', 'red', err_color), file=sys.stderr, flush=True)

    if failed:
        print('\nTest Summary Report\n-------------------')
        for r in failed:
            print(f'{r.path} (Tests: {r.tests} Failed: {len(r.failed)})')
            if r.failed:
                failures = f'Failed {"tests" if len(r.failed) > 1 else "test"}:  {", ".join(map(str, r.failed))}'
                print(f'  {_paint(failures, "red", color)}')
            if r.bail_out is not None:
                print(f'  {_paint(f"Bail out:  {r.bail_out}", "red", color)}')
            for error in r.errors:
                print(f'  {_paint(error, "red", color)}')
    elif not interrupted:
        print(_paint('All tests successful.', 'green', color))

    todo_passed = [r for r in results if r.todo_passed]
    for r in todo_passed:
        print(_paint(f'{r.path}: TODO passed:  {", ".join(map(str, r.todo_passed))}', 'yellow', color))

    print(f'Files={len(results)}, Tests={tests}, {elapsed:.0f} wallclock secs')
    status, name = ('FAIL', 'red') if failed or interrupted else ('PASS', 'green') if tests else ('NOTESTS', 'yellow')
    print(f'Result: {_paint(status, name, color)}', flush=True)


if __name__ == '__main__':
    sys.exit(main())
