use std::hash::Hasher;
use subject::{adler32_slice, Adler32};

fn reference(data: &[u8]) -> u32 {
    let (mut a, mut b) = (1u32, 0u32);
    for &byte in data {
        a = (a + u32::from(byte)) % 65521;
        b = (b + a) % 65521;
    }
    b << 16 | a
}

fn main() {
    for mode in 0..3 {
        let data: Vec<u8> = (0..100_004u32)
            .map(|i| match mode {
                0 => (i.wrapping_mul(2654435761) >> 17) as u8,
                1 => 255,
                _ => 0,
            })
            .collect();
        for n in [
            0, 1, 2, 3, 4, 5, 7, 8, 9, 15, 16, 17, 255, 5552, 22203, 22204, 22207, 22208, 22209,
            22211, 22212, 44415, 44416, 44417, 66624, 100003,
        ] {
            let input = std::hint::black_box(&data[1..1 + n]);
            let expected = reference(input);
            assert_eq!(adler32_slice(input), expected, "single n={n}");
            for i in [0, 1, 3, 4, 5, n / 2, 22207, 22208, 22209, n] {
                if i > n {
                    continue;
                }
                let mut state = Adler32::new();
                state.write_slice(&input[..i]);
                let partial = state.checksum();
                assert_eq!(partial, reference(&input[..i]), "partial n={n} split={i}");
                let mut saved = Adler32::from_checksum(partial);
                saved.write(&[]);
                saved.write(&input[i..]);
                assert_eq!(
                    saved.finish(),
                    u64::from(expected),
                    "resume n={n} split={i}"
                );
                state.write_slice(&input[i..]);
                assert_eq!(state.checksum(), expected, "continue n={n} split={i}");
            }
            println!("{mode} {n} {expected}");
        }
    }
}
