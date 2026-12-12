//! Exact cardinality of a fixed Boolean diagram over its entire active tree.

use super::{BigInt, Diagram, Function, One, Q, Result, Zero};
use atddc::atdd::intcount::IntKernel;

impl Diagram {
    pub fn count(&self) -> String {
        self.natural_count().to_string()
    }

    // IntKernel needs a Boolean function. Diagram::restore verifies this even
    // for imported tensors. Never use this route on general rational factors.
    // Keep only the exact scalar, not a second copy of the tensor.
    pub(super) fn natural_count(&self) -> &BigInt {
        self.cardinality.get_or_init(|| match &self.function {
            Function::Constant(false) => BigInt::zero(),
            Function::Constant(true) => BigInt::one() << self.variables().len(),
            Function::Canonical(data, _) => {
                let tree = self.tree.as_ref().unwrap();
                let count = IntKernel::build(data, tree).count(tree);
                debug_assert_eq!(data.model_count(tree), Q::from_integer(count.clone()));
                count
            }
        })
    }

    // The inside pass already computed this same total for a natural batch.
    pub(super) fn record_natural_count(&self, total: &Q) -> Result<()> {
        if !total.denom().is_one()
            || total.numer() < &BigInt::zero()
            || self.cardinality.get_or_init(|| total.numer().clone()) != total.numer()
        {
            return Err("natural batch disagrees with the active diagram cardinality");
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::super::{
        BTreeMap, BTreeSet, BigInt, Combine, Diagram, Formula, Function, Layout, One, Q, TreeStyle,
    };
    use atddc::atdd::intcount::IntKernel;
    use std::hint::black_box;
    use std::time::Instant;

    fn disjunction(size: usize) -> Diagram {
        let layout = Layout {
            order: (0..size).collect(),
            style: TreeStyle::Balanced,
            edits: vec![],
        };
        let args = (0..size.min(8))
            .map(|i| Formula::Cube {
                literals: vec![(i, true), ((i + size / 2) % size, true)],
            })
            .collect();
        Diagram::compile(layout, Formula::Or { args }).unwrap()
    }

    fn check_count(model: &Diagram) {
        let rational = model.weighted_count(&BTreeMap::new(), None);
        assert_eq!(rational.denom(), &BigInt::one());
        assert_eq!(model.count(), rational.numer().to_string());
        assert_eq!(model.cardinality.get(), Some(rational.numer()));
    }

    #[test]
    fn cardinality_scoped_to_the_entire_current_diagram() {
        let model = disjunction(6);
        check_count(&model);
        let other = model.negate().unwrap();
        check_count(&other);
        let root = model.tree.as_ref().unwrap().root();
        for derived in [
            model.combine(&other, Combine::And).unwrap(),
            model.combine(&other, Combine::Or).unwrap(),
            model.forget_or_condition(0, None).unwrap(),
            model.forget_or_condition(1, Some(false)).unwrap(),
            model.rotated(root, true).unwrap(),
            Diagram::restore(model.export()).unwrap(),
        ] {
            assert!(derived.cardinality.get().is_none());
            check_count(&derived);
        }
        check_count(&model);
    }

    #[test]
    fn batch_shares_only_unweighted_cardinality() {
        let model = disjunction(4);
        let bits = BTreeSet::from([0, 3]);
        let weights = (0..4).map(|bit| (bit, [Q::one(), -Q::one()])).collect();
        model.literal_masses(&bits, &weights).unwrap();
        assert!(model.cardinality.get().is_none());
        let batch = model.literal_masses(&bits, &BTreeMap::new()).unwrap();
        assert_eq!(model.cardinality.get(), Some(batch.total.numer()));
        check_count(&model);
        assert!(model
            .record_natural_count(&(batch.total + Q::one()))
            .is_err());
        model.literal_masses(&bits, &weights).unwrap();
        check_count(&model);
    }

    #[test]
    fn integer_overflow_uses_exact_arbitrary_precision() {
        let layout = Layout {
            order: (0..132).collect(),
            style: TreeStyle::Balanced,
            edits: vec![],
        };
        let model = Diagram::compile(
            layout,
            Formula::Cube {
                literals: vec![(90, false)],
            },
        )
        .unwrap();
        let Function::Canonical(data, _) = &model.function else {
            unreachable!()
        };
        let tree = model.tree.as_ref().unwrap();
        assert!(!IntKernel::build(data, tree).is_fast());
        assert_eq!(model.natural_count(), &(BigInt::one() << 131));
        check_count(&model);
    }

    #[test]
    #[ignore = "manual finite comparison includes the integer kernel build"]
    fn scalar_costs() {
        for size in [4, 8, 10, 12] {
            let model = disjunction(size);
            let Function::Canonical(data, _) = &model.function else {
                unreachable!()
            };
            let tree = model.tree.as_ref().unwrap();
            let kernel = IntKernel::build(data, tree);
            assert_eq!(kernel.count(tree), data.model_count(tree).to_integer());
            let measure = |f: &dyn Fn()| {
                let start = Instant::now();
                for _ in 0..20 {
                    f()
                }
                start.elapsed() / 20
            };
            let original = measure(&|| {
                black_box(data.model_count(tree));
            });
            let integer = measure(&|| {
                black_box(IntKernel::build(data, tree).count(tree));
            });
            let query = measure(&|| {
                black_box(kernel.count(tree));
            });
            eprintln!("{size} bits: rational {original:?}, integer including build {integer:?}, integer only {query:?}");
        }
    }
}
