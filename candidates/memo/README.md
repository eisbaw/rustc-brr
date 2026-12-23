# What a per-function store could reuse

Measurements behind the memoization hypothesis in Hyp (`hyp search "content-addressed store"`). There is no store yet.

* `reuse.rs REPO COMMITS` walks real commits and reports how much function text
  the parent commit already had. It needs a rustc that ships its compiler
  libraries. Link it the way `../edit-only/build.sh` does.
* `dup.py TARGET/debug` reports how much machine code in one build is the same
  function compiled again, ignoring hashes in symbol names.

`reuse.rs` compares only the text of each function, not the interfaces a real
key must cover, so its hit rate is an upper bound.
