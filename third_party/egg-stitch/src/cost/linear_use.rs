//! One-site typed patterns. This index is local to an immutable search round.
//!
//! A single matching e-class is not sufficient: a class may occur multiple
//! times, or a single occurrence may benefit from sharing repeated arguments.
//! Under the guards below a candidate has at most one substitution. A closed
//! argument would be rejected by has_useless_var. Each remaining argument
//! carries a free slot and cannot occur twice in a linear term. Inlining the
//! only call thus uses the argument terms at most once each, removes the call
//! and eliminates the parameter leaves. Its cost cannot beat the original
//! minimum. Descendants only restrict the matches, so the same proof applies.

use super::{CostCache, Id, StitchEgraph, StitchLanguage};
use crate::lang::{Op, OpChildrenLanguage, OpDB};
use rustc_hash::FxHashSet;
use std::any::TypeId;

pub(crate) struct LinearUse {
    simple: Vec<bool>,
    answers: Vec<Option<bool>>,
    marked: Vec<Option<Id>>,
    ancestors: Vec<Id>,
}

pub(super) fn supported<L: StitchLanguage>(graph: &StitchEgraph<L>) -> bool {
    graph.analysis.typed.is_some() && TypeId::of::<L>() == TypeId::of::<OpChildrenLanguage<OpDB<Op>>>()
}

impl LinearUse {
    pub(crate) fn new<L: StitchLanguage>(graph: &StitchEgraph<L>, cache: &CostCache) -> Option<Self> {
        if !supported(graph) {
            return None;
        }
        let n = cache.visit_order.iter().copied().map(usize::from).max()? + 1;
        let mut simple = vec![false; n];
        let mut visited = vec![false; n];
        let mut shapes = FxHashSet::default();
        for &id in &cache.visit_order {
            let class = &graph[id];
            shapes.clear();
            let mut eligible = true;
            for node in &class.nodes {
                let children = node.children();
                // The expansion action fixes the discriminant and arity.
                // Two different child tuples with that shape are ambiguous.
                if class.nodes.len() > 1 && !shapes.insert((node.discriminant(), children.len())) {
                    eligible = false;
                }
                let mut slots = 0;
                for &child in children {
                    let child = graph.find(child);
                    let i = usize::from(child);
                    if !visited[i] {
                        return None; // cycle: retain the general search
                    }
                    eligible &= simple[i];
                    slots += graph[child].data.fv.len();
                }
                // The first-order typed bridge checks identical free slots on
                // every equality. Union size equals sum iff siblings are disjoint.
                eligible &= children.is_empty() || slots == class.data.fv.len();
            }
            simple[usize::from(id)] = eligible;
            visited[usize::from(id)] = true;
        }
        Some(Self {
            simple,
            answers: vec![None; n],
            marked: vec![None; n],
            ancestors: Vec::new(),
        })
    }

    pub(crate) fn single_site<L: StitchLanguage>(
        &mut self,
        graph: &StitchEgraph<L>,
        cache: &CostCache,
        matched: Id,
    ) -> bool {
        let matched = graph.find(matched);
        let i = usize::from(matched);
        if !self.simple.get(i).copied().unwrap_or(false) {
            return false;
        }
        if let Some(answer) = self.answers[i] {
            return answer;
        }
        // Follow only the reverse dependency cone. Alternative enodes do
        // not co-occur. Two positions of one enode do (including aliases).
        self.ancestors.clear();
        self.ancestors.push(matched);
        self.marked[i] = Some(matched);
        let mut cursor = 0;
        while cursor < self.ancestors.len() {
            let child = self.ancestors[cursor];
            cursor += 1;
            if let Some(parents) = cache.parents_of.get(&child) {
                for &parent in parents {
                    let Some(mark) = self.marked.get_mut(usize::from(parent)) else {
                        continue; // unreachable parent
                    };
                    if *mark != Some(matched) {
                        *mark = Some(matched);
                        self.ancestors.push(parent);
                    }
                }
            }
        }
        let unique = self.ancestors.iter().all(|&id| {
            graph[id].nodes.iter().all(|node| {
                node.children()
                    .iter()
                    .filter(|&&child| self.marked.get(usize::from(graph.find(child))) == Some(&Some(matched)))
                    .nth(1)
                    .is_none()
            })
        });
        self.answers[i] = Some(unique);
        unique
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::best_first::best_first;
    use crate::lang::{OpChildren, PortTypes, StitchAnalysis, TypedSearch, Weights};
    use crate::shared::SharedData;
    use clap::Parser;
    use egg::RecExpr;

    type Node = OpChildrenLanguage<OpDB<Op>>;
    type Graph = StitchEgraph<Node>;
    type Data = SharedData<OpChildren, OpDB<Op>>;

    fn graph() -> Graph {
        let ports = [
            ("$0", 0),
            ("$1", 0),
            ("$2", 0),
            ("a", 0),
            ("b", 0),
            ("f", 1),
            ("g", 1),
            ("p", 2),
            ("q", 2),
        ]
        .into_iter()
        .map(|(symbol, n)| {
            (
                symbol.to_owned(),
                PortTypes {
                    inputs: vec![1; n],
                    output: 1,
                },
            )
        })
        .collect();
        Graph::new(StitchAnalysis {
            weights: Weights::default(),
            typed: Some(std::sync::Arc::new(TypedSearch {
                ports,
                deadline: None,
                max_egraph_nodes: None,
                max_live_states: None,
                max_relation_nodes: None,
                apply_chunk_rows: 16,
                check_managed: || {},
                observe_rows: |_| {},
            })),
        })
    }

    fn add(graph: &mut Graph, source: &str) -> Id {
        graph.add_expr(&source.parse::<RecExpr<Node>>().unwrap())
    }

    fn corpus(source: &str) -> Data {
        let mut graph = graph();
        let root = add(&mut graph, &format!("(programs {source})"));
        graph.rebuild();
        Data::new(graph, root)
    }

    fn indexed(source: &str, term: &str) -> bool {
        let mut data = corpus(source);
        let id = add(&mut data.egraph, term);
        let cache = CostCache::new(&data.egraph, data.root);
        let mut index = LinearUse::new(&data.egraph, &cache).unwrap();
        let value = index.single_site(&data.egraph, &cache, id);
        assert_eq!(value, index.single_site(&data.egraph, &cache, id));
        value
    }

    #[test]
    fn a_single_matching_class_is_not_always_linear_or_single_use() {
        assert!(indexed("(p (f $0) $1)", "(p (f $0) $1)"));
        assert!(!indexed("(p (f $0) $0)", "(p (f $0) $0)"));
        assert!(!indexed("(p (f $0) (f $0))", "(f $0)"));
        assert!(!indexed("(p (f $0) (g (f $0)))", "(f $0)"));
        assert!(!indexed("(f $0) (f $0)", "(f $0)"));
    }

    #[test]
    fn alternatives_do_not_duplicate_a_call_but_ambiguous_bindings_matter() {
        let mut data = corpus("(f (p $0 $1))");
        let g = &mut data.egraph;
        let inner = add(g, "(p $0 $1)");
        let a = add(g, "(f (p $0 $1))");
        let b = add(g, "(g (p $0 $1))");
        g.union(a, b);
        g.rebuild();
        let cache = CostCache::new(g, data.root);
        let mut index = LinearUse::new(g, &cache).unwrap();
        assert!(index.single_site(g, &cache, inner));
        assert!(index.single_site(g, &cache, a));
        let swapped = add(g, "(p $1 $0)");
        g.union(inner, swapped);
        g.rebuild();
        let cache = CostCache::new(g, data.root);
        let mut index = LinearUse::new(g, &cache).unwrap();
        assert!(!index.single_site(g, &cache, inner));
        assert!(!index.single_site(g, &cache, a));
        let leaf = add(g, "$0");
        let expanded = add(g, "(f $0)");
        g.union(leaf, expanded);
        g.rebuild();
        let cache = CostCache::new(g, data.root);
        assert!(LinearUse::new(g, &cache).is_none());
    }

    fn search(data: Data, bound: &str, constants: bool) -> (usize, usize) {
        let mut args = crate::Args::try_parse_from([
            "test",
            "--search",
            "best-first",
            "--freeze-rule",
            "on",
            "--lower-bound",
            bound,
        ])
        .unwrap();
        args.opt_seen = true;
        args.opt_dedup_by_match = false;
        args.opt_dominance_reuse = false;
        args.opt_useless_frozen = false;
        args.opt_useless_inline = false;
        args.allow_useless_vars = constants;
        args.max_arity = 1000;
        args.num_steps = None;
        args.normalize();
        let run = best_first(data, &args);
        assert_eq!(run.heap_size_at_end, 0);
        (
            run.best.map_or(run.original_size, |(cost, _)| cost),
            run.num_expansions,
        )
    }

    #[test]
    fn typed_cost_matches_unpruned_search_including_profitable_sharing() {
        let mut reduced = 0;
        for left in ["a", "$0", "(f $0)", "(p $0 $1)", "(f (g (f (g $0))))"] {
            for right in ["b", "$0", "(g $1)", "(p $1 $0)", "(f (g (f (g $0))))"] {
                for source in [
                    format!("(p {left} {right})"),
                    format!("(q (p {left} {right}) (p $1 $2))"),
                    format!("(f (p {left} {right})) (f (p {left} {right}))"),
                ] {
                    let full = search(corpus(&source), "off", false);
                    let fast = search(corpus(&source), "on", false);
                    assert_eq!(full.0, fast.0, "{source}");
                    reduced += usize::from(fast.1 < full.1);
                }
            }
        }
        assert!(reduced > 0);
        for (term, constants) in [("$0", false), ("a", true)] {
            let arg = format!("(g (f (g (f (g {term})))))");
            let data = corpus(&format!("(p {arg} {arg})"));
            let original = data.egraph[data.root].data.size as usize;
            let full = search(data.clone(), "off", constants);
            let fast = search(data, "on", constants);
            assert!(full.0 < original);
            assert_eq!(full.0, fast.0);
        }
    }
}
