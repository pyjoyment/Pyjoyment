# The plugin of pytest

pytest runs the test scripts too, through `Pyjo.Test.pytest_plugin`, which
`[project.entry-points.pytest11]` registers, so that pytest loads it wherever
Pyjoyment is installed, with nothing of Pyjoyment importing pytest. It is
for whoever runs `pytest` by habit, as a coding agent or the test explorer of
an IDE, not a second runner of the project: each script is one test of
pytest, which `Pyjo.Prove.run_script` runs in a process of its own, as
`Pyjo.Prove` does, not a fork of the process of pytest, whose modules,
threads and environment the script would inherit, and which Windows does not
have. pytest collects its items before it runs them, and the subtests of a
script are known only from its TAP output, so a script is not split into
tests. The wrapper of `pytest_collect_file` replaces what other plugins make
of a file of the directories of `pyjo_prove_paths`, as the module of pytest
for a `t/test_*.py`. `testpaths = ["t"]` of `pyproject.toml` makes `pytest`
without arguments run the whole suite, and pytest-xdist of the group
`pytest` runs the scripts at the same time, as `-j` of `Pyjo.Prove`, where
pytest alone runs them one after another, four times slower:

```sh
mise exec -- uv run --group pytest pytest -n 4
```

The plugin also calls `Pyjo.Test.raise_failures`, so that the functions of
`Pyjo.Test`, and with them the chains of `Pyjo.Test.Pyjo`, raise
`AssertionError` in a test of pytest: printing TAP there, the `atexit`
handler of `Pyjo.Test` would see tests without a plan and replace the exit
status of pytest with 254. A skip is `unittest.SkipTest`, which pytest and
unittest both know, so `Pyjo.Test` imports nothing of pytest. The module
variable `__tracebackhide__` of `Pyjo.Test` and `Pyjo.Test.Pyjo`, which pytest
reads from the globals of a frame too, leaves their frames out of the
traceback of a failed test. The plugin takes the environment of the scripts
when pytest starts, as the import of `Pyjo.Test.Pyjo` sets `PYJO_LOG_LEVEL`,
and imports `Pyjo.Test.Pyjo` only in the fixture `t`.

The tests of the plugin, `t/Pyjo/Test_pytest_plugin.py`,
`t/docs/Test_pytest_plugin.py` and the section of pytest of
`t/docs/guides_testing.py`, run pytest in a process of their own, and skip
without pytest, which is in the dependency group `pytest`, not in
`dependencies`. CI runs them in the job `pytest`, with the group installed by
uv, which installs the project too, so that pytest loads the plugin of its
entry point, where the tests pass `-p Pyjo.Test.pytest_plugin` without it,
and runs all the test scripts with pytest and pytest-xdist there:

```sh
mise exec -- uv run --group pytest python -m Pyjo.Prove -l t/Pyjo/Test_pytest_plugin.py t/docs/Test_pytest_plugin.py
```
