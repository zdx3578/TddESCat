mod common;
mod diagram;
mod rational;

use std::collections::{HashMap, HashSet};
use std::io::{self, BufRead, Write};
use std::time::{SystemTime, UNIX_EPOCH};

use diagram::{Artifact, Combine, CountingSemiring, Diagram, Formula, Layout, LiteralWeights};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::sync::OnceLock;

const PROTOCOL: &str = "compute/v2";
type OperationResult = Result<Value, (&'static str, &'static str)>;

#[derive(Clone, Debug, Deserialize, Eq, Hash, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
struct Lease {
    session: String,
    object: u64,
    lease_id: String,
}

#[derive(Debug, Deserialize)]
#[serde(
    tag = "operation",
    content = "payload",
    rename_all = "snake_case",
    deny_unknown_fields
)]
enum Operation {
    Capabilities,
    CommonExperiment(common::Request),
    ContractRational(rational::Marginal),
    CompileBool {
        layout: Layout,
        formula: Formula,
    },
    ApplyBool {
        left: Lease,
        right: Lease,
        op: Combine,
    },
    NegateBool {
        value: Lease,
        domain: Lease,
    },
    ConditionBool {
        value: Lease,
        bit: usize,
        selected: bool,
    },
    ProjectBool {
        value: Lease,
        bits: Vec<usize>,
    },
    CountModels {
        value: Lease,
    },
    CountLiterals {
        value: Lease,
        target: Lease,
        semiring: CountingSemiring,
        bits: Vec<usize>,
        weights: LiteralWeights,
    },
    EvaluateBool {
        value: Lease,
        assignment: Vec<(usize, bool)>,
    },
    EvaluateBoolBatch {
        value: Lease,
        assignments: Vec<Vec<(usize, bool)>>,
    },
    EqualBool {
        left: Lease,
        right: Lease,
    },
    EntailsBool {
        left: Lease,
        right: Lease,
    },
    RotateBool {
        value: Lease,
        node: usize,
        left: bool,
    },
    Describe {
        value: Lease,
    },
    ExportCanonical {
        value: Lease,
    },
    ImportCanonical {
        artifact: Artifact,
    },
    Acquire {
        value: Lease,
        lease_id: String,
    },
    Release {
        value: Lease,
    },
}

struct Entry {
    diagram: Diagram,
    leases: HashSet<String>,
}

struct Session {
    name: String,
    next_id: u64,
    objects: HashMap<u64, Entry>,
    released: HashSet<Lease>,
}

fn input_error(reason: &'static str) -> (&'static str, &'static str) {
    ("invalid_input", reason)
}

fn compatibility_error(reason: &'static str) -> (&'static str, &'static str) {
    if reason == "different active variable trees" {
        ("unsupported", reason)
    } else {
        input_error(reason)
    }
}

impl Session {
    fn new() -> Self {
        let time = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        Self {
            name: format!("{}-{time}", std::process::id()),
            next_id: 0,
            objects: HashMap::new(),
            released: HashSet::new(),
        }
    }

    fn put(&mut self, diagram: Diagram) -> Value {
        let object = self.next_id;
        self.next_id += 1;
        let lease_id = "initial".to_string();
        self.objects.insert(
            object,
            Entry {
                diagram,
                leases: HashSet::from([lease_id.clone()]),
            },
        );
        json!(Lease {
            session: self.name.clone(),
            object,
            lease_id
        })
    }

    fn get(&self, lease: &Lease) -> Result<&Diagram, (&'static str, &'static str)> {
        if lease.session != self.name {
            return Err(("invalidated", "different worker session"));
        }
        self.objects
            .get(&lease.object)
            .filter(|entry| entry.leases.contains(&lease.lease_id))
            .map(|entry| &entry.diagram)
            .ok_or(("invalidated", "object or lease expired"))
    }

    fn dispatch(&mut self, operation: Operation) -> OperationResult {
        use Operation::*;
        Ok(match operation {
            Capabilities => json!({
                "session":self.name, "backend":"atddc",
                "version":"0.1.0", "adapter_version":env!("CARGO_PKG_VERSION"),
                "algebra":"finite_complete_bool", "algebras":["finite_complete_bool","rational_sum_product"], "numeric":"exact_rational",
                "tree_conversion":"checked_local_rotation",
                "operations":[
                    "capabilities","common_experiment","contract_rational","compile_bool","apply_bool","negate_bool",
                    "condition_bool","project_bool","count_models","count_literals","evaluate_bool",
                    "evaluate_bool_batch","equal_bool","entails_bool","rotate_bool",
                    "describe","export_canonical","import_canonical","acquire","release"
                ],
                "artifact_schema":1
            }),
            CommonExperiment(query) => query.solve().map_err(input_error)?,
            ContractRational(query) => {
                let value = query.contract().map_err(input_error)?;
                json!({"numerator": value.numer().to_string(), "denominator": value.denom().to_string()})
            }
            CompileBool { layout, formula } => {
                self.put(Diagram::compile(layout, formula).map_err(input_error)?)
            }
            ApplyBool { left, right, op } => self.put(
                self.get(&left)?
                    .combine(self.get(&right)?, op)
                    .map_err(compatibility_error)?,
            ),
            NegateBool { value, domain } => {
                let not = self.get(&value)?.negate().map_err(input_error)?;
                self.put(
                    not.combine(self.get(&domain)?, Combine::And)
                        .map_err(compatibility_error)?,
                )
            }
            ConditionBool {
                value,
                bit,
                selected,
            } => self.put(
                self.get(&value)?
                    .forget_or_condition(bit, Some(selected))
                    .map_err(input_error)?,
            ),
            ProjectBool { value, bits } => {
                let mut diagram = self.get(&value)?.clone();
                for bit in bits {
                    diagram = diagram
                        .forget_or_condition(bit, None)
                        .map_err(input_error)?;
                }
                self.put(diagram)
            }
            CountModels { value } => json!(self.get(&value)?.count()),
            CountLiterals {
                value,
                target,
                semiring,
                bits,
                weights,
            } => json!(
                self.get(&value)?
                    .count_literals(self.get(&target)?, semiring, bits, weights)
                    .map_err(compatibility_error)?
            ),
            EvaluateBool { value, assignment } => {
                json!(
                    self.get(&value)?
                        .evaluate(&assignment)
                        .map_err(input_error)?
                )
            }
            EvaluateBoolBatch { value, assignments } => {
                let diagram = self.get(&value)?;
                let answers = assignments
                    .iter()
                    .map(|point| diagram.evaluate(point))
                    .collect::<Result<Vec<_>, _>>()
                    .map_err(input_error)?;
                json!(answers)
            }
            EqualBool { left, right } => json!(
                self.get(&left)?
                    .equal(self.get(&right)?)
                    .map_err(compatibility_error)?
            ),
            EntailsBool { left, right } => {
                let counterexample = self
                    .get(&left)?
                    .counterexample(self.get(&right)?)
                    .map_err(compatibility_error)?;
                json!({"entailed":counterexample.is_none(),"counterexample":counterexample})
            }
            RotateBool { value, node, left } => {
                self.put(self.get(&value)?.rotated(node, left).map_err(input_error)?)
            }
            Describe { value } => json!({"variables":self.get(&value)?.variables()}),
            ExportCanonical { value } => json!(self.get(&value)?.export()),
            ImportCanonical { artifact } => {
                self.put(Diagram::restore(artifact).map_err(input_error)?)
            }
            Acquire { value, lease_id } => {
                self.get(&value)?;
                if lease_id.is_empty() {
                    return Err(input_error("missing lease identity"));
                }
                let acquired = Lease { lease_id, ..value };
                if self.released.contains(&acquired) {
                    return Err(("invalidated", "lease already released"));
                }
                self.objects
                    .get_mut(&acquired.object)
                    .unwrap()
                    .leases
                    .insert(acquired.lease_id.clone());
                json!(acquired)
            }
            Release { value } => {
                if self.released.contains(&value) {
                    return Ok(json!(true));
                }
                self.get(&value)?;
                let entry = self.objects.get_mut(&value.object).unwrap();
                entry.leases.remove(&value.lease_id);
                if entry.leases.is_empty() {
                    self.objects.remove(&value.object);
                }
                self.released.insert(value);
                json!(true)
            }
        })
    }
}

fn backend_pin() -> &'static str {
    static PIN: OnceLock<String> = OnceLock::new();
    PIN.get_or_init(|| {
        // The namespace may expose a bind-mounted executable under a different
        // pathname, or a build may replace the path while this process is live.
        #[cfg(target_os = "linux")]
        let image = std::fs::read("/proc/self/exe");
        #[cfg(not(target_os = "linux"))]
        let image = std::env::current_exe().and_then(std::fs::read);
        let bytes = image
            .or_else(|err| {
                std::env::args_os()
                    .next()
                    .ok_or(err)
                    .and_then(std::fs::read)
            })
            .expect("running executable bytes");
        format!("{:x}", Sha256::digest(bytes))
    })
}

fn wire_hash(value: &Value) -> String {
    fn write(value: &Value, h: &mut Sha256) {
        match value {
            Value::Null => h.update(b"n"),
            Value::Bool(b) => h.update(if *b { b"t" } else { b"f" }),
            Value::Number(n) if n.is_f64() => {
                h.update(format!("d{:016x};", n.as_f64().unwrap().to_bits()))
            }
            Value::Number(n) => h.update(format!("i{n};")),
            Value::String(s) => {
                h.update(format!("s{}:", s.len()));
                h.update(s.as_bytes());
            }
            Value::Array(items) => {
                h.update(b"[");
                for item in items {
                    write(item, h);
                }
                h.update(b"]");
            }
            Value::Object(object) => {
                h.update(b"{");
                let mut fields: Vec<_> = object.iter().collect();
                fields.sort_by_key(|(k, _)| *k);
                for (k, v) in fields {
                    write(&Value::String(k.clone()), h);
                    write(v, h);
                }
                h.update(b"}");
            }
        }
    }
    let mut hash = Sha256::new();
    write(value, &mut hash);
    format!("{:x}", hash.finalize())
}

fn request(session: &mut Session, line: &str) -> Value {
    let Ok(Value::Object(mut request)) = serde_json::from_str::<Value>(line) else {
        return outcome(
            Value::Null,
            Value::Null,
            Value::Null,
            json!({}),
            json!([]),
            Err(input_error("invalid request JSON")),
        );
    };
    let id = request.remove("request_id").unwrap_or(Value::Null);
    let snapshot = request.remove("snapshot").unwrap_or(Value::Null);
    let op = request.get("operation").cloned().unwrap_or(Value::Null);
    let mut binding = serde_json::Map::new();
    for field in [
        "backend_pin",
        "input_digest",
        "config_digest",
        "evidence_cutoff",
    ] {
        binding.insert(
            field.to_owned(),
            request.remove(field).unwrap_or(Value::Null),
        );
    }
    let payload = request.get("payload").cloned().unwrap_or_else(|| json!({}));
    let reads: Vec<_> = payload
        .as_object()
        .into_iter()
        .flatten()
        .map(|(k, v)| json!({"field":k,"sha256":wire_hash(v)}))
        .collect();
    let pinned = binding["backend_pin"] == backend_pin()
        && binding["input_digest"] == wire_hash(&payload)
        && binding["config_digest"].as_str().is_some_and(|s| {
            s.len() == 64
                && s.bytes()
                    .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
        })
        && binding["evidence_cutoff"]
            .as_str()
            .is_some_and(|s| !s.is_empty());
    let result = if pinned
        && id.as_u64().is_some()
        && snapshot.as_str().is_some_and(|s| !s.is_empty())
        && request.remove("protocol") == Some(json!(PROTOCOL))
    {
        match serde_json::from_value::<Operation>(Value::Object(request)) {
            Ok(operation) => session.dispatch(operation),
            Err(_) => Err(input_error("invalid operation payload")),
        }
    } else {
        Err(input_error("invalid request envelope"))
    };
    outcome(
        id,
        snapshot,
        op,
        Value::Object(binding),
        json!(reads),
        result,
    )
}

fn outcome(
    id: Value,
    snapshot: Value,
    op: Value,
    binding: Value,
    dependencies: Value,
    result: OperationResult,
) -> Value {
    let kind = match op.as_str().unwrap_or("") {
        "capabilities" => "Capabilities",
        "count_models" => "Integer",
        "contract_rational" => "Rational",
        "entails_bool" | "evaluate_bool" | "equal_bool" => "Boolean",
        "evaluate_bool_batch" | "count_literals" | "describe" | "common_experiment" => "Relation",
        "export_canonical" => "Artifact",
        "compile_bool" | "apply_bool" | "negate_bool" | "condition_bool" | "project_bool"
        | "rotate_bool" | "import_canonical" | "acquire" => "Handle",
        _ => "Acknowledgement",
    };
    let mut scope = json!({"protocol":PROTOCOL,"snapshot":snapshot,"request_id":id,"operation":op});
    if let Some(fields) = binding.as_object() {
        scope.as_object_mut().unwrap().extend(fields.clone());
    }
    let (execution, completeness, semantic, value, detail, covered, remaining, reads) = match result
    {
        Ok(value) => {
            let semantic = if kind == "Boolean" {
                match value
                    .as_bool()
                    .or_else(|| value.get("entailed").and_then(Value::as_bool))
                {
                    Some(true) => "true",
                    Some(false) => "false",
                    None => "unknown",
                }
            } else {
                "available"
            };
            (
                "completed",
                "complete",
                semantic,
                value,
                Value::Null,
                scope.clone(),
                json!([]),
                dependencies,
            )
        }
        Err((status, reason)) => (
            status,
            "unavailable",
            "unknown",
            Value::Null,
            json!(reason),
            Value::Null,
            json!([scope]),
            json!([]),
        ),
    };
    json!({
        "protocol":PROTOCOL,"request_id":id,"snapshot":snapshot,"requested_scope":scope,
        "execution_status":execution,"result_kind":kind,"semantic_status":semantic,
        "covered_scope":covered,"completeness":completeness,"read_dependencies":reads,
        "remaining_work":remaining,"value":value,"detail":detail
    })
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    if std::env::args().skip(1).eq(["--identity"]) {
        println!("{}", backend_pin());
        return Ok(());
    }
    let mut session = Session::new();
    let mut output = io::stdout().lock();
    for line in io::stdin().lock().lines() {
        let line = line?;
        let started = std::time::Instant::now();
        let mut result = request(&mut session, &line);
        // Transport metadata never enters the signed input or the returned value.
        result["service_ns"] = Value::from(started.elapsed().as_nanos() as u64);
        serde_json::to_writer(&mut output, &result)?;
        writeln!(output)?;
        output.flush()?;
    }
    Ok(())
}
