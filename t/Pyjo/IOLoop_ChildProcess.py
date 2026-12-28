import Pyjo.IOLoop
import Pyjo.IOLoop.ChildProcess
import Pyjo.IOLoop.Stream
import Pyjo.Promise
import Pyjo.Reactor.Poll
import Pyjo.String.Bytes

from Pyjo.Test import *

import gc
import os
import re
import signal
import subprocess
import sys
import time
import warnings


# Not in Mojolicious: child processes, inspired by child_process of Node.js
PYTHON = sys.executable


# The events of a process until it closes, or a limit of time
def run(child, timeout=10):
    events = []
    child.on('spawn', lambda child: events.append(('spawn',)))
    child.on('exit', lambda child, code, signal: events.append(('exit', code, signal)))
    child.on('error', lambda child, err: (events.append(('error', err)), Pyjo.IOLoop.stop()))
    child.on('close', lambda child, code, signal: (events.append(('close', code, signal)), Pyjo.IOLoop.stop()))
    timer = Pyjo.IOLoop.timer(timeout, lambda loop: Pyjo.IOLoop.stop())
    Pyjo.IOLoop.start()
    Pyjo.IOLoop.remove(timer)
    return events


def output(stream):
    chunks = []
    stream.on('read', lambda stream, chunk: chunks.append(chunk))
    return chunks


WINDOWS = os.name == 'nt'

# Windows has no signals of POSIX, and kill terminates a process with the exit code 1, and Python does not start there
# without SYSTEMROOT in its environment
TERMINATED = (1, None) if WINDOWS else (None, signal.SIGTERM)
SYSTEM = {'SYSTEMROOT': os.environ['SYSTEMROOT']} if WINDOWS else {}

with subtest('Output and exit'):
    child = Pyjo.IOLoop.ChildProcess.new()
    is_ok(child.pid, None, 'no process id')
    is_ok(child.stdout, None, 'no output yet')
    child.spawn([PYTHON, '-c', 'print("Hello")'])
    ok(isinstance(child.stdout, Pyjo.IOLoop.Stream.object), 'stream of the output')
    ok(isinstance(child.stdin, Pyjo.IOLoop.Stream.object), 'stream of the input')
    ok(isinstance(child.stderr, Pyjo.IOLoop.Stream.object), 'stream of the error')
    isa_ok(child.pid, int, 'process id')
    chunks = output(child.stdout)
    events = run(child)
    is_deeply_ok(events, [('spawn',), ('exit', 0, None), ('close', 0, None)], 'right events')
    is_ok(b''.join(chunks), b'Hello' + os.linesep.encode(), 'right output')
    is_ok(child.exit_code, 0, 'right exit code')
    is_ok(child.signal_code, None, 'no signal')
    ok(not child.kill(), 'not running')

with subtest('Input'):
    data = b'0123456789' * 100000
    child = Pyjo.IOLoop.spawn(
        [PYTHON, '-c', 'import shutil, sys; shutil.copyfileobj(sys.stdin.buffer, sys.stdout.buffer)']
    )
    chunks = output(child.stdout)
    drained = []
    child.stdin.write(data, lambda stream: drained.append(True))
    child.stdin.close_gracefully()
    events = run(child)
    is_ok(events[-1], ('close', 0, None), 'closed')
    ok(drained, 'drained')
    is_ok(b''.join(chunks), data, 'right output')

with subtest('Error and exit code'):
    child = Pyjo.IOLoop.spawn([PYTHON, '-c', 'import sys; sys.stderr.write("oops"); sys.exit(3)'])
    chunks = output(child.stderr)
    events = run(child)
    is_deeply_ok(events[-2:], [('exit', 3, None), ('close', 3, None)], 'right events')
    is_ok(b''.join(chunks), b'oops', 'right error')
    is_ok(child.exit_code, 3, 'right exit code')

with subtest('Signals'):
    child = Pyjo.IOLoop.spawn([PYTHON, '-c', 'import time; time.sleep(10)'])
    child.on('spawn', lambda child: child.kill())
    events = run(child)
    is_ok(events[-1], ('close', *TERMINATED), 'terminated')
    is_ok((child.exit_code, child.signal_code), TERMINATED, 'right exit code and signal')
    if WINDOWS:
        skip('Windows has no SIGKILL', 1)
    else:
        child = Pyjo.IOLoop.spawn(
            [PYTHON, '-c', 'import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(10)']
        )
        child.on('spawn', lambda child: child.kill(signal.SIGKILL))
        events = run(child)
        is_ok(events[-1], ('close', None, signal.SIGKILL), 'killed')

with subtest('Not found'):
    child = Pyjo.IOLoop.spawn(['/nonexistent/program'])
    events = run(child)
    is_ok(len(events), 1, 'one event')
    is_ok(events[0][0], 'error', 'error')
    ok(isinstance(events[0][1], FileNotFoundError), 'right error')
    is_ok(child.pid, None, 'no process id')
    is_ok(child.stdout, None, 'no output')
    ok(not child.kill(), 'not running')

with subtest('Directory and environment'):
    tmp = os.path.realpath(os.path.dirname(os.path.abspath(__file__)))
    child = Pyjo.IOLoop.spawn(
        [PYTHON, '-c', 'import os; print(os.getcwd()); print(os.environ.get("FOO"), "PATH" in os.environ)'],
        cwd=tmp,
        env={'FOO': 'bar', **SYSTEM},
    )
    chunks = output(child.stdout)
    run(child)
    lines = b''.join(chunks).decode().splitlines()
    ok(os.path.samefile(lines[0], tmp), 'right directory')
    is_ok(lines[1], 'bar False', 'right environment')

with subtest('Standard streams of stdio'):
    child = Pyjo.IOLoop.spawn(
        [PYTHON, '-c', 'import sys; print(repr(sys.stdin.read())); sys.stderr.write("err")'],
        stdio=['ignore', 'pipe', 'ignore'],
    )
    is_ok((child.stdin, child.stderr), (None, None), 'no pipes of the input and the error')
    chunks = output(child.stdout)
    is_deeply_ok(run(child), [('spawn',), ('exit', 0, None), ('close', 0, None)], 'closed with its output')
    is_ok(b''.join(chunks).strip(), b"''", 'input of os.devnull')

    child = Pyjo.IOLoop.spawn([PYTHON, '-c', 'print("out")'], stdio='ignore')
    is_ok((child.stdin, child.stdout, child.stderr), (None, None, None), 'no pipes')
    is_deeply_ok(run(child), [('spawn',), ('exit', 0, None), ('close', 0, None)], 'closed once it has exited')

    # The input and the error of this process, which a process of its own gives the child, and reads back
    code = """
import Pyjo.IOLoop, sys
child = Pyjo.IOLoop.spawn(
    [sys.executable, '-c', 'import sys; sys.stderr.write(sys.stdin.read().upper())'], stdio=['inherit', 'ignore', 'inherit']
)
child.on('close', lambda child, code, signal: Pyjo.IOLoop.stop())
Pyjo.IOLoop.start()
"""
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    p = subprocess.run(
        [PYTHON, '-c', code], input=b'hello', capture_output=True, env={**os.environ, 'PYTHONPATH': root}, timeout=30
    )
    is_ok((p.returncode, p.stdout, p.stderr), (0, b'', b'HELLO'), 'input and error inherited')

    throws_ok(
        lambda: Pyjo.IOLoop.spawn([PYTHON, '-c', ''], stdio=['pipe', 'pipe']),
        "stdio is pipe, inherit or ignore, or three of them, not ['pipe', 'pipe']",
        'two streams',
    )
    throws_ok(lambda: Pyjo.IOLoop.spawn([PYTHON, '-c', ''], stdio='tty'), re.compile(r"not 'tty'$"), 'unknown stream')

with subtest('Input that the process does not read'):
    child = Pyjo.IOLoop.spawn([PYTHON, '-c', 'import os, time; os.close(0); time.sleep(0.2)'])
    closed = []
    child.stdin.on('close', lambda stream: closed.append(True))
    child.stdin.write(b'x' * 1000000)
    start = time.monotonic()
    events = run(child)
    is_ok(events[-1], ('close', 0, None), 'closed')
    ok(closed, 'input closed')
    ok(time.monotonic() - start < 5, 'in time')

with subtest('Pause the output'):
    child = Pyjo.IOLoop.spawn([PYTHON, '-c', 'import sys; sys.stdout.write("x" * 1000000)'])
    chunks = output(child.stdout)
    child.stdout.stop()
    Pyjo.IOLoop.timer(0.2, lambda loop: (chunks.append(b'|'), child.stdout.start()))
    events = run(child)
    is_ok(events[-1], ('close', 0, None), 'closed')
    is_ok(chunks[0], b'|', 'paused first')
    is_ok(len(b''.join(chunks[1:])), 1000000, 'whole output')

with subtest('Exit before the end of the output'):
    if WINDOWS:
        skip('a shell of POSIX', 2)
    else:
        # The shell exits at once, and its child keeps the output for a moment
        child = Pyjo.IOLoop.spawn(['/bin/sh', '-c', 'sleep 0.3 & exit 0'])
        times = {}
        child.on('exit', lambda child, code, signal: times.setdefault('exit', time.monotonic()))
        child.on('close', lambda child, code, signal: times.setdefault('close', time.monotonic()))
        events = run(child)
        is_deeply_ok([event[0] for event in events], ['spawn', 'exit', 'close'], 'right events')
        ok(times['close'] - times['exit'] > 0.1, 'closed later')

with subtest('Output read from the event spawn on'):
    # A program that writes at once, whose output the subscribers of the event spawn get whole
    child = Pyjo.IOLoop.spawn([PYTHON, '-c', 'import sys; sys.stdout.write("x" * 100000)'])
    chunks = []
    child.on('spawn', lambda child: child.stdout.on('read', lambda stream, chunk: chunks.append(chunk)))
    run(child)
    is_ok(len(b''.join(chunks)), 100000, 'whole output')


# A shell that starts a program in the background and waits for it, terminated once it has written the process id of
# the program, until the event of its end
def background(detached, until):
    child = Pyjo.IOLoop.spawn(['/bin/sh', '-c', 'sleep 10 & echo $!; wait'], detached=detached)
    pids = []
    ended = []

    def read(stream, chunk):
        pids.append(int(chunk))
        child.kill()

    child.stdout.on('read', read)
    child.on(until, lambda child, code, signal: (ended.append((until, code, signal)), Pyjo.IOLoop.stop()))
    timer = Pyjo.IOLoop.timer(10, lambda loop: Pyjo.IOLoop.stop())
    Pyjo.IOLoop.start()
    Pyjo.IOLoop.remove(timer)
    return child, ended, pids[0]


def alive(pid, timeout=5):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not running(pid):
            return False
        time.sleep(0.05)
    return True


# Whether a process runs, where os.kill of Windows would terminate it, as Windows has no signal 0
def running(pid):
    if not WINDOWS:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        return True
    import ctypes

    from ctypes import wintypes

    kernel32 = ctypes.WinDLL('kernel32')
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    # SYNCHRONIZE, and WAIT_TIMEOUT of a process that has not ended
    if not (handle := kernel32.OpenProcess(0x00100000, False, pid)):
        return False
    try:
        return kernel32.WaitForSingleObject(handle, 0) == 0x102
    finally:
        kernel32.CloseHandle(handle)


with subtest('Detached'):
    if WINDOWS:
        # The job of a process of Python, with the process that it starts, which kill terminates with it
        code = (
            'import subprocess, sys; p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(10)"]); '
            'print(p.pid, flush=True); p.wait()'
        )
        child = Pyjo.IOLoop.spawn([PYTHON, '-c', code], detached=True)
        pids = []

        def started(stream, chunk):
            pids.append(int(chunk))
            child.kill()

        child.stdout.on('read', started)
        events = run(child)
        is_ok(events[-1], ('close', 1, None), 'closed')
        ok(not alive(pids[0]), 'process that it started terminated too')
    else:
        # The shell alone, whose program keeps running, with the output, until it ends
        child, ended, pid = background(False, 'exit')
        is_deeply_ok(ended, [('exit', None, signal.SIGTERM)], 'terminated')
        ok(alive(pid, 0.2), 'program of the shell alive')
        os.kill(pid, signal.SIGKILL)
        events = run(child)
        is_ok(events[-1], ('close', None, signal.SIGTERM), 'closed once the program has ended')

        # The process group of the shell, with its program
        child, ended, pid = background(True, 'close')
        is_ok(ended[0][0], 'close', 'closed')
        ok(not alive(pid), 'program of the shell terminated too')
    ok(not Pyjo.IOLoop.ChildProcess.new().kill(), 'not spawned')

with subtest('Promise'):
    results = []
    child = Pyjo.IOLoop.ChildProcess.new()
    child.run_p(
        [
            PYTHON,
            '-c',
            'import sys; sys.stdout.buffer.write(b"".join(sorted(sys.stdin.buffer))); sys.stderr.write("oops"); sys.exit(2)',
        ],
        input=b'b\na\n',
    ).then(lambda *values: results.extend(values)).wait()
    is_deeply_ok(results, [2, b'a\nb\n', b'oops'], 'exit code, output and error')
    ok(isinstance(results[1], Pyjo.String.Bytes.object), 'bytes of Pyjo')

    # Without input, which ends it
    results = []
    Pyjo.IOLoop.ChildProcess.new().run_p([PYTHON, '-c', 'import sys; print(len(sys.stdin.read()))']).then(
        lambda *values: results.extend(values)
    ).wait()
    is_ok(results[1].strip(), b'0', 'no input')

    # A signal
    results = []
    child = Pyjo.IOLoop.ChildProcess.new()
    p = child.run_p([PYTHON, '-c', 'import time; time.sleep(10)'])
    child.on('spawn', lambda child: child.kill())
    p.then(lambda *values: results.extend(values)).wait()
    is_ok((results[0], child.signal_code), TERMINATED, 'exit code and signal')

    # Rejected
    errors = []
    Pyjo.IOLoop.ChildProcess.new().run_p(['/nonexistent/program']).catch(lambda err: errors.append(err)).wait()
    ok(isinstance(errors[0], FileNotFoundError), 'not found')

    # In a coroutine
    @Pyjo.Promise.coroutine
    async def run_coroutine():
        code, out, err = await Pyjo.IOLoop.ChildProcess.new().run_p([PYTHON, '-c', 'print("coroutine")'])
        return code, out.strip()

    results = []
    run_coroutine().then(lambda *values: results.extend(values)).wait()
    is_deeply_ok(results, [(0, b'coroutine')], 'awaited')

    # In an event loop on a reactor of its own, which settles it without the singleton
    results = []
    loop = Pyjo.IOLoop.new(reactor=Pyjo.Reactor.Poll.new())
    p = Pyjo.IOLoop.ChildProcess.new(ioloop=loop).run_p([PYTHON, '-c', 'print("loop")'])
    is_ok(p.ioloop, loop, 'promise of the loop')
    p.then(lambda *values: (results.extend(values), loop.stop()))
    timer = loop.timer(10, lambda loop: loop.stop())
    loop.start()
    loop.remove(timer)
    is_ok(results[1].strip() if results else None, b'loop', 'settled in the loop')

with subtest('Promise with check'):

    def check(program, **options):
        child = Pyjo.IOLoop.ChildProcess.new()
        settled = []
        p = child.run_p([PYTHON, '-c', program], check=True, **options)
        p.then(lambda *values: settled.append(values), lambda e: settled.append(e)).wait()
        return settled[0]

    is_deeply_ok(check('import sys; sys.stdout.write("fine")'), (0, b'fine', b''), 'success')

    e = check('import sys; sys.stdout.write("half"); sys.stderr.write("s3cret"); sys.exit(3)')
    isa_ok(e, Pyjo.IOLoop.ChildProcess.Error, 'exception')
    is_ok(e.message, f'{PYTHON}: exit code 3', 'program and exit code, without the arguments and the output')
    is_deeply_ok((e.code, e.signal, e.out, e.err), (3, None, b'half', b's3cret'), 'attributes')
    ok(isinstance(e.err, Pyjo.String.Bytes.object), 'bytes of Pyjo')

    if WINDOWS:
        skip('Windows has no signals of POSIX', 2)
    else:
        e = check('import os, signal; os.kill(os.getpid(), signal.SIGTERM)')
        is_ok(e.message, f'{PYTHON}: signal SIGTERM', 'signal')
        is_deeply_ok((e.code, e.signal), (None, signal.SIGTERM), 'no exit code')

    errors = []
    p = Pyjo.IOLoop.ChildProcess.new().run_p(['/nonexistent/program'], check=True)
    p.catch(lambda err: errors.append(err)).wait()
    ok(isinstance(errors[0], FileNotFoundError), 'not found')

    # The cancellation kills the process, whose end settles the promise
    errors = []
    child = Pyjo.IOLoop.ChildProcess.new()
    p = child.run_p([PYTHON, '-c', 'import time; time.sleep(10)'], check=True)
    child.on('spawn', lambda child: p.cancel())
    p.catch(lambda err: errors.append(err)).wait()
    is_ok((errors[0].code, errors[0].signal), TERMINATED, 'cancelled')

with subtest('The child of a fork leaves the processes of its parent'):
    if not hasattr(os, 'fork'):
        skip('no fork', 3)
    else:
        script = 'import sys, time; time.sleep(0.5); print("parent"); sys.stdout.flush()'
        child = Pyjo.IOLoop.ChildProcess.new().spawn([PYTHON, '-c', script])
        chunks = output(child.stdout)
        pid = os.fork()
        if pid == 0:
            code = 1
            try:
                # The event loop of the child runs while the process of its parent writes and exits
                left = []
                for name in ('spawn', 'exit', 'close'):
                    child.on(name, lambda child, *args, name=name: left.append(name))
                Pyjo.IOLoop.timer(1, lambda loop: loop.stop())
                Pyjo.IOLoop.start()
                code = 0 if not left and not chunks and child.pid is None and not child.kill() else 1
            finally:
                sys.stdout.flush()
                os._exit(code)
        events = run(child)
        _, status = os.waitpid(pid, 0)
        is_ok(os.waitstatus_to_exitcode(status), 0, 'no events, output, process id or signal in the child of the fork')
        is_deeply_ok(events, [('spawn',), ('exit', 0, None), ('close', 0, None)], 'the events in the parent')
        is_ok(b''.join(chunks).strip(), b'parent', 'the output in the parent')

with subtest('The child of a fork closes the pipes of a process whose event loop is gone'):
    if not hasattr(os, 'fork'):
        skip('no fork', 1)
    else:
        loop = Pyjo.IOLoop.new()
        child = loop.spawn([PYTHON, '-c', 'pass'])
        del loop
        gc.collect()
        pid = os.fork()
        if pid == 0:
            os._exit(0 if all(stream.handle is None for stream in (child.stdin, child.stdout, child.stderr)) else 1)
        _, status = os.waitpid(pid, 0)
        is_ok(os.waitstatus_to_exitcode(status), 0, 'no pipes in the child of the fork')

with subtest('Event loop'):
    loop = Pyjo.IOLoop.new()
    child = loop.spawn([PYTHON, '-c', 'print("loop")'])
    is_ok(child.ioloop, loop, 'event loop')
    is_ok(child.reactor, loop.reactor, 'reactor of the loop')
    chunks = output(child.stdout)
    child.on('close', lambda child, code, signal: loop.stop())
    timer = loop.timer(10, lambda loop: loop.stop())
    loop.start()
    loop.remove(timer)
    is_ok(b''.join(chunks).strip(), b'loop', 'right output')

with subtest('Process reaped before the end of its output, without a reference'):
    events = []

    # A process that ends at once, whose own child keeps its output and its error open a little longer
    def spawn():
        child = Pyjo.IOLoop.spawn(
            [
                PYTHON,
                '-c',
                'import subprocess, sys; subprocess.Popen([sys.executable, "-c", "import time; time.sleep(0.5)"])',
            ]
        )
        child.on('exit', lambda child, code, signal: events.append('exit'))
        child.on('close', lambda child, code, signal: (events.append('close'), Pyjo.IOLoop.stop()))

    spawn()
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always', ResourceWarning)
        Pyjo.IOLoop.timer(10, lambda loop: Pyjo.IOLoop.stop())
        while 'exit' not in events:
            Pyjo.IOLoop.one_tick()
        gc.collect()
        Pyjo.IOLoop.start()
        gc.collect()
    is_deeply_ok(events, ['exit', 'close'], 'closed once its output has ended')
    is_deeply_ok([str(warning.message) for warning in caught], [], 'no pipe left to the garbage collector')

done_testing()
