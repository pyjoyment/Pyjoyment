import Pyjo.IOLoop

from Pyjo.Test import *

import io
import os
import signal
import sys

from contextlib import redirect_stdout


# Windows has no signals of POSIX, and kill terminates a process with the exit code 1, and Python does not start there
# without SYSTEMROOT in its environment
TERMINATED = (1, None) if os.name == 'nt' else (None, signal.SIGTERM)
SYSTEM = {'SYSTEMROOT': os.environ['SYSTEMROOT']} if os.name == 'nt' else {}

# The programs of the examples, as Python, which every system of the tests has, with one write of the whole line, as
# print writes the end of the line apart when the output is not buffered, of bytes, as the text mode of Windows writes
# CRLF
LS = [sys.executable, '-c', 'import sys; sys.stdout.buffer.write(b"total 0\\n")']
GIT = [sys.executable, '-c', 'import sys; sys.stderr.write("fatal: not a git repository"); sys.exit(128)']
SORT = [sys.executable, '-c', 'import sys; sys.stdout.buffer.write(b"".join(sorted(sys.stdin.buffer)))']


# The event loop until the process closes
def wait(child):
    child.on('close', lambda child, code, signal: child.reactor.stop())
    timer = child.reactor.timer(10, lambda reactor: reactor.stop())
    if not child.reactor.is_running:
        child.reactor.start()
    child.reactor.remove(timer)


with subtest('Synopsis'):
    from Pyjo.IOLoop.ChildProcess import ChildProcess

    child = ChildProcess()
    child.spawn(LS)
    wait(child)
    is_ok(child.exit_code, 0, 'exit code')

    # Or import the module, as in Google Python Style Guide

    import Pyjo.IOLoop.ChildProcess

    # Run a program, with its output and its exit status
    with redirect_stdout(io.StringIO()) as stdout:
        child = Pyjo.IOLoop.ChildProcess.new()
        child.on('spawn', lambda child: child.stdout.on('read', lambda stream, chunk: print(chunk)))
        child.on('close', lambda child, code, signal: print(f'Exited with {code}'))
        child.on('error', lambda child, err: print(f"Can't run: {err}"))
        child.spawn(LS)
        wait(child)
    like_ok(stdout.getvalue(), r"^b'total 0\\n'\nExited with 0\n$", 'output and exit status')

    # Write to its standard input, and end it
    with redirect_stdout(io.StringIO()) as stdout:
        child = Pyjo.IOLoop.ChildProcess.new().spawn(SORT)
        child.stdout.on('read', lambda stream, chunk: print(chunk))
        child.stdin.write(b'b\na\n')
        child.stdin.close_gracefully()
        wait(child)
    is_ok(stdout.getvalue(), "b'a\\nb\\n'\n", 'sorted')

    # Its output as a promise, also in a coroutine
    with redirect_stdout(io.StringIO()) as stdout:
        child = Pyjo.IOLoop.ChildProcess.new()
        promise = child.run_p(LS).then(lambda code, out, err: print(out))

        # Start reactor if necessary
        promise.wait()
    is_ok(stdout.getvalue(), 'total 0\n\n', 'promise')

with subtest('close'):
    with redirect_stdout(io.StringIO()) as stdout:
        child = Pyjo.IOLoop.ChildProcess.new()
        child.on('close', lambda child, code, signal: print(f'Process {child.pid} closed with {code}'))
        child.spawn(LS)
        wait(child)
    is_ok(stdout.getvalue(), f'Process {child.pid} closed with 0\n', 'closed')

with subtest('error'):
    with redirect_stdout(io.StringIO()) as stdout:
        child = Pyjo.IOLoop.ChildProcess.new()
        child.on('error', lambda child, err: (print(f'Error: {err}'), child.reactor.stop()))
        child.spawn(['/nonexistent/program'])
        child.reactor.start()
    like_ok(stdout.getvalue(), r'^Error: .*(No such file or directory|cannot find the file)', 'error')

with subtest('exit'):
    with redirect_stdout(io.StringIO()) as stdout:
        child = Pyjo.IOLoop.ChildProcess.new()
        child.on('exit', lambda child, code, signal: print(f'Process {child.pid} exited with {code}'))
        child.spawn(LS)
        wait(child)
    is_ok(stdout.getvalue(), f'Process {child.pid} exited with 0\n', 'exited')

with subtest('spawn'):
    with redirect_stdout(io.StringIO()) as stdout:
        child = Pyjo.IOLoop.ChildProcess.new()
        child.on('spawn', lambda child: print(f'Running process {child.pid}'))
        child.spawn(LS)
        wait(child)
    is_ok(stdout.getvalue(), f'Running process {child.pid}\n', 'spawned')

with subtest('exit_code'):
    child = Pyjo.IOLoop.ChildProcess.new().spawn(LS)
    code = child.exit_code
    is_ok(code, None, 'still running')
    wait(child)
    is_ok(child.exit_code, 0, 'exit code')

with subtest('ioloop'):
    child = Pyjo.IOLoop.ChildProcess.new()
    loop = child.ioloop
    is_ok(loop, Pyjo.IOLoop.singleton, 'event loop of the singleton')
    other = Pyjo.IOLoop.new()
    child.ioloop = other
    is_ok(child.ioloop, other, 'event loop')

with subtest('pid'):
    child = Pyjo.IOLoop.ChildProcess.new()
    pid = child.pid
    is_ok(pid, None, 'not spawned')
    wait(child.spawn(LS))
    isa_ok(child.pid, int, 'process id')

with subtest('reactor'):
    import Pyjo.Reactor.Poll

    child = Pyjo.IOLoop.ChildProcess.new()
    reactor = child.reactor
    is_ok(reactor, Pyjo.IOLoop.singleton.reactor, 'reactor of the singleton')

    # A process on a reactor of its own
    loop = Pyjo.IOLoop.new(reactor=Pyjo.Reactor.Poll.new())
    child = Pyjo.IOLoop.ChildProcess.new(ioloop=loop)
    is_ok(child.reactor, loop.reactor, 'reactor of the loop')

with subtest('signal_code'):
    child = Pyjo.IOLoop.ChildProcess.new().spawn([sys.executable, '-c', 'import time; time.sleep(10)'])
    signal_ = child.signal_code
    is_ok(signal_, None, 'no signal')
    child.on('spawn', lambda child: child.kill())
    wait(child)
    is_ok((child.exit_code, child.signal_code), TERMINATED, 'signal')

with subtest('stderr'):
    child = Pyjo.IOLoop.ChildProcess.new().spawn([sys.executable, '-c', 'import sys; sys.stderr.write("oops")'])
    stream = child.stderr
    chunks = []
    stream.on('read', lambda stream, chunk: chunks.append(chunk))
    wait(child)
    is_ok(b''.join(chunks), b'oops', 'error')

with subtest('stdin'):
    child = Pyjo.IOLoop.ChildProcess.new().spawn(SORT)
    stream = child.stdin
    chunks = []
    child.stdout.on('read', lambda stream, chunk: chunks.append(chunk))
    stream.write(b'b\na\n').close_gracefully()
    wait(child)
    is_ok(b''.join(chunks), b'a\nb\n', 'input')

with subtest('stdout'):
    child = Pyjo.IOLoop.ChildProcess.new().spawn([sys.executable, '-c', 'import time; time.sleep(10)'])
    stream = child.stdout

    # Kill a process that has been quiet for 60 seconds
    child.stdout.timeout = 60
    child.stdout.on('timeout', lambda stream: child.kill())
    child.stdout.timeout = 0.1
    wait(child)
    is_ok((child.exit_code, child.signal_code), TERMINATED, 'killed')

with subtest('kill'):
    child = Pyjo.IOLoop.ChildProcess.new().spawn([sys.executable, '-c', 'import time; time.sleep(10)'])
    boolean = child.kill()
    ok(boolean, 'running')
    wait(child)
    if os.name == 'nt':
        skip('Windows has no SIGKILL', 2)
    else:
        child = Pyjo.IOLoop.ChildProcess.new().spawn([sys.executable, '-c', 'import time; time.sleep(10)'])
        boolean = child.kill(signal.SIGKILL)
        ok(boolean, 'running')
        wait(child)
        is_ok(child.signal_code, signal.SIGKILL, 'killed')

with subtest('run_p'):
    import Pyjo.Promise

    results = []
    promise = Pyjo.IOLoop.ChildProcess.new().run_p(LS)
    promise.then(lambda *values: results.extend(values)).wait()
    is_deeply_ok(results, [0, b'total 0\n', b''], 'output')
    results = []
    promise = Pyjo.IOLoop.ChildProcess.new().run_p(SORT, input=b'b\na\n', cwd='/')
    promise.then(lambda *values: results.extend(values)).wait()
    is_ok(results[1], b'a\nb\n', 'input')

    # The output of a program in a coroutine
    @Pyjo.Promise.coroutine
    async def coroutine():
        code, out, err = await Pyjo.IOLoop.ChildProcess.new().run_p(LS)
        return out

    results = []
    coroutine().then(lambda out: results.append(out)).wait()
    is_deeply_ok(results, [b'total 0\n'], 'awaited')

    # "git: exit code 128"
    results = []
    promise = Pyjo.IOLoop.ChildProcess.new().run_p(GIT, check=True)
    promise.catch(lambda e: results.append(e.message)).wait()
    is_deeply_ok(results, [f'{sys.executable}: exit code 128'], 'exception')

with subtest('Error'):
    results = []

    @Pyjo.Promise.coroutine
    async def fetch():
        try:
            await Pyjo.IOLoop.ChildProcess.new().run_p(GIT, check=True)
        except Pyjo.IOLoop.ChildProcess.Error as e:
            results.extend([e.message, e.err.decode()])

    fetch().wait()
    is_deeply_ok(results, [f'{sys.executable}: exit code 128', 'fatal: not a git repository'], 'message and error')

    e = Pyjo.IOLoop.ChildProcess.Error.new('git: exit code 128', code=128, err=b'fatal: not a git repository')
    code = e.code
    is_ok(code, 128, 'code')
    is_ok(e.signal, None, 'signal')
    out = e.out
    is_ok(out, b'', 'out')
    err = e.err
    is_ok(err, b'fatal: not a git repository', 'err')

with subtest('spawn'):
    child = Pyjo.IOLoop.ChildProcess.new()
    child = child.spawn(LS)
    wait(child)
    child = Pyjo.IOLoop.ChildProcess.new()
    child = child.spawn(
        [sys.executable, '-c', 'import os; print(os.environ["REDIRECT_STATUS"])'],
        cwd='/',
        env={'REDIRECT_STATUS': '200', **SYSTEM},
    )
    chunks = []
    child.stdout.on('read', lambda stream, chunk: chunks.append(chunk))
    wait(child)
    is_ok(b''.join(chunks).strip(), b'200', 'environment')
    if os.name == 'nt':
        skip('Windows has no sessions', 1)
    else:
        child = Pyjo.IOLoop.ChildProcess.new()
        child = child.spawn([sys.executable, '-c', 'import os; print(os.getsid(0) == os.getpid())'], detached=True)
        chunks = []
        child.stdout.on('read', lambda stream, chunk: chunks.append(chunk))
        wait(child)
        is_ok(b''.join(chunks).strip(), b'True', 'session of its own')
    child = Pyjo.IOLoop.ChildProcess.new()
    child = child.spawn([sys.executable, '-c', 'print("ok")'], stdio=['inherit', 'pipe', 'inherit'])
    chunks = []
    child.stdout.on('read', lambda stream, chunk: chunks.append(chunk))
    wait(child)
    is_ok((child.stdin, child.stderr, b''.join(chunks).strip()), (None, None, b'ok'), 'input and error inherited')

done_testing()
