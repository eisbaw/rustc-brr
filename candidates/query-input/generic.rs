pub trait Select<T: Copy> {
    const INDEX: usize;
    fn select(&self, value: T) -> T;
}

pub struct Window<'a, T: Copy, const N: usize>(pub &'a [T; N]);

impl<'a, T: Copy, const N: usize> Select<T> for Window<'a, T, N> {
    const INDEX: usize = N - 1;

    fn select(&self, value: T) -> T {
        let thunk = || {
            let at = |i| self.0[i];
            if N == 0 { value } else { at(Self::INDEX) }
        };
        thunk()
    }
}

pub const SIZE: usize = 8;
pub fn last(data: &[u32; SIZE]) -> u32 {
    let source = Window::<u32, { SIZE }>(data);
    <Window<'_, u32, SIZE> as Select<u32>>::select(&source, 7)
}
