---
id: E-efc1c3de-ba3c-4afe-94b2-fc174846f4cb
title: The metadata of ruff_linter grows by 3.2% with 2 chunks, 4.2% with 4 and 5.7% with 8, and more than 8 chunks are not faster
tags: []
archived: false
created_at: 2026-12-27T05:11:05.926422256+00:00
updated_at: 2026-12-27T05:11:05.926479417+00:00
kind: evidence
source: candidates/suite/results/metadata-chunks.jsonl
locator: ''
observed_at: 2026-12-27T05:11:05.642491157+00:00
---
Laptop, sizes from full builds without state. After an edit in a function, writing the rows of items takes 1.05 s without chunks, 0.82 s with 4, 0.60 s with 8 and 0.61 s with 16 (medians of 8 rounds in turns). Numbers of a fixed width are only 0.2 of the 1.3 MB: the rest is types and names that each chunk repeats. In a full build without state, chunks do not make writing the metadata faster. So 8 is the setting, and the limit of 5% for the size does not hold.