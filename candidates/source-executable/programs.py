"""One handwritten mutable inventory application and one fixed graph generator."""

from pathlib import Path
import random

BASE = Path(__file__).resolve().parents[1]
SEED = 520023
MASK = (1 << 64) - 1
INPUTS = (1, 2, 9, 36, 103)


def main(target):
    return (
        'fn main() { println!("{}", '
        + target
        + "(std::env::args_os().count() as u64)); }\n"
    )


def borrow():
    return (
        main("shop")
        + """
fn shop(n: u64) -> u64 {
    let mut stock = n * 5;
    let lost = simulate(&mut stock, 11 + n, 97);
    let future = projection(&stock, 3, 119);
    (lost * 101 + future) * 31 + stock
}
"""
        + (BASE / "whole-hir/inventory.rs").read_text()
    )


def inventory():
    return (
        main("shop")
        + """
fn shop(n: u64) -> u64 {
    audit(n * 5, n + 11, 97)
}

fn audit(mut stock: u64, days: u64, cap: u64) -> u64 {
    let mut day = 0u64;
    let mut lost = 0u64;
    while day < days {
        let peak = (day & 7) == 5;
        let mut shift = 0u64;
        while shift < 3 {
            let demand = requested(day, shift, peak);
            let sold = minimum(demand, stock);
            stock -= sold;
            lost += demand - sold;
            shift += 1;
        }
        if stock < (cap & 31) {
            stock = minimum(stock + day + 13, cap);
        }
        day += 1;
    }
    lost * 101 + stock
}

fn minimum(a: u64, b: u64) -> u64 {
    if a < b { a } else { b }
}

fn requested(day: u64, shift: u64, peak: bool) -> u64 {
    let fixed: u64;
    if peak {
        fixed = 9;
    } else {
        fixed = 2;
    }
    fixed + ((day * 3 + shift) & 7)
}
"""
    )


def models(index=0, leaves=512):
    """Balanced tree. Each leaf has a distinct iteration-dependent operation."""
    if leaves < 2 or leaves & (leaves - 1):
        raise ValueError(leaves)
    rng = random.Random(SEED + index)
    code = [main("model0")]
    for j in range(leaves - 1):
        code.append(
            f"fn model{j}(n: u64) -> u64 {{ model{2 * j + 1}(n) + model{2 * j + 2}(n) }}\n"
        )
    for j in range(leaves - 1, 2 * leaves - 1):
        key = rng.getrandbits(64)
        code.append(f"""fn model{j}(n: u64) -> u64 {{
    let mut x = n + {j};
    let mut left = n + {j % 31 + 1};
    while left > 0 {{
        if (x & 1) == 1 {{ x ^= {key}; }} else {{ x += {key}; }}
        x *= 3;
        left -= 1;
    }}
    x
}}
""")
    return "".join(code)


def value(n, index=0, leaves=512):
    rng = random.Random(SEED + index)
    total = 0
    for j in range(leaves - 1, 2 * leaves - 1):
        x, key = n + j, rng.getrandbits(64)
        for _ in range(n + j % 31 + 1):
            x = ((x ^ key if x & 1 else x + key) * 3) & MASK
        total = (total + x) & MASK
    return str(total) + "\n"
