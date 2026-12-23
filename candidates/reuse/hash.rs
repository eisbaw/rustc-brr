//! BLAKE2b with 256 bits, from RFC 7693. The tool has no dependencies, and std has no hash that is safe for this.
const IV: [u64; 8] = [0x6a09e667f3bcc908, 0xbb67ae8584caa73b, 0x3c6ef372fe94f82b, 0xa54ff53a5f1d36f1, 0x510e527fade682d1, 0x9b05688c2b3e6c1f, 0x1f83d9abfb41bd6b, 0x5be0cd19137e2179];
const S: [[u8; 16]; 10] = [[0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15], [14, 10, 4, 8, 9, 15, 13, 6, 1, 12, 0, 2, 11, 7, 5, 3], [11, 8, 12, 0, 5, 2, 15, 13, 10, 14, 3, 6, 7, 1, 9, 4], [7, 9, 3, 1, 13, 12, 11, 14, 2, 6, 5, 10, 4, 0, 15, 8],
    [9, 0, 5, 7, 2, 4, 10, 15, 14, 1, 11, 12, 6, 8, 3, 13], [2, 12, 6, 10, 0, 11, 8, 3, 4, 13, 7, 5, 15, 14, 1, 9], [12, 5, 1, 15, 14, 13, 4, 10, 0, 7, 6, 3, 9, 2, 8, 11], [13, 11, 7, 14, 12, 1, 3, 9, 5, 0, 15, 4, 8, 6, 2, 10],
    [6, 15, 14, 9, 11, 3, 0, 8, 12, 2, 13, 7, 1, 4, 10, 5], [10, 2, 8, 4, 7, 6, 1, 5, 15, 11, 9, 14, 3, 12, 13, 0]];
fn block(h: &mut [u64; 8], b: &[u8], end: u128, last: bool) {
    let m: [u64; 16] = std::array::from_fn(|i| u64::from_le_bytes(b[i * 8..i * 8 + 8].try_into().unwrap())); let mut v = [0; 16]; v[..8].copy_from_slice(h); v[8..].copy_from_slice(&IV); v[12] ^= end as u64; v[13] ^= (end >> 64) as u64; if last { v[14] = !v[14]; }
    for r in 0..12 {
        let s = &S[r % 10];
        for (i, [a, b, c, d]) in [[0, 4, 8, 12], [1, 5, 9, 13], [2, 6, 10, 14], [3, 7, 11, 15], [0, 5, 10, 15], [1, 6, 11, 12], [2, 7, 8, 13], [3, 4, 9, 14]].into_iter().enumerate() {
            v[a] = v[a].wrapping_add(v[b]).wrapping_add(m[s[i * 2] as usize]); v[d] = (v[d] ^ v[a]).rotate_right(32); v[c] = v[c].wrapping_add(v[d]); v[b] = (v[b] ^ v[c]).rotate_right(24);
            v[a] = v[a].wrapping_add(v[b]).wrapping_add(m[s[i * 2 + 1] as usize]); v[d] = (v[d] ^ v[a]).rotate_right(16); v[c] = v[c].wrapping_add(v[d]); v[b] = (v[b] ^ v[c]).rotate_right(63);
        }
    }
    for i in 0..8 { h[i] ^= v[i] ^ v[i + 8]; }
}
pub fn hash(data: &[u8]) -> String {
    let mut h = IV; h[0] ^= 0x01010000 ^ 32; let mut at = 0;
    while data.len() - at > 128 { block(&mut h, &data[at..at + 128], at as u128 + 128, false); at += 128; }
    let mut b = [0; 128]; b[..data.len() - at].copy_from_slice(&data[at..]); block(&mut h, &b, data.len() as u128, true);
    h[..4].iter().flat_map(|x| x.to_le_bytes()).map(|x| format!("{x:02x}")).collect()
}
#[test]
fn known() { // from Python's hashlib.blake2b(digest_size=32)
    assert_eq!(hash(b""), "0e5751c026e543b2e8ab2eb06099daa1d1e5df47778f7787faab45cdf12fe3a8");
    assert_eq!(hash(b"abc"), "bddd813c634239723171ef3fee98579b94964e3bb1cb3e427262c8c068d52319");
    for (n, want) in include!("hash-tests.in") { assert_eq!(hash(&(0..n).map(|i| (i % 251) as u8).collect::<Vec<_>>()), want, "{n}"); }
}
