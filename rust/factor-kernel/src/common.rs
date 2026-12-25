//! One comparable question, one prefix. A row gives, for each legal trial,
//! the predicted readout class and the next binding class. Unknown readings
//! have no vote. Cost is in real actions; no class count is a probability.
use serde::Deserialize;
use serde_json::{Value, json};
use std::cmp::Reverse;
use std::collections::{HashMap, HashSet};
mod inverse;

type Prediction = Option<[usize; 2]>;

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Request {
    actions: Vec<[i32; 3]>,
    costs: Vec<usize>,
    changes: Vec<usize>,
    predictions: Vec<Vec<Prediction>>,
    supported: bool,
    proof: Option<Projection>,
}

// A single linked family of permutations. Identity on inactive positions
// must be explicit. Indices are one-based, as in the Julia source.
#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct Projection {
    inverse: Option<inverse::Inverse>,
    #[serde(default)]
    sizes: Option<Vec<usize>>,
    moves: Vec<Vec<usize>>,
    initial: Vec<usize>,
    targets: Vec<usize>,
    paths: Vec<Vec<usize>>,
    bindings: Vec<[i32; 3]>,
}

impl Projection {
    fn verify(
        &self,
        actions: &[[i32; 3]],
        costs: &[usize],
    ) -> Result<Vec<Vec<Vec<usize>>>, &'static str> {
        let n = self.moves.first().ok_or("empty model")?.len();
        if n == 0 || self.moves.len() != self.bindings.len() || self.paths.len() != actions.len() {
            return Err("unbound family");
        }
        let valid = |xs: &[usize]| {
            xs.iter().all(|i| (1..=n).contains(i))
                && xs.iter().collect::<HashSet<_>>().len() == xs.len()
        };
        if self.initial.is_empty()
            || self.initial.len() != self.targets.len()
            || !valid(&self.initial)
            || !valid(&self.targets)
            || self.moves.iter().any(|p| p.len() != n || !valid(p))
        {
            return Err("invalid occupancy or non-bijection");
        }
        let single = [self.targets.len()];
        let sizes = self.sizes.as_deref().unwrap_or(&single);
        if sizes.contains(&0)
            || sizes.iter().try_fold(0usize, |a, b| a.checked_add(*b)) != Some(self.targets.len())
        {
            return Err("unassigned or overlapping role classes");
        }
        let canonicalize = |values: &mut [usize]| {
            let mut offset = 0;
            for width in sizes {
                values[offset..offset + width].sort_unstable();
                offset += width;
            }
        };
        let mut goals = self.targets.clone();
        canonicalize(&mut goals);
        let mut traces = Vec::with_capacity(actions.len());
        for (i, path) in self.paths.iter().enumerate() {
            if path.len() != costs[i] || path.is_empty() {
                return Err("unpriced path");
            }
            let mut trace = Vec::with_capacity(path.len());
            let mut state = self.initial.clone();
            for (step, &key) in path.iter().enumerate() {
                if key == 0
                    || key > self.moves.len()
                    || (step == 0 && actions[i] != self.bindings[key - 1])
                {
                    return Err("unbound prefix");
                }
                let operation = &self.moves[key - 1];
                for position in &mut state {
                    *position = operation[*position - 1];
                }
                canonicalize(&mut state);
                if (state == goals) != (step + 1 == path.len()) {
                    return Err("path crosses or misses the objective");
                }
                trace.push(state.clone());
            }
            traces.push(trace);
        }
        Ok(traces)
    }
}

fn pairs(n: usize) -> u64 {
    let n = n as u64;
    n * n.saturating_sub(1) / 2
}

impl Request {
    pub(super) fn solve(&self) -> Result<Value, &'static str> {
        let n = self.actions.len();
        if n == 0
            || self.costs.len() != n
            || self.changes.len() != n
            || self.costs.contains(&0)
            || self.actions.iter().collect::<HashSet<_>>().len() != n
            || self.predictions.iter().any(|row| row.len() != n)
        {
            return Err("inconsistent trial domain");
        }
        let traces = self
            .proof
            .as_ref()
            .map(|p| p.verify(&self.actions, &self.costs))
            .transpose()?;
        let timing = match (&self.proof, &traces) {
            (Some(p), Some(t)) => p.inverse.as_ref().map(|g| g.verify(p, t)).transpose()?,
            _ => None,
        };
        let classes: HashSet<_> = self.predictions.iter().collect();
        let mut separated = Vec::with_capacity(n);
        let mut unknown = Vec::with_capacity(n);
        for i in 0..n {
            let mut absent = 0;
            let mut read = HashMap::new();
            let mut follow = HashMap::new();
            let mut both = HashMap::new();
            for row in &classes {
                if let Some([value, policy]) = row[i] {
                    *read.entry(value).or_insert(0usize) += 1;
                    *follow.entry(policy).or_insert(0usize) += 1;
                    *both.entry((value, policy)).or_insert(0usize) += 1;
                } else {
                    absent += 1;
                }
            }
            // Count only pairs with different readings AND different
            // continuations. No materialized pairs or pairwise scans.
            let count = pairs(classes.len() - absent)
                + both.values().copied().map(pairs).sum::<u64>()
                - read.values().copied().map(pairs).sum::<u64>()
                - follow.values().copied().map(pairs).sum::<u64>();
            separated.push(count);
            unknown.push(absent);
        }
        let score = |i: usize| {
            let at = timing.as_ref().map_or(0, |v| v.at[i]);
            (
                if self.supported { self.costs[i] } else { 0 },
                if self.supported { at } else { 0 },
                Reverse(separated[i]),
                self.costs[i],
                at,
                self.changes[i],
            )
        };
        let best = (0..n).map(score).min().ok_or("absent candidates")?;
        let tied: Vec<_> = (0..n)
            .filter(|&i| score(i) == best)
            .map(|i| i + 1)
            .collect();
        let mut result = json!({
            "selected":tied[0], "tied":tied, "separated":separated,
            "unknown":unknown,"classes":classes.len(),"traces":traces
        });
        if let Some(timing) = timing {
            result["timing"] = json!(timing);
        }
        Ok(result)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn query() -> Request {
        Request {
            actions: vec![[1, -1, -1], [2, -1, -1]],
            costs: vec![2, 1],
            changes: vec![0, 0],
            predictions: vec![
                vec![Some([1, 2]), Some([3, 1])],
                vec![Some([1, 2]), Some([3, 1])],
                vec![Some([2, 3]), Some([3, 2])],
                vec![Some([2, 2]), None],
                vec![None, Some([3, 4])],
            ],
            supported: false,
            proof: None,
        }
    }

    #[test]
    fn only_equal_roles_may_exchange_positions() {
        let mut p = Projection {
            inverse: None,
            sizes: Some(vec![1, 1]),
            moves: vec![vec![2, 1]],
            bindings: vec![[1, -1, -1]],
            paths: vec![vec![1]],
            initial: vec![1, 2],
            targets: vec![2, 1],
        };
        assert_eq!(p.verify(&p.bindings, &[1]).unwrap()[0][0], vec![2, 1]);
        p.targets = vec![1, 2];
        assert!(p.verify(&p.bindings, &[1]).is_err());
        p.sizes = Some(vec![2, 1]);
        assert!(p.verify(&p.bindings, &[1]).is_err());
    }

    #[test]
    fn partition_counts_unique_rows_without_unknown_votes() {
        let mut q = query();
        let answer = q.solve().unwrap();
        assert_eq!(answer["selected"], 1);
        assert_eq!(answer["classes"], 4);
        assert_eq!(answer["unknown"], json!([1, 1]));
        assert_eq!(answer["separated"], json!([1, 0]));
        q.supported = true;
        assert_eq!(q.solve().unwrap()["selected"], 2);
        q.costs[1] = 2;
        assert_eq!(q.solve().unwrap()["selected"], 1);
        q.predictions.clear();
        assert_eq!(q.solve().unwrap()["tied"], json!([1, 2]));
    }

    #[test]
    fn holding_is_recomputed_on_all_shortest_edges() {
        let mut request = query();
        request.costs = vec![2, 2];
        request.changes = vec![1, 0];
        request.predictions.clear();
        request.proof = Some(
            serde_json::from_value(json!({
                "moves":[[3,2,1,4],[1,4,3,2]], "initial":[1,2],"targets":[3,4],
                "bindings":request.actions,"paths":[[1,2],[2,1]],
                "inverse":{"root":4,"used":[1,2],"rows":[
                    {"id":4,"state":[1,2],"distance":2,"count":"2","edges":[[1,2],[2,3]]},
                    {"id":3,"state":[1,4],"distance":1,"count":"1","edges":[[1,1]]},
                    {"id":2,"state":[2,3],"distance":1,"count":"1","edges":[[2,1]]},
                    {"id":1,"state":[3,4],"distance":0,"count":"1","edges":[]}
                ]}
            }))
            .unwrap(),
        );
        let answer = request.solve().unwrap();
        assert_eq!(answer["selected"], 1);
        assert_eq!(
            answer["timing"],
            json!({"role":1,"site":3,"best":1,"count":"1","at":[1,2]})
        );
        let proof = request.proof.as_mut().unwrap();
        let mut domain = proof.inverse.take();
        assert_eq!(request.solve().unwrap()["selected"], 2);
        request.proof.as_mut().unwrap().inverse = domain.take();
        request.proof.as_mut().unwrap().paths.swap(0, 1);
        request.actions.swap(0, 1);
        assert!(request.solve().is_err());
    }

    #[test]
    fn checks_every_prefix_and_linked_permutation() {
        let mut q = query();
        q.proof = Some(Projection {
            inverse: None,
            sizes: None,
            moves: vec![vec![2, 3, 1, 5, 4], vec![3, 1, 2, 4, 5]],
            initial: vec![4, 1],
            targets: vec![3, 4],
            paths: vec![vec![1, 1], vec![2]],
            bindings: q.actions.clone(),
        });
        assert_eq!(
            q.solve().unwrap()["traces"],
            json!([[[2, 5], [3, 4]], [[3, 4]]])
        );
        q.proof.as_mut().unwrap().paths[0][0] = 2;
        assert!(q.solve().is_err());
        q.proof.as_mut().unwrap().paths[0][0] = 1;
        q.proof.as_mut().unwrap().moves[0][1] = 2;
        assert!(q.solve().is_err());
    }
}
