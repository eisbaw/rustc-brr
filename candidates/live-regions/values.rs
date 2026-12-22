// Included inside rustc_borrowck::region_infer::values.
impl<'tcx, N: Idx> RegionValues<'tcx, N> {
    pub(crate) fn import_row(&mut self, r: N, words: &[u32], free: usize) {
        let start = free + self.placeholder_indices.len();
        let size = self.location_map.num_points() + start;
        let mut i = 0;
        while i < size {
            let w = words[i / 32] >> (i % 32);
            if w == 0 {
                i = (i / 32 + 1) * 32;
                continue;
            }
            i += w.trailing_zeros() as usize;
            if i < free {
                self.free_regions.insert(r, RegionVid::from_usize(i));
                i += 1;
            } else if i < start {
                self.placeholders
                    .insert(r, PlaceholderIndex::from_usize(i - free));
                i += 1;
            } else {
                let end = i + (words[i / 32] >> (i % 32)).trailing_ones() as usize;
                assert!(end <= size);
                self.points.insert_range(
                    r,
                    PointIndex::from_usize(i - start)..PointIndex::from_usize(end - start),
                );
                i = end;
            }
        }
    }
}
