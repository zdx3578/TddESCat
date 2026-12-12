//! Exact literal masses on the immutable, active variable tree of one request.
//! Inside values use the same bond order as atddc's ones_contract. Outside
//! values differentiate the root with respect to each subtree's bond vector.

use super::{
    Atdd, BTreeMap, BTreeSet, BigInt, Diagram, Function, NodeData, One, Q, Result, Vtree, Zero,
};

type Masses = BTreeMap<usize, [Q; 2]>;

pub(super) struct LiteralMasses {
    pub total: Q,
    pub literals: Masses,
}

impl Diagram {
    pub(super) fn literal_masses(
        &self,
        requested: &BTreeSet<usize>,
        weights: &Masses,
    ) -> Result<LiteralMasses> {
        let output = match &self.function {
            Function::Constant(false) => LiteralMasses {
                total: Q::zero(),
                literals: requested
                    .iter()
                    .map(|&bit| (bit, [Q::zero(), Q::zero()]))
                    .collect(),
            },
            Function::Constant(true) => free_variables(self.variables(), requested, weights),
            // Without a batch, keep the existing conditioned contraction.
            // The two values partition the domain even for signed weights.
            Function::Canonical(_, _) if requested.len() < 2 => {
                let total = if weights.is_empty() {
                    Q::from_integer(self.natural_count().clone())
                } else {
                    self.weighted_count(weights, None)
                };
                let mut literals = Masses::new();
                if let Some(&bit) = requested.first() {
                    let negative = self.weighted_count(weights, Some((bit, false)));
                    let positive = &total - &negative;
                    literals.insert(bit, [negative, positive]);
                }
                LiteralMasses { total, literals }
            }
            Function::Canonical(data, _) => {
                contract(data, self.tree.as_ref().unwrap(), requested, weights)
            }
        };
        if output.literals.len() != requested.len()
            || output.literals.values().any(|[a, b]| a + b != output.total)
        {
            return Err("literal masses do not partition the weighted model count");
        }
        if weights.is_empty() {
            self.record_natural_count(&output.total)?;
        }
        Ok(output)
    }
}

// A tautology still ranges over every active variable. Prefix/suffix products
// also work when an entire variable's weight sums to zero.
fn free_variables(vars: &[usize], requested: &BTreeSet<usize>, weights: &Masses) -> LiteralMasses {
    if weights.is_empty() {
        let total = Q::from_integer(BigInt::one() << vars.len());
        let half = Q::from_integer(total.numer() >> 1);
        let literals = requested
            .iter()
            .map(|&bit| (bit, [half.clone(), half.clone()]))
            .collect();
        return LiteralMasses { total, literals };
    }
    let mut literals = Masses::new();
    let mut total = Q::one();
    for &bit in vars {
        let [a, b] = &weights[&bit];
        if requested.contains(&bit) {
            literals.insert(bit, [a * &total, b * &total]);
        }
        total *= a + b;
    }
    let mut suffix = Q::one();
    for &bit in vars.iter().rev() {
        if let Some([a, b]) = literals.get_mut(&bit) {
            *a *= &suffix;
            *b *= &suffix;
        }
        let [a, b] = &weights[&bit];
        suffix *= a + b;
    }
    LiteralMasses { total, literals }
}

fn contract(
    data: &Atdd,
    tree: &Vtree,
    requested: &BTreeSet<usize>,
    weights: &Masses,
) -> LiteralMasses {
    let order = tree.postorder();
    let mut bonds = vec![Vec::<Q>::new(); tree.num_nodes()];
    let mut needed = vec![false; tree.num_nodes()];
    let unit = [Q::one(), Q::one()];
    for &id in &order {
        let node = tree.node(id);
        bonds[id] = match &data.node[id] {
            NodeData::Leaf(m) => {
                let bit = node.var.unwrap();
                needed[id] = requested.contains(&bit);
                if let Some([a, b]) = weights.get(&bit) {
                    (0..m.r).map(|i| m.at(i, 0) * a + m.at(i, 1) * b).collect()
                } else {
                    (0..m.r).map(|i| m.at(i, 0) + m.at(i, 1)).collect()
                }
            }
            NodeData::Internal(slices) => {
                let (l, r) = (node.left.unwrap(), node.right.unwrap());
                needed[id] = needed[l] || needed[r];
                slices
                    .iter()
                    .map(|m| {
                        let mut value = Q::zero();
                        for (j, x) in bonds[l].iter().enumerate() {
                            if x.is_zero() {
                                continue;
                            }
                            for (k, y) in bonds[r].iter().enumerate() {
                                let w = m.at(j, k);
                                if !w.is_zero() && !y.is_zero() {
                                    value += x * w * y;
                                }
                            }
                        }
                        value
                    })
                    .collect()
            }
        };
    }

    // Every vtree node has a single parent. After that parent reads both
    // children's inside values, reuse their slots for the outside vectors.
    let total = std::mem::replace(&mut bonds[tree.root()][0], Q::one());
    let mut literals = Masses::new();
    for &id in order.iter().rev() {
        if !needed[id] {
            continue;
        }
        let node = tree.node(id);
        let outside = std::mem::take(&mut bonds[id]);
        match &data.node[id] {
            NodeData::Leaf(m) => {
                let bit = node.var.unwrap();
                let labels = weights.get(&bit).unwrap_or(&unit);
                let mass = std::array::from_fn(|col| {
                    let derivative: Q = outside
                        .iter()
                        .enumerate()
                        .map(|(i, d)| d * m.at(i, col))
                        .sum();
                    derivative * &labels[col]
                });
                literals.insert(bit, mass);
            }
            NodeData::Internal(slices) => {
                let (l, r) = (node.left.unwrap(), node.right.unwrap());
                let mut left = vec![Q::zero(); if needed[l] { bonds[l].len() } else { 0 }];
                let mut right = vec![Q::zero(); if needed[r] { bonds[r].len() } else { 0 }];
                for (d, m) in outside.iter().zip(slices) {
                    if d.is_zero() {
                        continue;
                    }
                    for (j, x) in bonds[l].iter().enumerate() {
                        for (k, y) in bonds[r].iter().enumerate() {
                            let w = m.at(j, k);
                            if w.is_zero() {
                                continue;
                            }
                            // A zero child value can have a nonzero derivative.
                            let factor = d * w;
                            if needed[l] && !y.is_zero() {
                                left[j] += &factor * y;
                            }
                            if needed[r] && !x.is_zero() {
                                right[k] += &factor * x;
                            }
                        }
                    }
                }
                bonds[l] = left;
                bonds[r] = right;
            }
        }
    }
    LiteralMasses { total, literals }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::diagram::{Combine, CountingSemiring, Formula, Layout, TreeStyle, count_measure};

    fn q(n: i64, d: i64) -> Q {
        Q::new(n.into(), d.into())
    }

    fn compare(model: &Diagram, target: &Diagram, bits: &[usize], weights: &Masses) {
        let wire = |x: &Q| (x.numer().to_string(), x.denom().to_string());
        let entries = weights
            .iter()
            .map(|(&bit, [a, b])| (bit, [wire(a), wire(b)]))
            .collect();
        let semiring = if weights.is_empty() {
            CountingSemiring::NaturalCount
        } else {
            CountingSemiring::RationalSumProduct
        };
        let actual = model
            .count_literals(target, semiring, bits.to_vec(), entries)
            .unwrap();
        let joint = model.combine(target, Combine::And).unwrap();
        let reference = |fixed| {
            let total = model.weighted_count(weights, fixed);
            let hits = joint.weighted_count(weights, fixed);
            serde_json::to_value(count_measure(&total, &hits)).unwrap()
        };
        assert_eq!(
            serde_json::to_value(actual.unconditional).unwrap(),
            reference(None)
        );
        assert_eq!(actual.literals.len(), bits.len());
        for (row, &bit) in actual.literals.into_iter().zip(bits) {
            assert_eq!(row.bit, bit);
            assert_eq!(
                serde_json::to_value(row.negative).unwrap(),
                reference(Some((bit, false)))
            );
            assert_eq!(
                serde_json::to_value(row.positive).unwrap(),
                reference(Some((bit, true)))
            );
        }
    }

    #[test]
    fn signed_masses_follow_the_current_tree_and_request_order() {
        let cube = |literals| Formula::Cube { literals };
        for style in [TreeStyle::Balanced, TreeStyle::RightLinear] {
            let layout = Layout {
                order: vec![2, 0, 3, 1],
                style,
                edits: vec![],
            };
            let model = Diagram::compile(
                layout.clone(),
                Formula::Or {
                    args: vec![cube(vec![(0, false)]), cube(vec![(2, true)])],
                },
            )
            .unwrap();
            let target = Diagram::compile(layout, cube(vec![(1, true), (0, true)])).unwrap();
            let mut weights = Masses::from([
                (0, [q(1, 3), q(2, 3)]),
                (1, [q(-7, 5), q(7, 5)]),
                (2, [Q::zero(), q(3, 7)]),
                (3, [q(3, 4), q(1, 4)]),
            ]);
            let original = serde_json::to_value(model.export()).unwrap();
            for bits in [&[3, 1, 2, 0][..], &[2, 0], &[1], &[]] {
                compare(&model, &target, bits, &weights);
            }
            compare(&model, &model, &[3, 1], &Masses::new());
            assert_eq!(serde_json::to_value(model.export()).unwrap(), original);
            let model = model.forget_or_condition(1, None).unwrap();
            let target = target.forget_or_condition(1, Some(true)).unwrap();
            weights.remove(&1);
            compare(&model, &target, &[3, 0], &weights);
            let root = model.tree.as_ref().unwrap().root();
            let left = model.tree.as_ref().unwrap().is_left_rotatable(root);
            let model = model.rotated(root, left).unwrap();
            let target = target.rotated(root, left).unwrap();
            let restored = Diagram::restore(model.export()).unwrap();
            compare(&restored, &target, &[0, 3, 2], &weights);
        }
    }

    #[test]
    fn free_variables_keep_cancelling_mass_without_dividing_by_zero() {
        let layout = Layout {
            order: vec![2, 0, 1],
            style: TreeStyle::Balanced,
            edits: vec![],
        };
        let all = Diagram::compile(layout.clone(), Formula::Constant { value: true }).unwrap();
        let none = Diagram::compile(layout.clone(), Formula::Constant { value: false }).unwrap();
        let fixed = Diagram::compile(
            layout,
            Formula::Cube {
                literals: vec![(0, true)],
            },
        )
        .unwrap();
        let weights = Masses::from([
            (0, [q(-1, 2), q(1, 2)]),
            (1, [Q::zero(), q(2, 3)]),
            (2, [Q::one(), Q::one()]),
        ]);
        for (a, b) in [
            (&all, &fixed),
            (&fixed, &all),
            (&none, &fixed),
            (&fixed, &none),
        ] {
            compare(a, b, &[1, 0], &weights);
        }
        let masses = all
            .literal_masses(&BTreeSet::from([0, 1]), &weights)
            .unwrap();
        assert!(masses.total.is_zero());
        assert_eq!(masses.literals[&0], [q(-2, 3), q(2, 3)]);
        let scalar = Diagram::compile(
            Layout {
                order: vec![],
                style: TreeStyle::Balanced,
                edits: vec![],
            },
            Formula::Constant { value: true },
        )
        .unwrap();
        compare(&scalar, &scalar, &[], &Masses::new());
    }
}
