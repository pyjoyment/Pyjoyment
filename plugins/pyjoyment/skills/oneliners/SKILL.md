---
name: oneliners
description: Run one-liners of python -m Pyjo, the port of perl -Mojo -E of Mojolicious, in the shell during a session of a coding agent, with uvx and nothing to install. Use to query and convert JSON, YAML and TOML, to request a URL or an API and take one value of its response, to take elements of HTML with CSS selectors, to validate a file with a schema, to filter the output of commands as kubectl, and to try a route without a server, where python -c would need imports or curl a second program for the response. For a script that is kept, use the skill scraping or lite.
---

# One-liners

`python -m Pyjo 'CODE' ARGS...` runs Python with the functions of `Pyjo`,
each with a name of one letter, and prints the value of an expression. One
command requests, parses, selects and prints, so only the answer goes into the
context, not the whole document. It is the port of `ojo`, the one-liners of
Mojolicious, `perl -Mojo -E 'say ...'`.

## Running it

`uvx` runs it without an installation, neither in the project nor in the
system, and from its cache after the first time:

```sh
uvx -q --from Pyjoyment python -P -m Pyjo 'g("https://pyjoyment.dev").code'
```

- In a project whose `pyproject.toml` has Pyjoyment, `uv run python -m Pyjo`
  runs its version, with its other dependencies.
- The distribution is `Pyjoyment`, and `Pyjo` is its module: `pyjo` of PyPI is
  another package, so neither `uvx pyjo` nor `--with pyjo`.
- `-P` keeps the modules of the current directory out, which Python would run
  otherwise, as a `json.py` of a directory that is not trusted.
- Another distribution goes with `--with`, as `--with Pyjo-AWS`.
- The code is in single quotes of the shell, and its strings in double quotes.
- A value of the shell is an argument in `sys.argv`, never text put into the
  code, where its quotes would break or run it. `sys` needs no import.
- An expression is printed, unless it is `None`; bytes are printed as text.
  Statements, separated with `;`, print only what they `print`.

```console
$ uvx -q --from Pyjoyment python -P -m Pyjo 'c(1, 2, 3).map(lambda n: n * 2).join(", ")'
2, 4, 6
$ uvx -q --from Pyjoyment python -P -m Pyjo 'l(sys.argv[1]).query.param("q")' 'https://example.com/?q=it%27s'
it's
```

## Functions

| Function                           | What it gives                                                                                                                                  |
| ---------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------- |
| `g` `p` `w` `t` `d` `h` `o`        | response of GET, POST, PUT, PATCH, DELETE, HEAD, OPTIONS                                                                                       |
| `j(bytes)`, `j(data)`              | JSON decoded, or a dict or a list encoded                                                                                                      |
| `y(bytes)`, `y(data)`              | collection of the documents of YAML, or YAML of the data                                                                                       |
| `x(html)`                          | DOM of HTML, or of XML with its `<?xml` declaration, with `at(css)` and `find(css)`, whose elements have `text`, `all_text` and `attr("href")` |
| `f(path)`                          | file, with `slurp()`, `spew(data)`, `list_tree()`                                                                                              |
| `s()`, `s(data)`                   | standard input as bytes, or `data` written as it is                                                                                            |
| `c(*items)`, `i(iterable)`         | collection, or lazy iterator, with `map`, `grep`, `first` and `join`                                                                           |
| `u(text)`, `b(bytes)`              | string or bytes with methods, as `u(...).trim()`, `b(...).b64_decode()`, `b(...).sha256_sum()` and `b(...).url_escape()`                       |
| `l(url)`, `q(regex)`, `r(data)`    | URL, compiled regular expression, dump of the data                                                                                             |
| `z`                                | builder of schemas, as `z.object(port=z.int())`                                                                                                |
| `a(route, action)`, `n(cb, count)` | application with a route, benchmark                                                                                                            |

### Coming from Mojolicious

What works with `perl -Mojo` works here with the syntax of Python: `->` is
`.`, an option as `json => {...}` is `json={...}`, and a callback is a `lambda`
with an argument in the place of `$_`:

```perl
perl -Mojo -E 'say x("<h2>One</h2><h2>Two</h2>")->find("h2")->map("text")->join("\n")'
```

```console
$ uvx -q --from Pyjoyment python -P -m Pyjo 'x("<h2>One</h2><h2>Two</h2>").find("h2").map("text").join("\n")'
One
Two
```

- PUT is `w`, as `u` is a string of characters, and `b` is for bytes.
- `i`, `q`, `s`, `y` and `z` are not in Mojolicious.
- The value is printed without `say`, and `None`, the `undef` of Perl, prints
  nothing, not even a warning.
- `size` of a collection is an attribute, without parentheses.

## Files and the standard input

```console
$ uvx -q --from Pyjoyment python -P -m Pyjo 'j(f("config.json").slurp())["hosts"][0]'
example.com
$ uvx -q --from Pyjoyment python -P -m Pyjo 'y(f("config.yaml").slurp()).first()["name"]'
myapp
$ uvx -q --from Pyjoyment python -P -m Pyjo 'c(*j(s())["hosts"]).grep(lambda host: host.startswith("www.")).join("\n")' < config.json
www.example.com
$ uvx -q --from Pyjoyment python -P -m Pyjo 'list(j(s()))' < config.json
['name', 'port', 'hosts']
```

The last one, the keys, also as `list(j(f("config.json").slurp()))`, is the way
to see the structure of a document that is not known, before its values, instead
of a guess at its keys.

Converted, from YAML to JSON and back, and from TOML, whose module has no
function of one letter:

```console
$ uvx -q --from Pyjoyment python -P -m Pyjo 'j(y(s()).first())' < config.yaml
{"name":"myapp","port":"3000","hosts":["example.com","www.example.com"]}
$ uvx -q --from Pyjoyment python -P -m Pyjo 'y(j(s()))' < config.json
name: myapp
port: '3000'
hosts:
  - example.com
  - www.example.com
$ uvx -q --from Pyjoyment python -P -m Pyjo 'import Pyjo.TOML; s(j(Pyjo.TOML.load(s())["project"]))' < pyproject.toml
{"name":"myapp","dependencies":["Pyjoyment"]}
```

Validated, with the JSON Pointer of each invalid value. The result is true for a
document that is valid, which prints an empty line, and false for one that is
not, so the exit status is `not` of it:

```sh
uvx -q --from Pyjoyment python -P -m Pyjo 'res = z.object(port=z.int()).validate(j(s())); print(res); sys.exit(not res)' < config.json
```

```console
$ uvx -q --from Pyjoyment python -P -m Pyjo 'z.object(port=z.int()).validate(y(f("config.yaml").slurp()).first())'
/port: Expected integer - got string.
```

Written to a file, whose path `spew` returns and the one-liner prints, not its
content:

```console
$ uvx -q --from Pyjoyment python -P -m Pyjo 'f("hosts.json").spew(j(j(f("config.json").slurp())["hosts"]))'
hosts.json
$ uvx -q --from Pyjoyment python -P -m Pyjo 'f("hosts.json").slurp()'
["example.com","www.example.com"]
```

## HTML

`text` is the text of the element itself, `all_text` with the one of its
descendants, and both, as `attr`, work as in `Mojo::DOM`:

```console
$ uvx -q --from Pyjoyment python -P -m Pyjo 'x(s()).find("a[href]").map(lambda a: a.attr("href") + " " + a.all_text).join("\n")' < page.html
/a First
/b Second one
$ uvx -q --from Pyjoyment python -P -m Pyjo 'x(s()).find("a[href]").map("attr", "href").to_list()' < page.html
['/a', '/b']
```

## The output of commands

```console
$ kubectl get pods -A -o json | uvx -q --from Pyjoyment python -P -m Pyjo 'c(*j(s())["items"]).grep(lambda p: p["status"]["phase"] != "Running").map(lambda p: p["metadata"]["name"]).join("\n")'
myapp-7d4b9c8f6d-x2k9p
$ kustomize build . | uvx -q --from Pyjoyment python -P -m Pyjo 'y(s()).compact().map(lambda d: d["kind"] + "/" + d["metadata"]["name"]).join("\n")'
Service/myapp
Deployment/myapp
```

`compact()` leaves out the empty documents, `None`, that `helm` and `kustomize`
can print. A log of JSON Lines is a document for each line, and `None` for a
line that is not JSON:

```console
$ uvx -q --from Pyjoyment python -P -m Pyjo 'c(*s().splitlines()).map(j).compact().grep(lambda d: d["level"] == "error").map(lambda d: d["route"]).uniq().join("\n")' < app.jsonl
/orders
/pay
```

## Requests

```console
$ uvx -q --from Pyjoyment python -P -m Pyjo 'g("https://pyjoyment.dev").dom().at("title").text'
Pyjoyment
$ uvx -q --from Pyjoyment python -P -m Pyjo 'g("https://pypi.org/pypi/Pyjoyment/json").json("/info/name")'
Pyjoyment
$ uvx -q --from Pyjoyment python -P -m Pyjo 'p("https://httpbin.org/post", {"Accept": "application/json"}, json={"a": 1}).json("/json")'
{'a': 1}
$ uvx -q --from Pyjoyment python -P -m Pyjo 'res = g(sys.argv[1]); print(res.code, res.message)' https://pyjoyment.dev/missing
404 Not Found
```

- `json("/a/0/b")` takes a JSON Pointer, and gives `None` for a value that is
  not there. A dict that `j` gives has no Pointers, only its keys.
- A response has `code`, `message`, `is_success`, `text`, `body`, `dom()`,
  `json()` and `headers`, as `headers.location`, `headers.content_type` or
  `headers.header("X-Name")`.
- Ten redirects are followed; `PYJO_MAX_REDIRECTS=0` before the command shows the
  redirect itself.
- `CERTIFICATE_VERIFY_FAILED` of a public site that `curl` opens means that the
  list of CAs of the system lacks one: `SSL_CERT_FILE=` with the path of another
  list before the command.
  `PYJO_INSECURE=1` is for a local server only, never with a token.
- A token comes from the environment, not from the command line:
  `import os; print(g(sys.argv[1], {"Authorization": "Bearer " + os.environ["TOKEN"]}).code)`.
- Many requests at the same time are a script, which the skill `scraping` has.

## A route without a server

```console
$ uvx -q --from Pyjoyment python -P -m Pyjo 'a("/", {"json": {"hello": "world"}}).start()' get /
{"hello":"world"}
```

An application that exists has the same command: `python app.py get /path`,
and `python app.py eval -v 'app.home'` for its objects.

## Mistakes

A one-liner can print nothing, or a false result, and still exit with `0`:

- `j` gives `None` for JSON that is not valid, and `None` is not printed, while
  an index of it, as `j(s())["items"]`, fails with
  `TypeError: 'NoneType' object is not subscriptable`, and a validation says
  `/: Expected object - got null.`. When the answer decides something,
  `import Pyjo.JSON; print(Pyjo.JSON.decode_json(s()))` raises an exception
  instead. `y` always raises one.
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
- `u(text).url_escape()` escapes the code points, not UTF-8, so a letter as `ż`
  is wrong without an error: `b(text).url_escape()`, and `b` for `url_unescape`
  too.
- A collection is printed as `Pyjo.Collection.new(1, 2)`: `join("\n")`, or
  `j(...)` of its `to_list()`. `[print(n) for n in ...]` prints a list of `None`
  after its output: `for n in ...: print(n)`.
- `y(...)` is a collection, also of one document: `first()`.
- YAML that is loaded and dumped loses its comments and its layout, and JSON its
  layout, with `/` as `\/`: change a file of a repository with an edit of its
  text.
- Modules of `Pyjo` need an import, as `import Pyjo.TOML; ...`, which makes the
  code statements, so `print` the result.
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
