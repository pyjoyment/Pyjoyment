---
name: upstream-sync
description: Synchronize Pyjoyment with a newer release of Mojolicious, from the new tag to the closed issue, with the inventory of its changes, the check of each one against Pyjoyment by a script, the issue of the release, the pull requests in their order, the bump of MOJOLICIOUS_VERSION, and the issues of the upstream and of its bugs. Use when Mojolicious has a new release, when Renovate opens the pull request of it, or to see what is new upstream. The port of a single change is the skill porting.
---

# Synchronizing with Mojolicious

This is the work around a release of Mojolicious: what has changed, what of it
Pyjoyment needs, in which pull requests it comes, and what is updated at the
end. How a change is ported, with its tests first, its markers and its
translations, is the skill [porting](../porting/SKILL.md): read it too.

`OLD` below is `MOJOLICIOUS_VERSION` of `.versions.env`, the release that
Pyjoyment is synchronized with, and `NEW` the release to come.

## What tracks the upstream

- The issue **Upstream: changes of Mojolicious after the target version** stays
  open. It has the target, the releases that are synchronized, and the commits
  after the newest release.
- **An issue of its own for each release** has the detailed list and the plan.
- The issue **Mojolicious bugs found while porting** collects the bugs of
  Mojolicious itself.
- Renovate opens a pull request with the label `upstream` for a new tag, which
  bumps `.versions.env`. It is never merged alone: the last pull request of the
  synchronization has the bump, and Renovate then closes its own.
- The [discussions of the category Skills](https://github.com/pyjoyment/Pyjoyment/discussions/categories/skills)
  have the pitfalls that earlier synchronizations have shown. Read them before
  the port.

## 1. The inventory

Clone Mojolicious outside of the repository, or add a worktree of the tag to a
clone that has work in progress:

```sh
git -C mojo fetch --tags origin main
git -C mojo worktree add ../mojo-NEW vNEW
git -C mojo log --oneline vOLD..vNEW
git -C mojo diff --stat vOLD vNEW -- lib t
git -C mojo show vNEW:Changes | head -80
git -C mojo log --oneline vNEW..origin/main
```

- Take each entry of `Changes`, and then read the whole diff of `lib` and `t`,
  as `Changes` does not name everything.
- Look at `main` after the tag for a follow-up of the same change. What is not
  released yet waits for its release, except for a security fix.
- Look for what has no counterpart in the diff: a change of the server or of
  the user agent often concerns HTTP/2, ASGI, WSGI, FastCGI and Lambda of
  Pyjoyment, which Mojolicious does not have.

## 2. The check of each change

Do not take the list for work to do. Pyjoyment often has the behaviour already,
or a bug of Perl that Python cannot have. For each entry, write a short script
that shows the old behaviour, and run it on `Pyjo.Reactor.Asyncio` and on
`Pyjo.Reactor.Poll`. An entry gets one of these:

- **affected**: a script has shown the behaviour in Pyjoyment;
- **code**: read from the code, not run;
- **to check**: not known yet, or the script has not shown it.

Keep the scripts until the end: the same ones show that the fix works. A script
that shows nothing proves nothing until it is known to show the bug, as with
the Perl of `OLD`.

A security change also needs the question of what Python adds to it, as `int`
that takes `1_0` and `+3` for a `Content-Length`, or a regular expression that
is slow in Python only.

## 3. The issue of the release

Its title names the release and its subject, and its body has:

1. `Part of #N` of the issue of the upstream, the range of the tags, the commit
   of Pyjoyment that was checked, and the meaning of the words above.
2. The plan, a checklist of the pull requests.
3. The changes, grouped by subject, security first, each with its word, the
   behaviour, and the module of Pyjoyment. An item that Pyjoyment does not need
   is ticked at once, with the reason.
4. What comes after the release, for the next one.

Tick an item only once its pull request is merged. Where Pyjoyment could go
another way than Mojolicious, as with the cancellation of coroutines, ask the
maintainer before the port, and write the decision down in the issue.

A vulnerability that the upstream has not published does not go into a public
issue or pull request. One that its release has published can.

## 4. The pull requests

One pull request for each part of the plan, in this order, each merged before
the next one, or as a stack:

1. The security fixes, which do not wait for the rest, nor for the release.
2. The bugs.
3. The changes and the new features.
4. The guides and the skills of `plugins/pyjoyment`, with the bump of
   `MOJOLICIOUS_VERSION`.

- Each has `Part of #N` of the issue of the release, and the last one
  `Closes #N`. Each has the milestone of the next release of Pyjoyment.
- The description says what differs from Mojolicious, as the markers
  `# Unlike Mojolicious:` do in the code.
- A bug that comes to light in a module below goes into a commit of its own, as
  anywhere in Pyjoyment.
- An example of a guide with a new API is a file that the test of the guide
  runs. A new idiom goes to the skill `mojolicious` of the plugin too.

## 5. The names of the release

A module or a guide that takes a change names `NEW` in its "See also", in the
link and in the text after it. One that takes nothing keeps its release. This
finds the ones where the two differ:

```sh
perl -0777 -ne 'while (/blob\/v(9\.\d+)\/[^>]*>`_{1,2}\s+of\s+Mojolicious\s+(9\.\d+)/g) { print "$ARGV: link $1, text $2\n" if $1 ne $2 }' $(git ls-files '*.py' '*.rst')
```

## 6. The checks

- For each pull request, the whole suite on both reactors, Trunk and Sphinx, as
  `AGENTS.md` says, and `t/servers` for a change of a server, of a transaction
  or of the content.
- After the last one, a short check of the distributions, as the reactors, on
  the current Python only: their own tests, and the suite of Pyjoyment on each
  reactor, with the checkout of Pyjoyment:

  ```sh
  # In the checkout of a distribution
  mise exec -- uv run --with-editable ../Pyjoyment python -m Pyjo.Prove -l --timeout 60 --capture-stderr -r t
  # In the checkout of Pyjoyment
  PYJO_REACTOR=Pyjo.Reactor.Uvloop mise exec -- uv run --project ../Pyjo-Reactor-Uvloop --with-editable . \
    python -m Pyjo.Prove -l -j 4 --timeout 120 --capture-stderr --stderr-lines 1000 -r t
  ```

  Every Python, the free-threaded build, Linux and Windows wait for the release
  of Pyjoyment, when the workflow Tests of each distribution runs with the input
  `pyjoyment-ref`.

## 7. The end

- The issue of the release: everything is ticked, and it is closed.
- The issue of the upstream: the new target, the release under "Synchronized"
  with its pull requests, the commits after `NEW`, and the date and the commit
  of the last check.
- The issue of the bugs of Mojolicious: run the command of each open item
  against `NEW`. Tick what is fixed, with the commit, say what is fixed in part,
  and what could not be run. A fix of the upstream may also make a marker
  `# Unlike Mojolicious:` obsolete: compare them with the diff.
- A new bug of Mojolicious goes there too, with a command in Perl. Reporting it
  is a decision of the maintainer, and a security one goes the private way of
  `SECURITY.md` of Mojolicious.
- The pull request of Renovate has closed itself.
- A pitfall that the next port would meet again goes to `translations.md` of
  the skill `porting` when it is a translation, or to the discussions of the
  category Skills.
