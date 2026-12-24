---
id: E-f13edfb7-e993-48c1-adb0-0fb935e5c5dd
title: Compile takes 9.0 of 38.7 ms with one copy of the crate and 13.1 of 101.4 ms with twelve.
tags: []
data:
- D-6a950079-15bf-426c-981c-42a4af320a17
archived: false
created_at: 2026-12-23T21:29:29.024941836+00:00
updated_at: 2026-12-23T21:29:29.024975375+00:00
kind: evidence
source: 'gx10: lanes.py'
locator: ''
observed_at: 2026-12-23T21:29:28.913093287+00:00
---
Compile hardly grows with twelve times the work, and the longest function has 2783 of 96405 operations: that function sets the time of this kernel, so lanes inside it would help there. But they can save at most 9 ms. Without Compile the crossover in the fitted lines would be at about 17 instead of 29 MB, not below 12. The larger fixed part is in the front (21.4 ms with one copy, 38.4 with twelve), where all lanes are used; lexing grows with the size (5.0 to 42.7 ms).