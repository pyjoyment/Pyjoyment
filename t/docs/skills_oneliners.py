import Pyjo.File
import Pyjo.JSON
import Pyjo.YAML

from Pyjo.Test import *

import importlib
import os
import re
import sys


# The one-liners of plugins/pyjoyment/skills/oneliners/SKILL.md, each command of its console blocks with the output that
# follows it, which uvx runs with Pyjoyment of PyPI, and the test with the one of the checkout, with the files of the guide of the one-liners and its mock of the remote services
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'lib'))
OneLiner = importlib.import_module('OneLiner')
Skills = importlib.import_module('Skills')

EXAMPLES = Pyjo.File.curfile().dirname().dirname().sibling('docs', 'guides', 'oneliners')
CONFIG = EXAMPLES.child('config.yaml').slurp('UTF-8')


def pod(name, phase):
    return {'metadata': {'name': name}, 'status': {'phase': phase}}


# What the commands of the pipes print
STDIN = {
    'kubectl get pods -A -o json': Pyjo.JSON.to_json(
        {'items': [pod('myapp-7d4b9c8f6d-q8w4z', 'Running'), pod('myapp-7d4b9c8f6d-x2k9p', 'Pending')]}
    ),
    'kustomize build .': Pyjo.YAML.dump_all(
        [{'kind': 'Service', 'metadata': {'name': 'myapp'}}, {'kind': 'Deployment', 'metadata': {'name': 'myapp'}}]
    ),
}

dir = Pyjo.File.tempdir()
dir.child('config.yaml').spew(CONFIG, 'UTF-8')
dir.child('config.json').spew(Pyjo.JSON.encode_json(Pyjo.YAML.load(CONFIG)))
dir.child('page.html').spew(
    '<ul><li><a href="/a">First</a></li><li><a href="/b">Second <b>one</b></a></li></ul>', 'UTF-8'
)
dir.child('pyproject.toml').spew('[project]\nname = "myapp"\ndependencies = ["Pyjoyment"]\n', 'UTF-8')


def run(command):
    command = command.replace('uvx -q --from Pyjoyment python', 'python')
    returncode, terminal, _ = OneLiner.run(command, dir.to_str(), STDIN)
    return returncode, terminal.rstrip('\n')


commands = [
    (command, output.rstrip('\n'))
    for block in Skills.blocks('oneliners', 'console')
    for command, output in re.findall(r'^\$ (.+)\n((?:(?!\$ ).*\n)*)', block, re.M)
]
ok(commands, 'commands')
for command, output in commands:
    is_deeply_ok(run(command), (0, output), command)

# What the section Mistakes says of a one-liner that goes wrong without an error, or with one
with subtest('Mistakes'):
    dir.child('bad.json').spew('{bad')
    is_deeply_ok(run("python -m Pyjo 'j(s())' < bad.json"), (0, ''), 'invalid JSON prints nothing')
    status, terminal = run("""python -m Pyjo 'j(s())["items"]' < bad.json""")
    is_ok(status, 1, 'index of invalid JSON fails')
    like_ok(terminal, r"TypeError: 'NoneType' object is not subscriptable", 'right error')
    status, terminal = run("python -m Pyjo 'import Pyjo.JSON; print(Pyjo.JSON.decode_json(s()))' < bad.json")
    is_ok(status, 1, 'decode_json fails')
    like_ok(terminal, r'ValueError: Malformed JSON', 'right error')
    is_ok(run("python -m Pyjo 'y(s())' < bad.json")[0], 1, 'invalid YAML fails')
    is_deeply_ok(run("python -m Pyjo 'g(sys.argv[1]).json()' https://example.com/no"), (0, ''), 'no JSON of a 404')
    is_ok(run("python -m Pyjo 'sys.exit(not g(sys.argv[1]).is_success)' https://example.com/no")[0], 1, 'exit status')
    is_ok(run("python -m Pyjo 'sys.exit(not g(sys.argv[1]).is_success)' https://example.com/")[0], 0, 'success')
    schema = next(command for command in Skills.blocks('oneliners', 'sh') if 'z.object' in command).strip()
    is_deeply_ok(run(schema), (1, '/port: Expected integer - got string.'), 'exit status of an invalid document')
    is_deeply_ok(run(schema.replace('int()', 'string()')), (0, ''), 'exit status of a valid document')
    is_ok(run("python -m Pyjo 'print(j(dict(a=1)))'")[1], """b'{"a":1}'""", 'bytes of print')
    is_ok(run("python -m Pyjo 'dict(a=1)'")[1], "{'a': 1}", 'dict of Python')

done_testing()
