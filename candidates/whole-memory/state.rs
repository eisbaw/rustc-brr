#![no_std]
pub struct State {
    pub count: u16,
    pub total: u64,
    pub tag: u8,
}

#[inline(never)]
fn weight(pair: (u16, u16)) -> u16 {
    pair.0 + pair.1
}

#[inline(never)]
fn rotate(pair: (u32, u32)) -> (u32, u32) {
    (pair.1, pair.0 + 1)
}

pub fn update(state: &mut State, words: &mut [u32], index: usize) -> (u32, u32) {
    let mut i = 0;
    while i < words.len() {
        words[i] += i as u32;
        state.total += words[i] as u64;
        state.count += 1;
        i += 1;
    }
    state.tag = weight((7, 42)) as u8;
    rotate((words[index], state.total as u32))
}

pub fn replace(data: &mut [u16], index: usize, value: u16) -> u16 {
    let old = data[index];
    data[index] = value;
    old
}

pub unsafe fn swap_at(data: *mut u32, index: usize) {
    unsafe {
        let a = *data;
        let b = *data.add(index);
        *data = b;
        *data.add(index) = a;
    }
}

pub fn split_len(bytes: &[u8], mid: usize) -> usize {
    bytes.split_at(mid).1.len()
}
