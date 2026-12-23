# Where an edit and rebuild spends its time

Stock rustc on a [ripgrep](https://github.com/BurntSushi/ripgrep) checkout on
GX10. Each script edits one function body and rebuilds. Run them from a
directory next to the checkout, inside a Nix shell with cargo, rustc and the
linkers named in the script.

| Script | Question |
| --- | --- |
| `devloop.py` | Clean, unchanged and edited builds at three crate depths |
| `devprofile.py` | Pass times of each rustc process, kept out of Cargo's message replay |
| `linkers.py` | Linkers and debug information |
| `fastest.py` | Fastest settings stock rustc allows |
| `ceiling.py` | Best case if chosen passes cost nothing and cores are unlimited |

`ceiling.py` removes everything after analysis, so its model never waits for
metadata. It is optimistic by design and says nothing about what is achievable.
