import Pyjo.UserAgent
import Pyjoyment

import os
import shlex
import subprocess
import sys
import tomllib


# python -m Pyjo for the one-liners of the guides, whose remote services an application in the process of the one-liner
# answers, as the tests do not use the network: the user agent of the functions requests its own server, with the host
# of the remote service as the Host header
ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..')
with open(os.path.join(ROOT, 'pyproject.toml'), 'rb') as f:
    PROJECT = tomllib.load(f)['project']

EXAMPLE = """<!doctype html><html lang=en><head><meta charset=utf-8><title>Example Domain</title></head><body>
<p>This domain is for use in documentation examples without needing permission.</p></body></html>
"""

# The signature of a PNG file, whose CRLF and LF a write in text mode on Windows would change
PNG = b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR'

MOJOLICIOUS = '<html><head><title>Mojolicious - Perl real-time web framework</title></head><body></body></html>'

mock = Pyjoyment.new()
mock.log.level = 'fatal'


@mock.routes.any('/*rest', {'rest': ''})
def remote(c):
    host, path = c.req.headers.host, c.req.url.path.to_str()
    if host == 'example.com' and path == '/':
        return c.render(data=EXAMPLE.encode(), format='html')
    if host == 'pyjoyment.dev' and path == '/':
        return c.render(data=b'<html><head><title>Pyjoyment</title></head><body></body></html>', format='html')
    if host == 'mojolicious.org' and path == '/':
        return c.render(data=MOJOLICIOUS.encode(), format='html')
    if host == 'mojolicious.org' and path == '/mojo/logo-white.png':
        return c.render(data=PNG, format='png')
    if host == 'pypi.org' and path == '/pypi/Pyjoyment/json':
        info = {
            'name': PROJECT['name'],
            'requires_python': PROJECT['requires-python'],
            'project_urls': dict(sorted(PROJECT['urls'].items())),
        }
        return c.render(json={'info': info})
    if host == 'httpbin.org' and path == '/post':
        return c.render(json={'json': c.req.json()})
    c.render(text='Not Found', status=404)


def prepare(ua, tx):
    url = tx.req.url
    if url.is_abs:
        tx.req.headers.host = url.host
        url.scheme = url.host = url.port = None


def setup():
    ua = Pyjo.UserAgent.singleton
    ua.server.app = mock
    ua.on('prepare', prepare)


def main(argv):
    # Not imported by sitecustomize, before python -m Pyjo runs it
    import Pyjo.__main__

    setup()
    Pyjo.__main__.main(argv)


# A command of the documentation, as the shell runs it, in a process of its own: the command of a pipe gives the standard
# input of its text in producers, and the variables before python -m Pyjo its environment. The result is the exit status,
# what the terminal shows and the standard error, or None for another command
def run(command, cwd, producers):
    stdin = b''
    if ' | ' in command:
        producer, command = command.split(' | ', 1)
        stdin = producers[producer].encode()
    args = shlex.split(command)
    env = {k: v for k, v in os.environ.items() if k not in ('PYJO_LOG_LEVEL', 'PYJO_MODE')}
    # What the terminal shows is compared as a whole, where the debug mode of asyncio, as of PYTHONDEVMODE, would log a
    # callback that is slow on a busy computer
    env |= {'PYTHONPATH': ROOT, 'PYJO_PROXY': '0', 'PYJO_ASYNCIO_SLOW_CALLBACK': '60'}
    while '=' in args[0]:
        name, value = args.pop(0).split('=', 1)
        env[name] = value

    # The redirections of the shell, of the standard input from a file and of the standard output to one, as bytes
    stdout = None
    while len(args) > 2 and args[-2] in ('<', '>'):
        if args[-2] == '<':
            with open(os.path.join(cwd, args[-1]), 'rb') as handle:
                stdin = handle.read()
        else:
            stdout = args[-1]
        del args[-2:]
    if args[:3] != ['python', '-m', 'Pyjo']:
        return None
    result = subprocess.run(
        [sys.executable, __file__, *args[3:]], capture_output=True, env=env, cwd=cwd, input=stdin, timeout=60
    )
    if stdout is not None:
        with open(os.path.join(cwd, stdout), 'wb') as handle:
            handle.write(result.stdout)

    # What the terminal shows, the standard output that is not redirected and the standard error, with the line breaks
    # of print, which are CRLF on Windows
    terminal = (b'' if stdout is not None else result.stdout) + result.stderr
    return result.returncode, terminal.decode().replace('\r\n', '\n'), result.stderr.decode(errors='replace')


# A one-liner with its code, and without it a helper module, which the harness runs as every file of t
if __name__ == '__main__':
    if sys.argv[1:]:
        main(sys.argv[1:])
    else:
        from Pyjo.Test import plan

        plan(skip_all='helper module, not a test')
