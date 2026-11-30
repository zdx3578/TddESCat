//! Ordinary signed sum-product marginals. The Boolean artifact importer and its
//! truth qualification are separate. A zero marginal can contain cancelling paths.
use std::collections::BTreeSet;

use atddc::atdd::combine::{hadamard, term};
use atddc::atdd::contract::ones_contract;
use atddc::atdd::linalg::Q;
use atddc::vtree::Vtree;
use num_traits::Zero;
use serde::Deserialize;

use crate::diagram::{Block, Layout, checked_tensor, coefficient};

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Marginal {
    layout: Layout,
    network: Network,
    assignment: Vec<(usize, bool)>,
}

#[derive(Debug, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
enum Network {
    Scalar { value: (String, String) },
    Tree { blocks: Vec<Block> },
    Terms { terms: Vec<WeightedTerm> },
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct WeightedTerm {
    literals: Vec<(usize, bool)>,
    weight: (String, String),
}

fn validate_literals(
    literals: &[(usize, bool)],
    domain: &BTreeSet<usize>,
) -> Result<(), &'static str> {
    let mut seen = BTreeSet::new();
    for &(bit, _) in literals {
        if !domain.contains(&bit) {
            return Err("literal is outside the remaining tensor domain");
        }
        if !seen.insert(bit) {
            return Err("repeated literal in tensor assignment");
        }
    }
    Ok(())
}

impl Marginal {
    pub fn contract(self) -> Result<Q, &'static str> {
        let tree = self.layout.tree()?;
        let domain = tree
            .as_ref()
            .map(Vtree::leaf_order)
            .unwrap_or_default()
            .iter()
            .copied()
            .collect();
        validate_literals(&self.assignment, &domain)?;
        match self.network {
            Network::Scalar { value } => {
                if tree.is_some() {
                    return Err("a scalar requires an empty tensor domain");
                }
                coefficient(value)
            }
            Network::Tree { blocks } => {
                let tree = tree.ok_or("a tensor with blocks requires a nonempty domain")?;
                let mut tensor = checked_tensor(blocks, &tree)?;
                if !self.assignment.is_empty() {
                    tensor = hadamard(&tensor, &term(&tree, &self.assignment), &tree);
                }
                Ok(ones_contract(&tensor, &tree, tree.root()).swap_remove(0))
            }
            Network::Terms { terms } => {
                let mut total = Q::zero();
                for entry in terms {
                    validate_literals(&entry.literals, &domain)?;
                    let weight = coefficient(entry.weight)?;
                    let Some(tree) = &tree else {
                        total += weight;
                        continue;
                    };
                    let mut literals = entry.literals;
                    if self
                        .assignment
                        .iter()
                        .any(|(bit, b)| literals.contains(&(*bit, !*b)))
                    {
                        continue;
                    }
                    for literal in &self.assignment {
                        if !literals.contains(literal) {
                            literals.push(*literal);
                        }
                    }
                    // The sum of rank-one tensors is linear, so each term can
                    // release its bond allocation before the next term is built.
                    total += weight
                        * ones_contract(&term(tree, &literals), tree, tree.root()).swap_remove(0);
                }
                Ok(total)
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::Marginal;
    use atddc::atdd::linalg::Q;
    use serde_json::{Value, json};

    fn query(order: Value, network: Value, assignment: Value) -> Result<Q, &'static str> {
        let q: Marginal = serde_json::from_value(json!({
            "layout":{"style":"balanced","order":order},
            "network":network,"assignment":assignment
        }))
        .unwrap();
        q.contract()
    }

    #[test]
    fn partial_signed_marginal_checks_all_terms_and_domain() {
        let terms = json!({"kind":"terms","terms":[
            {"literals":[[0,false]],"weight":["-2","3"]},
            {"literals":[[0,true]],"weight":["2","3"]}
        ]});
        assert_eq!(
            query(json!([0, 1]), terms.clone(), json!([])),
            Ok(Q::from_integer(0.into()))
        );
        assert_eq!(
            query(json!([1, 0]), terms.clone(), json!([[0, false]])),
            Ok(Q::new((-4).into(), 3.into()))
        );
        assert!(query(json!([0]), terms.clone(), json!([[0, false], [0, true]])).is_err());
        assert!(query(json!([1, 0]), terms.clone(), json!([[2, true]])).is_err());
        let invalid = json!({"kind":"terms","terms":[{"literals":[[0,true]],"weight":["2","4"]}]});
        assert!(query(json!([0]), invalid, json!([[0, false]])).is_err());
        assert_eq!(
            query(
                json!([]),
                json!({"kind":"scalar","value":["-5","13"]}),
                json!([])
            ),
            Ok(Q::new((-5).into(), 13.into()))
        );
        assert!(
            query(
                json!([0]),
                json!({"kind":"scalar","value":["-5","13"]}),
                json!([])
            )
            .is_err()
        );
    }
}
