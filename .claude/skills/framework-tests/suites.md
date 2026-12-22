# Suites and libraries of others

The schemas of `Pyjo.JSON.Schema` are compared with the ones of the libraries
that its two forms follow: `t/servers/JSON_Schema_pydantic.py` with pydantic,
for the type hints, and `t/Pyjo/JSON_Schema_zod.py` with `z.toJSONSchema()`
of zod, for the builder, whose code in JavaScript runs on the Node.js of
`mise.toml`, with zod of the `devDependencies` of `package.json`, which
`npm ci --ignore-scripts` installs, as the job of CI on the Python of
`mise.toml` does; without it, the test is skipped. A difference of a library,
as the bounds of the safe integers of JavaScript that zod gives an integer, is
left out by a normalization with a comment of its own, so that a new one fails
the test. A major release of zod needs no approval in the Dependency
Dashboard, as the test checks it.

The validation of `Pyjo.JSON.Schema` runs the official test suite of JSON
Schema, JSON-Schema-Test-Suite, for draft 2020-12, in
`t/Pyjo/JSON_Schema_suite.py`, from the files of the suite in `node_modules`,
which the same `npm ci` installs, so that the repository does not keep a copy
of them; without it, the test is skipped. The suite is not on npm, so the
`devDependencies` take it from its repository of GitHub, at a commit, not at
a tag: the tags of the suite, as `Test-JSON-Schema-Acceptance-1.039`, are not
versions that the manager of npm of Renovate updates, which skips them as an
unversioned reference, and a commit is a digest that it updates to the last
commit of the suite, with `package-lock.json`. The test lists the files and
the cases that it leaves out with the reason, as the keywords that the
validation does not support, and fails when a case that it leaves out passes,
so that a newer suite tells what the list can lose.

The decoder of `Pyjo.HTTP2.HPACK` reads the corpus of hpack-test-case, the
header lists that the encoders of other implementations wrote, and its encoder
writes the ones of `raw-data` again, in `t/Pyjo/HTTP2_HPACK_suite.py`. npm
installs no repository without `package.json`, which the corpus has not, and
the repository would keep 28 MB of it, so the test downloads the archive of a
commit of the corpus from GitHub, with `TEST_ONLINE`, and reads it in memory;
the corpus has not changed for years, so the commit is pinned in the test.
