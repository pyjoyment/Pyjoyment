---
name: framework-tests
description: Write and run the tests of Pyjoyment itself, with the layout of t and tt, the tests ported from Mojolicious, Pyjo.Prove, both reactors, CI on every Python, PyPy, the free-threaded build and Windows, ResourceWarning, the tests of t/servers, of JSON Schema and of the Docker smoke test, pytest, and the benchmarks. Use when adding or changing a test of the framework, when CI fails, or when a change is made for speed.
---

# Tests of Pyjoyment

The tests are scripts that print [TAP](https://testanything.org/), written
with `Pyjo.Test`, which is inspired by Perl's `Test::More`. They run with
`Pyjo.Prove`, a TAP harness inspired by Perl's `prove`:

```sh
mise exec -- python -m Pyjo.Prove -l -j 4 -r t --ignore t/lib
```

A single file runs on its own as well:
`PYTHONPATH=. mise exec -- python t/Pyjo/URL.py`. Perl's `prove` still works,
because the output is standard TAP: `.proverc` supplies its
`--ext=py --exec=python`, and `PYTHONPATH` the directory of the modules, as
the `-l` of `prove` adds `lib` to the path of Perl, not of Python:

```sh
PYTHONPATH=. mise exec -- prove -r -j 4 t
```

`.proverc` cannot set the variable itself: `prove` keeps the quotes of an
option of the file, so a command with arguments, as `env PYTHONPATH=. python`,
does not fit in its `--exec`.

A test that requests remote hosts, as `t/Pyjo/UserAgent_online.py`, is
skipped unless `TEST_ONLINE` is set, as in Mojolicious. Its hosts are those of
GitHub, which the runners of GitHub Actions reach the most reliably, as are
the pages that the examples of the guides request, where Mojolicious requests
its own site, which Pyjoyment does not have yet, so CI sets `TEST_ONLINE` in
every job of its matrix. The requests to them are in a subtest with
`reruns=2, reruns_delay=10`, so that a failure of the network runs it again
instead of failing the job; such a subtest is a decorator or has a callback,
as the block of `with` runs once, and makes its user agent itself, so that a
rerun does not take the connections that the run before it kept alive.

CI runs the tests with `--timeout 120`: a test script that hangs, such as a
reactor that never stops, is killed with the processes it started and fails
with its name, instead of the job running out of time. The slowest script
takes a few seconds, and a script online up to a minute more, with the reruns
of a subtest of a remote host that fails.

A server that a test starts in a process of its own, as those of
`Pyjo.Server.Hot`, `Pyjo.Server.Reload` and `Pyjo.Server.Prefork`, listens on
a port of `port` of `t/lib/ServerStart.py`, not of `generate_port`, which is
free when it is found, but not necessarily when the process binds it a second
later: a server of a test that runs at the same time, which listens on a port
that the system picks, or an outgoing connection, whose local port the system
picks, can get it, and the test then takes that server for its own. The system
picks them from its ephemeral ports, from 32768 on Linux and 49152 on macOS
and Windows, so `port` finds one below them, and a lock of its byte in a file
of the temporary directory, with `fcntl` or the `msvcrt` of Windows, which the
system releases when the test ends, keeps it from the other tests. Such a test starts its server with `retry`, which tries
again on new ports when a port is taken anyway, and waits for it with a limit
of time, so that a server that does not start fails the test instead of
hanging it. A server that runs in the process of the test can listen on the
port 0 instead, which `ports()` gives.

- `t/Pyjo/` holds the module tests, ported from Mojo's `t/mojo/*.t`. A
  file has the name of Mojo's test with the part of the module as Pyjoyment
  names it: `reactor_detect.t` is `Reactor_detect.py`, `ioloop_tls.t` is
  `IOLoop_TLS.py`, and `tls.t` is `TLS.py`.
- `t/Pyjoyment/` holds the tests of the framework, ported from Mojo's
  `t/mojolicious/*.t` and named the same way: `types.t` is `Types.py`. A test
  of an application, as the `*_lite_app.t` ones, is not one of a module, so it
  keeps the name of Mojo, as a capital letter tells a module:
  `log_lite_app.t` is `log_lite_app.py`. `ojo.t` is `t/Pyjo/init.py`, as the
  functions of `ojo` are those of `Pyjo`, in `Pyjo/__init__.py`, where
  `Pyjo.py` would import itself for `from Pyjo import *`, as the directory of
  a script is the first one of `sys.path`, and `t/test/mojo.t`, the test of
  `Test::Mojo`, is `t/Pyjo/Test_Pyjo.py`.
- `t/certs/` holds the certificates of the tests, as `t/mojo/certs` in Mojo.
- `t/cookies/` holds the cookie files of the tests, as `t/mojo/cookies` in
  Mojo.
- `t/docs/` checks that the code in the module documentation is correct: it
  is the same code as in the docstrings, in the same order, with `print` and
  the comments that show a result turned into assertions. Documented code
  that prints TAP itself or ends the script, as in `Pyjo.Test`, runs as a
  script of its own, and the test checks its output and exit status.
  A test of a guide, as `guides_tutorial.py`, loads the applications of
  its examples from their files and checks what the guide says of them.
  `usages.py` checks the usages of the commands and of the scripts of the
  servers: their options are the ones that they pass to `getopt`, which it
  captures by running them with an unknown option in a temporary directory,
  and their blocks of options are laid out as `format_usage` of
  `Pyjo.GetOpt` lays them out, which a failure shows to paste.
- `t/stdlib/` checks the interaction with the Python standard library,
  written for Pyjoyment, as Mojolicious has no counterpart.
- `t/examples/` checks the code of some scripts of `examples/` with assertions,
  in versions of its own, in the directories of the groups of `examples/`,
  which `examples/README.md` lists. The scripts themselves are not run by the tests, as
  some need the network or libraries the project does not install; they are
  reviewed by hand, the Perl ones, the Mojolicious counterparts of the Python
  ones, against the target Mojolicious.
- `t/servers/` runs Pyjoyment on real ASGI, WSGI, CGI and FastCGI servers and
  with the frameworks and the libraries of others, which are in the dependency
  group `servers`; without it, the tests are skipped.
- `t/lib/` holds helpers shared by the tests, which `--ignore t/lib` leaves out
  of a run, as `addopts` of `pyproject.toml` does for pytest. Run on their own,
  they skip with `plan(skip_all=...)`, so `-r t` without the option, or Perl's
  `prove`, reports them as skipped instead of failing.
- `tt/` holds the Python files that the tests use as data, as the templates
  of files of `Pyjoyment.Plugin.PyRenderer`, the modules of `tt/lib` and the
  applications of `tt/external`, which `Pyjoyment.Plugin.Mount` mounts,
  outside `t/`, as `-r t` runs every Python file there. `tt/templates_native` holds the ones with the
  t-strings of Python 3.14, which only the tests of 3.14 render, and which
  ruff and pyright check as Python 3.14. `tt/pytest` is a project of test
  scripts and tests of pytest, which the tests of
  `Pyjo.Test.pytest_plugin` copy to a temporary directory and run pytest
  on. A test does not write files into `t/` or `tt/`: what it makes goes to
  a temporary directory.

The files next to this one have what only some changes need:

- [servers.md](servers.md): the tests of `t/servers`, how to run them on both
  Pythons of CI, and the known differences of a server. Read it before a
  change of `Pyjo.Server.ASGI`, `Pyjo.Server.WSGI`, `Pyjo.Server.CGI`,
  `Pyjoyment.Plugin.Mount` or the dependency group `servers`.
- [suites.md](suites.md): the comparisons of `Pyjo.JSON.Schema` with pydantic
  and zod, the official suite of JSON Schema, and the corpus of HPACK. Read it
  before a change of `Pyjo.JSON.Schema` or `Pyjo.HTTP2.HPACK`, or when a new
  version of one of them fails.
- [docker-smoke.md](docker-smoke.md): the workflow Docker Smoke Test, its
  variants and the scripts of `tt/docker-smoke`. Read it before a change of
  `generate dockerfile`, `generate kubernetes` or `generate lambda-zip`, or of
  the configurations of Caddy and Envoy in the Cookbook.
- [pytest.md](pytest.md): `Pyjo.Test.pytest_plugin`, its tests and the whole
  suite run by pytest. Read it before a change of the plugin or of the job
  `pytest`.

A test script imports the test functions and groups its tests in subtests,
like Mojo's tests do; Python keywords give some functions an `_ok` suffix
(`is_ok`, `isnt_ok`, `like_ok`, `is_deeply_ok`):

```python
from Pyjo.Test import *

import Pyjo.URL

with subtest('Simple'):
    url = Pyjo.URL.new('HtTp://Example.Com')
    is_ok(url.host, 'Example.Com', 'right host')

done_testing()
```

A test of the project ends with `done_testing()`, as Mojo's tests do, so that
the diff of a newer Mojolicious applies to it; `with plan():`, which issues the
plan at the end of its block, is for the tests of the code that uses
Pyjoyment, and for the tests of `Pyjo.Test` itself.

The exit status comes from an `atexit` handler that `Pyjo.Test` registers,
and only once a test function has been called, so importing the module (as
Sphinx does) has no effect. Older test files still wrap their body in
`if __name__ == '__main__':`, which is no longer needed.

The tests run on the reactor that `Pyjo.Reactor.detect()` gives, the asyncio
one, where Mojo's tests set `MOJO_REACTOR` to `Mojo::Reactor::Poll`. The
matrix of CI runs all of them on each Python a second time, in a job of its
own, on `Pyjo.Reactor.Poll`, as a reactor without asyncio has to pass them
too. A test of what needs the loop of asyncio, as `Pyjo.Server.ASGI`, whose
reactor runs in the loop of the ASGI server, or a coroutine that awaits
`asyncio.sleep`, is skipped on another reactor:

```sh
PYJO_REACTOR=Pyjo.Reactor.Poll mise exec -- python -m Pyjo.Prove -l -j 4 --capture-stderr --stderr-lines 1000 -r t --ignore t/lib
```

CI runs them on Windows too, on the Python of `mise.toml` and on 3.12, whose
`time.monotonic` counts in steps of 15.6 ms there, before Python 3.13, so that
a duration is measured with `steady_time` or `time.perf_counter`, and on both
reactors. A test of what Windows does not have, as `os.fork`, UNIX domain
sockets, the signals of POSIX, a command of a shell of POSIX or the mode of a
file, skips there with the reason. A test of paths compares them as Windows
makes them, with the drive, both separators and the short names of 8.3 that
`os.path.realpath` resolves, as `C:\Users\RUNNER~1` of the runner, and a test
that captures output reads it with LF, as Windows writes CRLF in text mode. A
test signals its own process with `signal.raise_signal`, as `os.kill` of
Windows terminates the process, and stops a server of a process of its own
with `CTRL_BREAK_EVENT` in a process group of its own, as Windows sends no INT
or TERM to one process, and the `python.exe` of a virtual environment is a
launcher that starts the interpreter as a process of its own, which outlives
for a moment a launcher that is terminated, with its files still open. It closes a file before it removes its directory, as
Windows removes no file that is open.

CI sets `PYTHONWARNINGS=error::SyntaxWarning,error::DeprecationWarning`, so an
invalid escape sequence or a deprecated API fails the build, before a new
Python removes it; the weekly run catches the deprecations of a new Python
release. Python keeps an unknown escape such as `"\:"` as a backslash
followed by the character, which is often exactly what a CSS selector or a
regular expression ported from Perl needs; write it as `"\\:"` or as a raw
string so it survives the Python release that turns the warning into an error.

CI runs the tests in the development mode of Python, `PYTHONDEVMODE=1` (or
`python -X dev`), which shows the `ResourceWarning` of a socket, a file or a
temporary directory that nothing closed. Python writes it to the standard
error, often from the garbage collector, where it cannot fail a test, so CI
fails when `ResourceWarning:` appears in the output. CI runs the scripts at
the same time, whose standard error would mix, so it passes
`--capture-stderr`: the standard error of a script follows the line of its
result, each line after the name of the script, which tells the script that
leaked. It passes `--color` too, as the log of GitHub Actions shows colors
while the output goes to a pipe, not to a terminal; the color of a line of
the standard error is around the whole line, so `ResourceWarning:` is still
in it. It writes the JUnit XML of the results with `--formatter junit=FILE`,
which the action `mikepenz/action-junit-report` turns into the annotations of
the failed tests, and the summary of the job with `--formatter markdown=FILE`,
whose diagnostics of the failures come from the standard error that
`--capture-stderr` captures, as `Pyjo.Test` writes them there and not into the
TAP output, as `Test::More` does.
Each job of the tests uploads its JUnit XML, also the one of pytest, as an
artifact named `junit-` and the name of the job, from which the job `Tests`
makes the summary of the summaries of all the jobs, with the action
`.github/actions/test-report` and its `.github/scripts/test-report.py`, as its
summary and as a comment of the pull request, which each run edits, found by
the marker it starts with.
`--stderr-lines 1000` keeps the first and the last lines of the
standard error of a script, as a script that fails in a loop, like an I/O
watcher of `Pyjo.Reactor.Poll` that raises each time the reactor calls it, can
write hundreds of megabytes of it, which the log of GitHub Actions takes
minutes to take in; a `ResourceWarning` among the lines left out does not
fail CI, but such a script fails anyway. The development mode is the debug
mode of asyncio too, whose loop logs a callback that takes longer than 0.1
seconds, which TLS and the applications of the tests do on a busy runner, so
CI sets `PYJO_ASYNCIO_SLOW_CALLBACK=5`, which `Pyjo.Reactor.Asyncio` gives the
loops that it makes, as asyncio has no variable of its own for it; a line of
`Executing <Handle ...> took` is a callback that blocked the loop that long.
A test closes what it
gets, as the handle of an `accept` or `connect` event or a connection of
`http.client`, where Perl closes it with the last reference. To find where a
leaked object was made:

```sh
PYTHONPATH=. mise exec -- python -W default::ResourceWarning -X tracemalloc=50 t/Pyjo/IOLoop.py
```

PyPy has no `_tracemalloc`: it ignores `-X tracemalloc` without a word, and its
`ResourceWarning` names no place. A leak of PyPy alone, as of an object that
CPython closes with its last reference, is found with `gc.collect()` and a
line to the standard error after each subtest, which puts the warning next to
the subtest that leaked it. PyPy skips some tests on macOS, as the one of
`Pyjo.Server.Prefork`, so such a leak may show on Linux only, as in a
container of the image `pypy:3.12-slim`. An object that a forked process
inherits is freed by the garbage collector of the child too, so a leak of one
test can show in the workers of the next one.

CI runs the tests on every supported CPython version and on PyPy. PyPy frees
objects only when its garbage collector runs, not when the last reference
goes, so code must not rely on that: resizing a `bytearray` that a regex
iterator still scans raises `BufferError`, and `__del__` may not run at all
before the interpreter exits.

CI runs them on the free-threaded build of the newest CPython too, without
the global interpreter lock, on which the threads of `Pyjo.Server.Prethread`
run at the same time. It counts the references of a function made at the top
level of a module in a deferred way, so it frees such a function, and what
only the function refers to, only when its garbage collector runs, and a
test that checks that an object is freed without the garbage collector makes
its callback in a function. The garbage collector then frees all of them
together and calls their `__del__` in any order, so a resource that an object
opens for itself, as the loop of its own of `Pyjo.Reactor.Asyncio`, is closed
by `weakref.finalize`, whose callback the garbage collector calls before
them. Locally, uv installs the free-threaded build next to the one of
`mise.toml`, as mise has it only as a flavor of all its versions of Python:

```sh
PYTHONDEVMODE=1 mise exec -- uv run --no-project --python 3.15t python -m Pyjo.Prove -l -j 4 -r t --ignore t/lib
```

A test script with the syntax of a newer Python, as the t-strings of Python
3.14, cannot skip itself on an older one with `plan(skip_all=...)`, as that
Python does not compile it. It names the version in the inline metadata of
PEP 723, and `Pyjo.Prove` skips it without running it; Perl's `prove` does
not read it.

```python
# /// script
# requires-python = ">=3.14"
# ///
```

## Benchmarks

`benchmarks/` measures hello world servers with one connection and one
request at a time: Pyjoyment on its own servers, through ASGI and WSGI, and
other Python servers next to it. `benchmarks/README.md` says how to run them
and how to measure well; it is also the recipe for a measurement of another
kind. A change made for speed is measured with `benchmarks/ab.sh`, the
version before and after interleaved on a machine that is otherwise quiet,
and a gain below the noise with the function calls per request of
`benchmarks/profile.sh`. The results, with the machine, the versions and the
load average, go to the issue or the pull request, not to the repository.
