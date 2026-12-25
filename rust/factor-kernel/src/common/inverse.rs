//! Check the proposed shortest subgraph on forward actions only.
//! Counts refer to this certificate. Exhaustion of the ambient state
//! space is separately reported and independently replayed.
use super::Projection;
use num_bigint::BigUint;
use serde::{Deserialize, Serialize};
use std::collections::{HashMap, HashSet};

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Inverse {
    root: usize,
    rows: Vec<Row>,
    used: Vec<usize>,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct Row {
    id: usize,
    state: Vec<usize>,
    distance: usize,
    edges: Vec<[usize; 2]>,
    count: String,
}

#[derive(Debug, Serialize)]
pub(super) struct Timing {
    role: usize,
    site: usize,
    best: usize,
    count: String,
    pub(super) at: Vec<usize>,
}

impl Inverse {
    pub(super) fn verify(
        &self,
        p: &Projection,
        traces: &[Vec<Vec<usize>>],
    ) -> Result<Timing, &'static str> {
        let widths = [p.targets.len()];
        let sizes = p.sizes.as_deref().unwrap_or(&widths);
        let mut roles = Vec::with_capacity(p.targets.len());
        for (role, &width) in sizes.iter().enumerate() {
            let start = roles.len();
            roles.extend(
                (start..start + width).map(|i| (role + 1, p.targets[i], start..start + width)),
            );
        }
        let mut index = HashMap::new();
        let mut distinct = HashSet::new();
        let mut incoming = HashSet::new();
        let mut used = HashSet::new();
        let mut order = Vec::new();
        for row in &self.rows {
            if row.id == 0
                || index.insert(row.id, row).is_some()
                || !distinct.insert(&row.state)
                || row.state.len() != p.targets.len()
                || row
                    .state
                    .iter()
                    .any(|i| !(1..=p.moves[0].len()).contains(i))
                || row.state.iter().collect::<HashSet<_>>().len() != row.state.len()
                || (row.distance == 0) != (row.state == p.targets)
                || row.edges.is_empty() != (row.distance == 0)
            {
                return Err("invalid inverse domain");
            }
            order.push(row);
        }
        let root = index.get(&self.root).ok_or("no inverse origin")?;
        if root.state != p.initial
            || p.paths.len() != root.edges.len()
            || !root
                .edges
                .iter()
                .zip(&p.paths)
                .all(|(e, path)| e[0] == path[0] && path.len() == root.distance)
        {
            return Err("missing shortest first action");
        }
        order.sort_unstable_by_key(|r| r.distance);
        let mut counts: HashMap<usize, BigUint> = HashMap::new();
        for row in &order {
            let mut sum = BigUint::from(u8::from(row.edges.is_empty()));
            let mut seen = HashSet::new();
            for &[key, target] in &row.edges {
                if !(1..=p.moves.len()).contains(&key) || !seen.insert(key) {
                    return Err("unbound or duplicate inverse label");
                }
                let next = index.get(&target).ok_or("missing successor")?;
                if next.distance.checked_add(1) != Some(row.distance) {
                    return Err("non-descending inverse edge");
                }
                let mut state: Vec<_> = row.state.iter().map(|i| p.moves[key - 1][i - 1]).collect();
                let mut start = 0;
                for w in sizes {
                    state[start..start + w].sort_unstable();
                    start += w;
                }
                if state != next.state {
                    return Err("inverse edge does not commute");
                }
                sum += &counts[&target];
                incoming.insert(target);
                used.insert(key);
            }
            if sum.to_string() != row.count {
                return Err("wrong shortest sequence count");
            }
            counts.insert(row.id, sum);
        }
        if incoming.contains(&self.root)
            || incoming.len() + 1 != index.len()
            || used.len() != self.used.len()
            || !self.used.iter().all(|k| used.remove(k))
        {
            return Err("unrelated inverse witnesses");
        }
        for (path, trace) in p.paths.iter().zip(traces) {
            let mut node = self.root;
            for (key, state) in path.iter().zip(trace) {
                node = index[&node]
                    .edges
                    .iter()
                    .find(|e| e[0] == *key)
                    .ok_or("prefix outside certificate")?[1];
                if &index[&node].state != state {
                    return Err("incorrect occupancy in shortest path");
                }
            }
        }
        let mut best: Option<Timing> = None;
        for (role, site, range) in roles {
            let mut ready: HashMap<usize, (usize, BigUint)> = HashMap::new();
            for row in &order {
                let covered = row.state[range.clone()].contains(&site);
                let mut when = if row.distance == 0 { 0 } else { usize::MAX };
                let mut total = BigUint::from(u8::from(row.distance == 0));
                for &[_, child] in &row.edges {
                    let (t, count) = &ready[&child];
                    let time = if covered && *t == 0 { 0 } else { 1 + t };
                    if time < when {
                        when = time;
                        total.clone_from(count);
                    } else if time == when {
                        total += count;
                    }
                }
                ready.insert(row.id, (when, total));
            }
            let (when, count) = &ready[&self.root];
            if best
                .as_ref()
                .is_some_and(|b| (b.best, b.role, b.site) <= (*when, role, site))
            {
                continue;
            }
            let at = root
                .edges
                .iter()
                .map(|e| {
                    let t = ready[&e[1]].0;
                    if root.state[range.clone()].contains(&site) && t == 0 {
                        0
                    } else {
                        t + 1
                    }
                })
                .collect();
            best = Some(Timing {
                role,
                site,
                best: *when,
                count: count.to_string(),
                at,
            });
        }
        let result = best.ok_or("empty inverse purpose")?;
        let begin = sizes[..result.role - 1].iter().sum::<usize>();
        let end = begin + sizes[result.role - 1];
        for (&at, trace) in result.at.iter().zip(traces) {
            let actual = std::iter::once(&p.initial)
                .chain(trace)
                .enumerate()
                .filter_map(|(i, state)| {
                    (!state[begin..end].contains(&result.site)).then_some(i + 1)
                })
                .last()
                .unwrap_or(0);
            if actual != at {
                return Err("representative loses earlier stable coverage");
            }
        }
        Ok(result)
    }
}
