fn select<T>(flag: bool, a: T, b: T) -> T {
    if flag { a } else { b }
}

pub fn conflict() -> u32 {
    select::<u64>(true, 1u32, 2u32)
}
