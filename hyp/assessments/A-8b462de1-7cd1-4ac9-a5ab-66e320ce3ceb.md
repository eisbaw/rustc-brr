---
id: A-8b462de1-7cd1-4ac9-a5ab-66e320ce3ceb
title: 'Assessment: falsified'
tags: []
archived: false
created_at: 2026-12-26T09:43:13.992815123+00:00
updated_at: 2026-12-26T09:43:13.994090200+00:00
kind: assessment
hypothesis: H-edc3304a-6bef-4f6a-a0f2-d0d2067c1fb2
judgment: falsified
confidence: 0.85
evidence:
- E-d87d8dd1-e1d7-4c43-970d-2096e3293c02
criterion: F-d1dc3c6c-9283-4ae7-97fd-1523ad4c22e2
based_on: d12c7d7dd9dcea59055856e19f79dbc74b25bb392f9789ca9803942df8b26a41
supersedes: []
---
Full builds and edits in a library do not care, but a single link does get slower, by 0.02 to 0.05 s. So the wrapper switches huge pages off only for compilations with --test, where many linkers run at once.