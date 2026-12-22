// Body and declaration marker goals share a single crate batch with WF.
// The device reads caller bounds and type trees. None of the counters
// contains the answer to an individual proof.
static SIZES: [AtomicU64; 9] = [const { AtomicU64::new(0) }; 9];

#[derive(Default)]
struct SizeStats {
    attempts: u64,
    admitted: u64,
    meta: u64,
    composite: u64,
    checked: u64,
    ns: u64,
}
impl SizeStats {
    fn record(&mut self, job: &[u32; 5]) {
        self.admitted += 1;
        self.meta += u64::from(job[4] == META);
        self.composite += u64::from(job[1] > job[0] + 1);
    }
    fn enqueue(&self, declaration: bool) {
        let d = u64::from(declaration);
        let counts = [
            self.attempts,
            self.admitted,
            self.meta,
            self.composite,
            self.checked,
            self.ns,
            d * self.admitted,
            d * self.ns,
            d * self.checked,
        ];
        for (total, n) in SIZES.iter().zip(counts) {
            total.fetch_add(n, Relaxed);
        }
    }
}

fn write_sizes() {
    let path = std::path::PathBuf::from(std::env::var_os("LIVE_STATS").unwrap())
        .join(format!("{}.sizes", std::process::id()));
    let values = SIZES.each_ref().map(|n| n.load(Relaxed));
    std::fs::write(path, format!("{values:?}")).unwrap();
}
