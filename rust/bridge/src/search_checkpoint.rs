use crate::protocol::{BUILD_SHA, HashedWriter, atomic_json};
use anyhow::{Context, Result, ensure};
use serde::{Deserialize, Serialize, de::DeserializeOwned};
use sha2::{Digest, Sha256};
use std::{
    fs::{self, File},
    io::{self, BufReader, BufWriter, Read},
    path::{Path, PathBuf},
    time::{Duration, Instant},
};

const SCHEMA_VERSION: u8 = 4;
const MIN_SEARCH_BETWEEN_SAVES: Duration = Duration::from_secs(30);
const SEARCH_TO_SAVE_RATIO: u32 = 12;

pub struct SaveSchedule {
    last_pop: usize,
    next_save: Instant,
}

impl SaveSchedule {
    pub fn new(heap_pops: usize, started: Instant) -> Self {
        Self {
            last_pop: heap_pops,
            next_save: started + MIN_SEARCH_BETWEEN_SAVES,
        }
    }

    pub fn due(&self, heap_pops: usize, pause: bool, sample: bool, now: Instant) -> bool {
        heap_pops > self.last_pop && (pause || (sample && now >= self.next_save))
    }

    pub fn saved(&mut self, heap_pops: usize, started: Instant, finished: Instant) {
        self.last_pop = heap_pops;
        let elapsed = finished.duration_since(started);
        self.next_save =
            finished + MIN_SEARCH_BETWEEN_SAVES.max(elapsed.saturating_mul(SEARCH_TO_SAVE_RATIO));
    }
}

#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Manifest {
    round: usize,
    schema_version: u8,
    build: String,
    input: String,
    graph: String,
    heap_pops: usize,
    frontier: usize,
    bytes: u64,
    sha256: String,
}

pub struct SearchStore<'a> {
    pub output: &'a Path,
    pub resume: &'a [PathBuf],
    pub input: &'a str,
    pub round: usize,
    pub pause_after: Option<usize>,
}

fn digest_file(path: &Path) -> Result<(u64, String)> {
    let mut file = File::open(path)?;
    let mut hash = Sha256::new();
    let size = file.metadata()?.len();
    let mut buffer = [0; 64 * 1024];
    loop {
        let size = file.read(&mut buffer)?;
        if size == 0 {
            break;
        }
        hash.update(&buffer[..size]);
    }
    Ok((size, format!("{:x}", hash.finalize())))
}

struct PendingSnapshot(PathBuf);

impl Drop for PendingSnapshot {
    fn drop(&mut self) {
        let _ = fs::remove_file(&self.0);
    }
}

impl SearchStore<'_> {
    fn round_directory(&self, root: &Path) -> PathBuf {
        root.join(format!("round-{:06}", self.round))
    }

    fn state_path(directory: &Path, heap_pops: usize) -> PathBuf {
        directory.join(format!("state-{heap_pops:012}.json.zst"))
    }

    pub fn validate_roots(roots: &[PathBuf], input: &str) -> Result<()> {
        for root in roots {
            let mut found = false;
            for directory in fs::read_dir(root).context("open requested search checkpoint root")? {
                let directory = directory?;
                let Some(round) = directory
                    .file_name()
                    .to_str()
                    .and_then(|name| name.strip_prefix("round-")?.parse::<usize>().ok())
                else {
                    continue;
                };
                let pointer = directory.path().join("latest.json");
                if !pointer.is_file() {
                    continue;
                }
                ensure!(
                    directory.file_type()?.is_dir()
                        && directory.file_name().to_str() == Some(&format!("round-{round:06}")),
                    "invalid search round directory"
                );
                let latest: Manifest =
                    serde_json::from_reader(BufReader::new(File::open(&pointer)?))?;
                ensure!(
                    latest.round == round
                        && round > 0
                        && latest.schema_version == SCHEMA_VERSION
                        && latest.build == BUILD_SHA
                        && latest.input == input,
                    "requested search snapshot differs in round, format, frozen input or build"
                );
                found = true;
            }
            ensure!(
                found,
                "requested search checkpoint root contains no identified frontier"
            );
        }
        Ok(())
    }

    pub fn load<T: DeserializeOwned>(&self, graph: &str) -> Result<Option<(T, usize, usize)>> {
        let mut selected: Option<(PathBuf, Manifest)> = None;
        for root in self.resume {
            let directory = self.round_directory(root);
            let pointer = directory.join("latest.json");
            if !pointer.is_file() {
                continue;
            }
            let latest: Manifest = serde_json::from_reader(BufReader::new(File::open(pointer)?))?;
            ensure!(
                latest.schema_version == SCHEMA_VERSION
                    && latest.round == self.round
                    && latest.build == BUILD_SHA
                    && latest.input == self.input
                    && latest.graph == graph,
                "best-first snapshot has a different round, format, frozen input, graph or build"
            );
            if selected
                .as_ref()
                .is_none_or(|(_, previous)| latest.heap_pops > previous.heap_pops)
            {
                selected = Some((directory, latest));
            }
        }
        let Some((directory, latest)) = selected else {
            return Ok(None);
        };
        let data = Self::state_path(&directory, latest.heap_pops);
        let (bytes, sha256) = digest_file(&data).context("digest best-first snapshot")?;
        ensure!(
            latest.bytes == bytes && latest.sha256 == sha256,
            "best-first snapshot content mismatch"
        );
        let decoder = zstd::stream::read::Decoder::new(File::open(data)?)?;
        let state = serde_json::from_reader(BufReader::new(decoder))?;
        Ok(Some((state, latest.heap_pops, latest.frontier)))
    }

    pub fn save<T: Serialize>(
        &self,
        graph: &str,
        state: &T,
        heap_pops: usize,
        frontier: usize,
    ) -> Result<u64> {
        let output = self.output.join("search-state");
        let directory = self.round_directory(&output);
        fs::create_dir_all(&directory)?;
        let data = Self::state_path(&directory, heap_pops);
        let path = data.with_extension("zst.tmp");
        let file = File::create_new(&path)?;
        let temporary = PendingSnapshot(path);
        let encoder = zstd::stream::write::Encoder::new(HashedWriter::new(file), 1)?;
        let mut stream = BufWriter::with_capacity(128 * 1024, encoder);
        serde_json::to_writer(&mut stream, state)?;
        let encoder = stream.into_inner().map_err(|error| error.into_error())?;
        let (bytes, sha256) = encoder.finish()?.finish()?;
        let bytes = u64::try_from(bytes)?;
        let previous = File::open(directory.join("latest.json"))
            .ok()
            .and_then(|file| serde_json::from_reader::<_, Manifest>(BufReader::new(file)).ok());
        fs::rename(&temporary.0, data)?;
        atomic_json(
            &directory,
            "latest.json",
            &Manifest {
                round: self.round,
                schema_version: SCHEMA_VERSION,
                build: BUILD_SHA.into(),
                input: self.input.into(),
                graph: graph.into(),
                heap_pops,
                frontier,
                bytes,
                sha256,
            },
        )?;
        File::open(&output)?.sync_all()?;
        File::open(self.output)?.sync_all()?;
        if let Some(previous) = previous
            && previous.heap_pops != heap_pops
        {
            fs::remove_file(Self::state_path(&directory, previous.heap_pops))?;
        }
        Ok(bytes)
    }
}

/// The terminal result and summary are already durable. Retain the checkpoint
/// identities for audit and retire only the frontiers from this worker output.
pub fn retire_completed(output: &Path, input: &str, rounds: usize) -> Result<()> {
    let root = output.join("search-state");
    for round in 1..=rounds {
        let directory = root.join(format!("round-{round:06}"));
        let latest = directory.join("latest.json");
        let retired = directory.join("retired.json");
        let pointer = if latest.exists() { &latest } else { &retired };
        let file = match File::open(pointer) {
            Ok(file) => file,
            Err(error) if error.kind() == io::ErrorKind::NotFound => continue,
            Err(error) => return Err(error.into()),
        };
        let manifest: Manifest = serde_json::from_reader(BufReader::new(file))?;
        ensure!(
            manifest.round == round
                && manifest.schema_version == SCHEMA_VERSION
                && manifest.build == BUILD_SHA
                && manifest.input == input,
            "completed worker has a different search frontier"
        );
        if pointer == &latest {
            fs::rename(&latest, &retired)?;
            File::open(&directory)?.sync_all()?;
        }
        let state = SearchStore::state_path(&directory, manifest.heap_pops);
        match fs::remove_file(state) {
            Ok(()) => File::open(&directory)?.sync_all()?,
            Err(error) if error.kind() == io::ErrorKind::NotFound => {}
            Err(error) => return Err(error.into()),
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn automatic_saves_leave_time_for_search_and_explicit_pause_is_immediate() {
        let started = Instant::now();
        let mut schedule = SaveSchedule::new(0, started);
        assert!(!schedule.due(2048, false, true, started));
        assert!(schedule.due(1, true, false, started));
        let first = started + Duration::from_secs(30);
        assert!(!schedule.due(2047, false, false, first));
        assert!(schedule.due(2048, false, true, first));
        let finished = first + Duration::from_secs(10);
        schedule.saved(2048, first, finished);
        assert!(!schedule.due(2048, true, true, finished));
        assert!(schedule.due(2049, true, false, finished));
        assert!(!schedule.due(4096, false, true, finished + Duration::from_secs(119)));
        assert!(schedule.due(4096, false, true, finished + Duration::from_secs(120)));
    }

    #[test]
    fn completed_rounds_retire_after_the_resume_pointer_moves() -> Result<()> {
        let output =
            std::env::temp_dir().join(format!("tddesc-search-retire-{}", std::process::id()));
        fs::create_dir(&output)?;
        let result = (|| -> Result<()> {
            let root = output.join("search-state");
            let roots = [root.clone()];
            let first = SearchStore {
                output: &output,
                resume: &roots,
                input: "frozen-input",
                round: 1,
                pause_after: None,
            };
            let second = SearchStore { round: 2, ..first };
            let state: Vec<usize> = (0..8192).map(|i| i * 31337 % 10007).collect();
            let bytes_first = first.save("first-graph", &state, 24, 13)?;
            let bytes_second = second.save("second-graph", &state, 29, 15)?;
            assert_eq!(first.load("first-graph")?, Some((state.clone(), 24, 13)));
            assert_eq!(second.load("second-graph")?, Some((state.clone(), 29, 15)));

            let dir = first.round_directory(&root);
            let latest = dir.join("latest.json");
            let retired = dir.join("retired.json");
            let pointer = fs::read(&latest)?;
            let saved = SearchStore::state_path(&dir, 24);
            assert_eq!(fs::metadata(&saved)?.len(), bytes_first);
            // Simulate interruption after withdrawing the pointer and before
            // unlinking its now unreachable state file.
            fs::rename(latest, &retired)?;
            assert!(saved.exists());
            assert!(first.load::<Vec<usize>>("first-graph")?.is_none());
            retire_completed(&output, first.input, 1)?;
            assert!(!saved.exists());
            assert_eq!(fs::read(retired)?, pointer);
            assert_eq!(second.load("second-graph")?, Some((state, 29, 15)));
            SearchStore::validate_roots(&roots, first.input)?;

            retire_completed(&output, first.input, 2)?;
            assert!(SearchStore::validate_roots(&roots, first.input).is_err());
            assert_eq!(fs::read_dir(second.round_directory(&root))?.count(), 1);
            eprintln!(
                "terminal checkpoint payload: {} bytes in 2 files before, 0 bytes in 0 files after",
                bytes_first + bytes_second
            );
            Ok(())
        })();
        fs::remove_dir_all(output)?;
        result
    }
}
