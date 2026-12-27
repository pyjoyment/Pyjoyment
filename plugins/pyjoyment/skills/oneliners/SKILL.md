---
name: oneliners
description: Run one-liners of python -m Pyjo in the shell during a session of a coding agent. Use to query and convert JSON, YAML and TOML, to request a URL or an API and take one value of its response, to take elements of HTML with CSS selectors, to validate a file with a schema, to filter the output of commands as kubectl, and to try a route without a server, where python -c would need imports or curl a second program for the response, when Pyjoyment is installed or uv can run it. For a script that is kept, use the skill scraping or lite.
---

# One-liners

`python -m Pyjo 'CODE' ARGS...` runs Python with the functions of `Pyjo`,
each with a name of one letter, and prints the value of an expression. One
command requests, parses, selects and prints, so only the answer goes into the
context, not the whole document.

## Running it

```sh
# In a project that has Pyjoyment, with its environment
uv run python -m Pyjo 'g("https://example.com").code'

# Anywhere else, without installing it nor the project of the directory
uvx --from Pyjoyment python -m Pyjo 'g("https://example.com").code'
```

- The code is in single quotes of the shell, and its strings in double quotes.
- A value of the shell is an argument in `sys.argv`, never text put into the
  code, where its quotes would break or run it. `sys` needs no import.
- An expression is printed, unless it is `None`; bytes are printed as text.
  Statements, separated with `;`, print only what they `print`.

```console
$ python -m Pyjo 'c(1, 2, 3).map(lambda n: n * 2).join(", ")'
2, 4, 6
$ python -m Pyjo 'l(sys.argv[1]).query.param("q")' 'https://example.com/?q=it%27s'
it's
$ python -m Pyjo 'import datetime; print(datetime.date(2026, 1, 31).isoformat())'
2026-01-31
```

## Functions

| Function                           | What it gives                                                        |
| ---------------------------------- | -------------------------------------------------------------------- |
| `g` `p` `w` `t` `d` `h` `o`        | response of GET, POST, PUT, PATCH, DELETE, HEAD, OPTIONS             |
| `j(bytes)`, `j(data)`              | JSON decoded, or a dict or a list encoded                            |
| `y(bytes)`, `y(data)`              | collection of the documents of YAML, or YAML of the data             |
| `x(html)`                          | DOM of HTML or XML, with `at(css)` and `find(css)`                   |
| `f(path)`                          | file, with `slurp()`, `spew(data)`, `list_tree()`                    |
| `s()`, `s(data)`                   | standard input as bytes, or `data` written as it is                  |
| `c(*items)`, `i(iterable)`         | collection, or lazy iterator, with `map`, `grep`, `first` and `join` |
| `u(text)`, `b(bytes)`              | string or bytes with methods, as `trim()` and `b64_decode()`         |
| `l(url)`, `q(regex)`, `r(data)`    | URL, compiled regular expression, dump of the data                   |
| `z`                                | builder of schemas, as `z.object(port=z.int())`                      |
| `a(route, action)`, `n(cb, count)` | application with a route, benchmark                                  |

## Files and the standard input

```console
$ python -m Pyjo 'j(f("config.json").slurp())["hosts"][0]'
example.com
$ python -m Pyjo 'y(f("config.yaml").slurp()).first()["name"]'
myapp
$ python -m Pyjo 'c(*j(s())["hosts"]).grep(lambda host: host.startswith("www.")).join("\n")' < config.json
www.example.com
$ python -m Pyjo 'list(j(s()))' < config.json
['name', 'port', 'hosts']
```

The last one, the keys, is the way to see the structure of a big document
before its values.

Converted, from YAML to JSON and back, and from TOML, whose module has no
function of one letter:

```console
$ python -m Pyjo 'j(y(s()).first())' < config.yaml
{"name":"myapp","port":"3000","hosts":["example.com","www.example.com"]}
$ python -m Pyjo 'y(j(s()))' < config.json
name: myapp
port: '3000'
hosts:
  - example.com
  - www.example.com
$ python -m Pyjo 'import Pyjo.TOML; s(j(Pyjo.TOML.load(s())["project"]))' < pyproject.toml
{"name":"myapp","dependencies":["Pyjoyment"]}
```

Validated, with the JSON Pointer of each invalid value:

```console
$ python -m Pyjo 'z.object(port=z.int()).validate(y(f("config.yaml").slurp()).first())'
/port: Expected integer - got string.
```

## The output of commands

```console
$ kubectl get pods -A -o json | python -m Pyjo 'c(*j(s())["items"]).grep(lambda p: p["status"]["phase"] != "Running").map(lambda p: p["metadata"]["name"]).join("\n")'
myapp-7d4b9c8f6d-x2k9p
$ kustomize build . | python -m Pyjo 'y(s()).map(lambda d: d["kind"] + "/" + d["metadata"]["name"]).join("\n")'
Service/myapp
Deployment/myapp
```

## Requests

```console
$ python -m Pyjo 'g("https://example.com").dom().at("title").text'
Example Domain
$ python -m Pyjo 'g("https://pypi.org/pypi/Pyjoyment/json").json("/info/name")'
Pyjoyment
$ python -m Pyjo 'p("https://httpbin.org/post", {"Accept": "application/json"}, json={"a": 1}).json("/json")'
{'a': 1}
$ python -m Pyjo 'res = g(sys.argv[1]); print(res.code, res.message)' https://example.com/missing
404 Not Found
```

- `json("/a/0/b")` takes a JSON Pointer, and gives `None` for a value that is
  not there. A dict that `j` gives has no Pointers, only its keys.
- Ten redirects are followed; `PYJO_MAX_REDIRECTS=0` shows the redirect
  itself. `PYJO_INSECURE=1` accepts the certificate of a local server.
- A token comes from the environment, not from the command line:
  `import os; print(g(url, {"Authorization": "Bearer " + os.environ["TOKEN"]}).code)`.
- The command `pyjo get` does the same for one request and takes a selector or
  a JSON Pointer:

```sh
uvx --from Pyjoyment pyjo get https://example.com title text
uvx --from Pyjoyment pyjo get https://pypi.org/pypi/Pyjoyment/json /info/version
```

## A route without a server

```console
$ python -m Pyjo 'a("/", {"json": {"hello": "world"}}).start()' get /
{"hello":"world"}
```

An application that exists has the same command: `python app.py get /path`,
and `python app.py eval -v 'app.home'` for its objects.

## Mistakes

A one-liner can print nothing, or a false result, and still exit with `0`:

- `j` gives `None` for JSON that is not valid, and `None` is not printed. When
  the answer decides something, `import Pyjo.JSON` and
  `print(Pyjo.JSON.decode_json(s()))` raise an exception instead. `y` always
  raises one.
- An error of HTTP, as 404, is a response, not an exception, and its `json()`
  is the JSON of the error, or `None` for a page of HTML. A refused connection
  or a timeout raises one.
- A condition is printed as `False`. For the exit status of a script:
  `sys.exit(not g(sys.argv[1]).is_success)`.
- No output means `None`: look at the keys, or at `res.code`, before
  concluding that a value does not exist.

Others:

- `j(data)` encodes only a dict or a list, and gives bytes, which an
  expression prints as JSON, but `print(j(data))` as `b'...'`: write them with
  `s(j(data))`.
- A dict is printed as Python, with single quotes, which is not JSON for the
  next program: `j(...)` around it.
- `y(...)` is a collection, also of one document: `first()`.
- YAML that is loaded and dumped loses its comments and its layout: change a
  file of a repository with an edit of its text.
- Modules of `Pyjo` need an import, as `import Pyjo.TOML; ...`, which makes the
  code statements, so `print` the result.
- A file of the current directory with the name of a module of the standard
  library, as `json.py`, hides it: `python -P -m Pyjo`.
- `uv run --with Pyjoyment` installs the project of the directory first, which
  `uvx --from Pyjoyment` does not.
- `s()` waits for the end of the standard input, so without a pipe or `<` it
  can hang.
- A one-liner with a loop or a third statement is easier to read, and to
  repeat, as a script in a temporary directory.

## Documentation

- One-liners: https://pyjoyment.readthedocs.io/en/stable/guides/oneliners.html
- Pyjo, all the functions: https://pyjoyment.readthedocs.io/en/stable/api/Pyjo.html
- Pyjo.Collection: https://pyjoyment.readthedocs.io/en/stable/api/Pyjo_Collection.html
- Pyjo.JSON.Schema: https://pyjoyment.readthedocs.io/en/stable/api/Pyjo_JSON_Schema.html
