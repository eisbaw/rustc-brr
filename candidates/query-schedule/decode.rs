//! Recover request-local dependency IDs directly. crox drops instants and rounds to µs.
use analyzeme::{LightweightEvent, ProfilingData};
use measureme::{PageTag, RawEvent, file_header::*};
use std::collections::{BTreeMap, HashMap};
use std::io::{BufWriter, Write};
use std::path::Path;

fn main() -> Result<(), Box<dyn std::error::Error + Send + Sync>> {
    let source = std::env::args_os().nth(1).unwrap();
    let path = Path::new(&source);
    let bytes = std::fs::read(path)?;
    verify_file_header(&bytes, FILE_MAGIC_TOP_LEVEL, Some(path), "top-level")?;
    let events = measureme::split_streams(&bytes[FILE_HEADER_SIZE..])
        .remove(&PageTag::Events).ok_or("missing events")?;
    verify_file_header(&events, FILE_MAGIC_EVENT_STREAM, Some(path), "events")?;
    let profile = ProfilingData::from_paged_buffer(bytes, Some(path))?;
    let chunks = events[FILE_HEADER_SIZE..].chunks_exact(size_of::<RawEvent>());
    assert!(chunks.remainder().is_empty());
    assert_eq!(profile.num_events(), chunks.len());
    let mut keys = BufWriter::new(std::fs::File::create("keys.jsonl")?);
    let mut nodes = BufWriter::new(std::fs::File::create("nodes.tsv")?);
    let mut edges = BufWriter::new(std::fs::File::create("edges.tsv")?);
    let mut threads: HashMap<u32, Vec<(LightweightEvent, bool, BTreeMap<u64, u64>)>> = HashMap::new();
    let mut ids = std::collections::HashSet::new();
    let mut kinds = HashMap::new();
    let mut count = 0u64;
    let flush = |edges: &mut BufWriter<std::fs::File>, (item, _, hits): (LightweightEvent, bool, BTreeMap<u64,u64>)| -> std::io::Result<()> {
        for (target, total) in hits {
            writeln!(edges, "{}\t{}\t{}", item.event_index, target, total)?;
        }
        Ok(())
    };
    // measureme emits an interval when it closes. Walking backwards sees its
    // parent first, even when two timestamps are identical.
    for (event, bytes) in profile.iter().rev().zip(chunks.rev()) {
        let raw = RawEvent::deserialize(bytes);
        let id = raw.event_id.as_u64();
        let kind = kinds.entry(raw.event_kind)
            .or_insert_with(|| profile.to_full_event(&event).event_kind.into_owned());
        let stack = threads.entry(event.thread_id).or_default();
        while stack.last().is_some_and(|(span, _, _)| !span.contains(&event)) {
            flush(&mut edges, stack.pop().unwrap())?;
        }
        if ids.insert(id) {
            let item = profile.to_full_event(&event);
            serde_json::to_writer(&mut keys, &(id, item.label, item.additional_data))?;
            writeln!(keys)?;
        }
        if kind == "QueryCacheHit" {
            count += 1;
            let caller = stack.iter_mut().rev().find(|(_, query, _)| *query);
            if let Some((_, _, hits)) = caller {
                *hits.entry(id).or_default() += 1;
            } else if let Some((_, _, hits)) = stack.last_mut() {
                *hits.entry(id).or_default() += 1;
            } else {
                writeln!(edges, "-1\t{id}\t1")?;
            }
            continue;
        }
        let Some(duration) = event.duration() else { continue };
        let parent = |query_only: bool| stack.iter().rev()
            .find(|(_, query, _)| !query_only || *query)
            .map_or(-1, |(item, _, _)| item.event_index as i64);
        let time = event.start().unwrap().duration_since(profile.metadata().start_time)?;
        writeln!(nodes, "{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}",
            event.event_index, kind, id, event.thread_id, time.as_nanos(),
            duration.as_nanos(), parent(false), parent(true))?;
        stack.push((event, kind == "Query", BTreeMap::new()));
    }
    for (_, stack) in threads {
        for item in stack { flush(&mut edges, item)?; }
    }
    nodes.flush()?;
    edges.flush()?;
    keys.flush()?;
    println!("{} events, {} cache hits, {} keys", profile.num_events(), count, ids.len());
    Ok(())
}
