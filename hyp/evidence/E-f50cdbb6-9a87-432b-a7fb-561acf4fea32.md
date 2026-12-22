---
id: E-f50cdbb6-9a87-432b-a7fb-561acf4fea32
title: Final integrated GPU trial covers temporary loans and E0596
tags: []
data:
- D-414f7738-e96e-40e1-b7c8-80c69bf2bc9d
archived: false
created_at: 2026-12-22T05:53:55.776801728+00:00
updated_at: 2026-12-22T05:53:55.776809741+00:00
kind: evidence
source: GX10 just lexer-loans-native full temporary and stored analysis; rustc fork e138e26be
locator: runs/lexer-loans-zgj9kmvt.tgz
observed_at: 2026-12-22T05:53:55.743772366+00:00
---
13 inputs through both boundaries. Five valid inputs produce matching CPU/CUDA objects and ten imported libraries with verified execution. Eight invalid cases agree on source range with no object, including E0499/E0502, E0596 bytes 1030..1040 and the unnumbered static lifetime error 2019..2216. Median warm original resolved 5777 GPU vs 1582 CPU us, typed 2797 vs 1402. These are native worker timings.