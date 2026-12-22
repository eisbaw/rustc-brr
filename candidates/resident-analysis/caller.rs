#[cfg(stock)]
use identifier::{is_id_continue, is_id_start};
#[cfg(stock)]
use scalar::{adjust, bias, mix, window};
#[cfg(stock)]
use whitespace::is_whitespace;

#[cfg(device)]
unsafe extern "Rust" {
    safe fn in_single_quotes(mode: u8) -> bool;
    safe fn in_double_quotes(mode: u8) -> bool;
    safe fn is_bytes(mode: u8) -> bool;
    safe fn consume(state: u8) -> bool;
    safe fn exclusive(state: u8, flag: bool) -> bool;
    safe fn inspect(state: u8) -> bool;
    safe fn window(x: u32) -> bool;
    safe fn bias(x: u64) -> u64;
    safe fn mix(x: u32, y: u32) -> u32;
    safe fn adjust(x: u64, y: u64) -> u64;
    safe fn is_id_start(c: char) -> bool;
    safe fn is_id_continue(c: char) -> bool;
    safe fn is_whitespace(c: char) -> bool;
}

fn main() {
    for tag in 0..2 {
        #[cfg(stock)]
        use transfers::{consume, exclusive, inspect, State};
        #[cfg(stock)]
        let new = || if tag == 0 { State::A } else { State::B };
        #[cfg(device)]
        let new = || tag;
        println!(
            "transfer {tag} {} {} {} {}",
            consume(new()),
            exclusive(new(), false),
            exclusive(new(), true),
            inspect(new())
        );
    }
    #[cfg(stock)]
    let modes: [fn() -> mode::Mode; 4] = [
        || mode::Mode::Char,
        || mode::Mode::Str,
        || mode::Mode::Byte,
        || mode::Mode::ByteStr,
    ];
    #[cfg(stock)]
    for new in modes {
        println!(
            "{} {} {}",
            new().in_single_quotes(),
            new().in_double_quotes(),
            new().is_bytes()
        );
    }
    #[cfg(device)]
    for mode in 0..4 {
        println!(
            "{} {} {}",
            in_single_quotes(mode),
            in_double_quotes(mode),
            is_bytes(mode)
        );
    }
    let mut n = 0;
    let mut flags = Vec::new();
    for c in char::MIN..=char::MAX {
        if is_whitespace(c) {
            print!("{} ", u32::from(c));
        }
        flags.push((is_id_start(c) as u8) | ((is_id_continue(c) as u8) << 1));
        n += 1;
    }
    std::fs::write(std::env::args_os().nth(1).unwrap(), flags).unwrap();
    let mut x = 1u64;
    for y in 0..65536u64 {
        assert_eq!(window(y as u32), (20..42).contains(&y) || y == 50);
        assert_eq!(bias(x), x.wrapping_sub(3) ^ 0x1234_5678_fedc_ba98);
        let v = mix(x as u32, y as u32);
        let z = adjust(x, y);
        let w = mix(y as u32, x as u32);
        assert_eq!(z, ((x.wrapping_add(y)) ^ y).max(y));
        for (u, a, b) in [(v, x as u32, y as u32), (w, y as u32, x as u32)] {
            assert_eq!(
                u,
                if a < b {
                    a ^ b
                } else {
                    a.wrapping_mul(7).wrapping_add(b)
                }
            );
        }
        x = z
            .wrapping_mul(6364136223846793005)
            .wrapping_add((v ^ w) as u64 + 1);
    }
    println!("chars={n} digest={x}");
}
