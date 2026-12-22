#pragma once
// The same operation runs in the CPU control and on one CUDA lane per
// obligation. A proof must find a matching receiver and trait in this
// selection's caller environment. Declaration facts alone cannot prove it.
HD U prove_bound(const U *p, const U *j) {
  if (j[2] > j[3] || j[3] > j[0] || j[0] > j[1] || j[1] > p[0] ||
      (j[3] - j[2]) % 4 || j[1] - j[0] < 5)
    return 0;
  const U *q = p + j[0];
  // [kind, self parameter, lifetime, owner crate, owner index]
  U found = 0;
  for (U k = j[2]; k < j[3]; k += 4)
    found |= p[k] == q[1] && p[k + 1] == q[2] && p[k + 2] == q[3] &&
             p[k + 3] == q[4];
  U n = j[1] - j[0];
  if (q[0] == 1) {
    if (q[2] && n != 5)
      return 0;
    for (U off = 5; off < n;) {
      U count = q[off++];
      if (!count || count > (n - off) / 2)
        return 0;
      U all = 1;
      for (U r = 0; r < count; ++r, off += 2) {
        U hit = 0;
        for (U k = j[2]; k < j[3]; k += 4)
          hit |= p[k] == q[1] && p[k + 1] == 0 && p[k + 2] == q[off] &&
                 p[k + 3] == q[off + 1];
        all &= hit;
      }
      found |= all;
    }
    return found;
  }
  if (!found)
    return 0;
  if (q[0] == 2) // WF of a projection without extra predicates
    return n == 5;
  if (q[0] != 3 || n < 9 || (n - 7) % 2)
    return 0;
  // The projected type must also declare the requested trait.
  U matched = 0;
  for (U k = 7; k < n; k += 2)
    matched |= q[k] == q[5] && q[k + 1] == q[6];
  return matched;
}
