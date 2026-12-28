# Start the compiler before Cargo has finished planning

**Moved into [rustc-brr](../../candidates/rustc-brr/README.md#before-the-plan), with more tests.** This is the first draft.

After an edit, Cargo reads all manifests and checks all files before it starts rustc. With `-Zearly-start`, it keeps the plan of the last build, starts
rustc for a changed crate from that, and plans as usual while rustc runs. If the new plan has the same command, it takes that process over. If not, it stops it.

It was not measured in this form. The prediction is 7% less time after an edit in uv,
and 3% in rust-analyzer (H-ce5cc686).

* `cargo.patch` goes on top of the Cargo patch of rustc-brr.
* `histories.py CARGO RUSTC [ROUNDS]` runs the same steps with and without the flag, and compares programs, messages and exit codes. It also has files that are
  saved while Cargo plans, a Cargo that is killed, two at the same time, and random edits.

Known problem: the files with the old plans stay in the target directory.
