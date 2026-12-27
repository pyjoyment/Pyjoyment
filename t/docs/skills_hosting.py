import Pyjo.File

from Pyjo.Test import *

import importlib
import os
import re
import subprocess
import sys


# The generators of plugins/pyjoyment/skills/hosting/SKILL.md on an application of one script with the plugin Health, and
# the options of the generators that the skill names, which their usages have
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'lib'))
Skills = importlib.import_module('Skills')

root = Pyjo.File.curfile().dirname().dirname().dirname()
env = dict(os.environ)
env['PYTHONPATH'] = os.pathsep.join([root.to_str(), *filter(None, [env.get('PYTHONPATH')])])
env['PYJO_LOG_LEVEL'] = 'fatal'

skill = Skills.read('hosting')
commands = '\n'.join(Skills.blocks('hosting', 'sh')).replace('\\\n', ' ').split('\n')

tmp = Pyjo.File.tempdir()
tmp.child('app.py').spew("""from Pyjoyment.Lite import *

plugin('Health')


@get('/')
def index(c):
    c.render(text='Hello')


app.start()
""")


def run(*args):
    p = subprocess.run([sys.executable, *args], cwd=tmp.to_str(), env=env, capture_output=True, text=True, timeout=60)
    return p.stdout, p.returncode


def usage(generator):
    stdout, status = run('app.py', 'generate', generator, '--help')
    is_ok(status, 0, f'usage of generate {generator}')
    return stdout


# The commands "generate" of the skill, in their order, but for the ones of lambda-zip, which download Python, and of an
# image that is not the one of a server
with subtest('Generators'):
    generators = [c.split('#')[0].split()[1:] for c in commands if c.startswith('python app.py generate ')]
    for args in generators:
        if 'lambda' in ' '.join(args):
            continue
        stdout, status = run(*args)
        is_ok(status, 0, ' '.join(args[1:]))
    ok(os.path.isfile(tmp.child('pyproject.toml').to_str()), 'pyproject.toml')
    dockerfile = tmp.child('Dockerfile').slurp().decode()
    like_ok(dockerfile, r'CMD \["python", "app.py", "prefork"\]', 'prefork')
    like_ok(dockerfile, r'HEALTHCHECK .*/livez', 'HEALTHCHECK of /livez')
    for name in ('base/kustomization.yaml', 'dev/kustomization.yaml', 'prod/kustomization.yaml'):
        ok(os.path.isfile(tmp.child('kubernetes', *name.split('/')).to_str()), f'kubernetes/{name}')
    like_ok(tmp.child('kubernetes', 'base', 'probes.yaml').slurp().decode(), r'/readyz', 'readiness probe')

with subtest('Options'):
    for generator, options in {
        'dockerfile': ('--compress', '--graceful-timeout', '--port', '--target', '--user'),
        'kubernetes': ('--grace-period', '--host-path', '--image', '--liveness-probe', '--management-port'),
        'lambda-zip': ('--function-only', '--layer-package'),
    }.items():
        help = usage(generator)
        for option in options:
            like_ok(help, rf'(?m)^ +(?:-\w, )?{option}\b', f'{option} of {generator}')
    like_ok(usage('cloud-run-source'), r'^Usage:', 'generate cloud-run-source')

# The unit of systemd starts a server that the application has, on the variables of its environment
with subtest('Unit of systemd'):
    (unit,) = Skills.blocks('hosting', 'ini')
    command = re.search(r'^ExecStart=\S+/python (.+)$', unit, re.M)[1].split()
    stdout, status = run(*command, '--help')
    is_ok(status, 0, ' '.join(command))
    for name in re.findall(r'\b(PYJO_[A-Z_]+)=', unit):
        ok(name in {'PYJO_LISTEN', 'PYJO_MODE', 'PYJO_REVERSE_PROXY'}, name)

# Each section that the table leads to
with subtest('Sections'):
    for title in (
        'The public image',
        'An image of its own',
        'Kubernetes',
        'Google Cloud Run',
        'AWS Lambda',
        'A machine',
    ):
        like_ok(skill, rf'(?m)^## {title}$', title)

done_testing()
