"""Hamiltonian sampling on the free logits of the actual normalized CirKit model."""

import hashlib
import itertools
import math

import numpy as np
import torch

from .circuit_adapter import (
    Mixture, checked_outcome_relation, checked_row, conditional, conditional_event, design_conditioning, encode_training,
    event_probability, stable_bytes, supported_assignment,
)


FORMAT = "conditional-pc-hmc/v2"
CONTRACT = "public-before-joint-receipt/v1"
MISSING = "marginalize-unobserved"


def checked_contract(contract, width):
    if not isinstance(contract, dict) or set(contract) != {"version", "missing", "before", "receipt"}:
        raise ValueError("Invalid posterior phase contract")
    if contract["version"] != CONTRACT or contract["missing"] != MISSING:
        raise ValueError("Unsupported posterior phase or missing-data semantics")
    before, receipt = contract["before"], contract["receipt"]
    if (not all(isinstance(cols, list) and all(type(i) is int for i in cols) and cols == sorted(cols)
                for cols in (before, receipt)) or not receipt or sorted(before + receipt) != list(range(width))):
        raise ValueError("Posterior phases must partition the circuit variables")
    return before, receipt


def checked_schema_digest(value):
    if not isinstance(value, str) or len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
        raise ValueError("Invalid posterior schema digest")
    return value


def digest(value):
    return hashlib.sha256(stable_bytes(value)).hexdigest()


def target_identity(payload):
    return digest({**{k: payload[k] for k in ("artifact", "samples", "contract", "schema_sha256")},
                   "prior": {k: payload["policy"][k] for k in ("prior", "prior_scale")}, "format": FORMAT})


def validate_policy(policy):
    positive = {"prior_scale", "mass", "step_size", "max_energy_error", "max_rhat", "min_ess", "max_probability_mcse",
                "readaptation_step_factor", "target_acceptance"}
    ints = {"chains", "warmup", "transitions_per_slice", "leapfrog_steps", "min_draws",
            "max_adaptation_generations", "max_transitions_per_generation"}
    if not isinstance(policy, dict) or set(policy) != positive | ints | {"seed", "prior"}:
        raise ValueError("Incomplete HMC policy")
    if policy["prior"] != "reference-logit-normal" or type(policy["seed"]) is not int or policy["seed"] < 0:
        raise ValueError("Invalid free-coordinate prior or seed")
    if any(type(policy[k]) is not int or policy[k] < 1 for k in ints):
        raise ValueError("Invalid HMC transition count")
    if any(type(policy[k]) not in (float, int) or not math.isfinite(policy[k]) or policy[k] <= 0 for k in positive):
        raise ValueError("Invalid HMC scale")
    if (policy["chains"] < 2 or policy["min_draws"] < 4 or not 0 < policy["target_acceptance"] < 1
            or not 0 < policy["readaptation_step_factor"] < 1
            or policy["max_transitions_per_generation"] < policy["warmup"] + policy["min_draws"]
            or policy["step_size"]*policy["readaptation_step_factor"]**(policy["max_adaptation_generations"]-1)<=0):
        raise ValueError("HMC requires independent chains and a diagnostic window")


class CircuitTarget:
    def __init__(self, artifact, samples, contract, prior_scale):
        self.model = Mixture.restore(artifact)
        self.before, self.receipt = checked_contract(contract, len(self.model.dimensions))
        if self.model.compiled is not None:
            self.model.compiled.double()
        self.params = [] if self.model.compiled is None else [
            (name, p) for name, p in self.model.compiled.named_parameters() if p.requires_grad
        ]
        self.layout = [{"parameter": n, "shape": list(p.shape), "reference": p.shape[-1]-1} for n,p in self.params]
        self.dimension = sum(p.numel() - p.numel()//p.shape[-1] for _,p in self.params)
        self.permutation = self.mass_plans = None
        self.sigma = prior_scale
        self.data = []
        self.designs = []
        encoded = encode_training(samples, self.model.dimensions)
        self.sample_events = list(encoded)
        self.observed_events = []
        for event, row in encoded.items():
            if all(row[i] is None for i in self.receipt):
                continue
            self.data.append(row)
            fixed = [None]*len(row)
            for i in self.before:
                fixed[i] = row[i]
            self.designs.append(fixed)
            self.observed_events.append(event)

    def prepare_coordinates(self):
        from .posterior_execution import folded_coordinates
        self.params, self.permutation = folded_coordinates(self.model, self.params, self.dimension)

    def prepare_sampling(self):
        from .posterior_execution import MassPlan
        self.prepare_coordinates()
        self.mass_plans = MassPlan(self.model, self.data), MassPlan(self.model, self.designs)

    def conditional_log_masses(self):
        if self.mass_plans is not None:
            data, designs = self.mass_plans
            return data() - designs()
        return self.model.log_mass(self.data) - self.model.log_mass(self.designs)

    def check_targets(self, targets):
        if (not isinstance(targets, list) or not targets or any(type(i) is not int or i not in self.receipt for i in targets)
                or len(targets) != len(set(targets))):
            raise ValueError("Posterior queries must target distinct receipt variables")

    def check_query(self, row, random_columns):
        checked_row(row, self.model.dimensions)
        if any(row[i] is not None for i in self.receipt):
            raise ValueError("Receipt variables cannot condition a prospective posterior query")
        if (not isinstance(random_columns, list) or any(type(i) is not int or i not in self.before or row[i] is None
                                                        for i in random_columns)
                or len(random_columns) != len(set(random_columns))):
            raise ValueError("Additional evidence must name distinct observed before variables")

    def set_position(self, position):
        if self.permutation is not None:
            if position.numel() != self.dimension:
                raise ValueError("Posterior parameter layout changed")
            position = position.index_select(0, self.permutation[0])
        at = 0
        with torch.no_grad():
            for _, parameter in self.params:
                view = parameter[..., :-1]
                next_at = at + view.numel()
                view.copy_(position[at:next_at].reshape(view.shape))
                parameter[..., -1] = 0
                at = next_at
        if at != position.numel():
            raise ValueError("Posterior parameter layout changed")

    def potential(self, position):
        self.set_position(position)
        log_likelihood = self.conditional_log_masses().sum()
        log_prior = -0.5*position.square().sum()/self.sigma**2
        if not torch.isfinite(log_likelihood) or not torch.isfinite(log_prior):
            raise ArithmeticError("nonfinite_conditional_log_mass")
        gradients = torch.autograd.grad(log_likelihood, [p for _,p in self.params], allow_unused=True)
        grad = torch.cat([(torch.zeros_like(p) if g is None else g)[..., :-1].reshape(-1) for (_,p),g in zip(self.params,gradients,strict=True)])
        if self.permutation is not None:
            grad = grad.index_select(0, self.permutation[1])
        grad = grad.detach()-position/self.sigma**2
        if not torch.isfinite(grad).all():
            raise ArithmeticError("nonfinite_conditional_gradient")
        return float((log_likelihood.detach()+log_prior).item()), grad

    def diagnostic_prediction(self):
        # This function is evaluated on the identifiable frozen observations.
        # Query-specific effective sample sizes are checked again at use.
        with torch.no_grad():
            values = self.conditional_log_masses().exp()
            if not torch.isfinite(values).all():
                raise ArithmeticError("nonfinite_diagnostic_prediction")
            return values.tolist()


def chain_diagnostics(chains):
    """Split-chain R-hat and autocorrelation-adjusted ESS on each coordinate."""
    a = np.asarray(chains, dtype=np.float64)
    n = a.shape[1]//2
    if n < 2:
        return None
    a = np.concatenate([a[:, :n], a[:, -n:]], axis=0)
    m = a.shape[0]
    within = np.mean(np.var(a, axis=1, ddof=1), axis=0)
    between = n*np.var(a.mean(axis=1), axis=0, ddof=1)
    var_plus = (n-1)/n*within + between/n
    # Constant probability functions are identified exactly conditional on draws.
    # A coordinate that differs between otherwise constant chains is unqualified.
    if np.any((within==0) & (between>0)):
        return None
    rhat = np.sqrt(np.divide(var_plus,within,out=np.ones_like(within),where=within>0))
    residual = a-a.mean(axis=1,keepdims=True)
    # Once all coordinates have left the initial positive sequence, later
    # autocovariances have exactly zero influence on every diagnostic.
    def rho(lag):
        if lag == 0:
            return np.ones_like(within)
        cov = (residual[:, :n-lag]*residual[:,lag:]).sum(axis=1).mean(axis=0)/n
        return np.where(var_plus>0,1-np.divide(within-cov,var_plus,out=np.zeros_like(within),where=var_plus>0),0)
    tau = np.zeros_like(within)
    alive = np.ones_like(within,dtype=bool)
    previous = np.full_like(within,np.inf)
    for lag in range(0,n-1,2):
        pair = np.minimum(previous,rho(lag)+rho(lag+1))
        alive &= pair > 0
        tau += np.where(alive,pair,0)
        if not alive.any():
            break
        previous = pair
    ess = m*n / np.maximum(1,2*tau-1)
    mcse = np.sqrt(var_plus/ess)
    if not np.isfinite(rhat).all() or not np.isfinite(mcse).all():
        return None
    return {"max_rhat":float(rhat.max(initial=1)), "min_ess":float(ess.min(initial=m*n)),
            "max_mcse":float(mcse.max(initial=0))}


def qualified(d, policy, *, probabilities):
    return d is not None and d["max_rhat"]<=policy["max_rhat"] and d["min_ess"]>=policy["min_ess"] and (
        not probabilities or d["max_mcse"]<=policy["max_probability_mcse"])


def adaptation_strategy(policy, generation):
    return {"initial_step_size": policy["step_size"] * policy["readaptation_step_factor"]**generation,
            "seed": policy["seed"] + generation*policy["chains"]}


def fresh_chain(target, strategy, index):
    rng = torch.Generator().manual_seed((strategy["seed"]+index) % 2**64)
    position = torch.randn(target.dimension, generator=rng, dtype=torch.float64)*target.sigma
    if not torch.isfinite(position).all():
        raise ValueError("HMC prior cannot initialize finite coordinates")
    return {"position":position.tolist(),"completed":0,"rng":rng.get_state().tolist(),
            "step_size":strategy["initial_step_size"],"draws":[],"predictive":[],"divergences":0,"warmup_divergences":0}


def checkpoint_rng(values):
    if not isinstance(values, list) or any(type(v) is not int or not 0 <= v <= 255 for v in values):
        raise ValueError("Invalid HMC generator checkpoint")
    rng = torch.Generator()
    try:
        rng.set_state(torch.tensor(values,dtype=torch.uint8))
    except RuntimeError as error:
        raise ValueError("Invalid HMC generator checkpoint") from error
    return rng


def checked_chains(chains, policy, dimension, observed):
    if not isinstance(chains,list) or len(chains)!=(policy["chains"] if dimension else 0):
        raise ValueError("HMC checkpoint has a different chain count")

    def vector(values, width):
        return isinstance(values,list) and len(values)==width and all(
            type(v) in (int,float) and math.isfinite(v) for v in values)

    for chain in chains:
        n, warm = chain["completed"], policy["warmup"]
        failed, warm_failed = chain["divergences"], chain["warmup_divergences"]
        draws, predictions = chain["draws"], chain["predictive"]
        size = chain["step_size"]
        if (type(n) is not int or not 0 <= n <= policy["max_transitions_per_generation"]
                or type(failed) is not int or not 0 <= failed <= min(1,max(0,n-warm))
                or type(warm_failed) is not int or not 0 <= warm_failed <= min(n,warm)
                or type(size) not in (int,float) or not math.isfinite(size) or size <= 0
                or not vector(chain["position"],dimension)
                or len(draws)!=max(0,n-warm)-failed or len(predictions)!=len(draws)
                or not all(vector(row,dimension) for row in draws)
                or not all(vector(row,observed) for row in predictions)):
            raise ValueError("Invalid HMC chain checkpoint")
        checkpoint_rng(chain["rng"])


def check_progress(state, base, dimension):
    if not isinstance(state, dict) or any(state.get(k)!=v for k,v in base.items()):
        raise ValueError("Posterior target, phase, parameter map or sampling policy changed")
    generation, history, status = state["generation"], state["history"], state["status"]
    policy = base["policy"]
    if (type(generation) is not int or not 0 <= generation < policy["max_adaptation_generations"]
            or not isinstance(history,list) or len(history)!=generation
            or status not in ("qualified","continuation_required","readaptation_required","diagnostic_unresolved","unknown","conflict")
            or state["strategy"]!=adaptation_strategy(policy,generation)):
        raise ValueError("Invalid HMC adaptation generation")
    for i, old in enumerate(history):
        if old["generation"]!=i or old["strategy"]!=adaptation_strategy(policy,i) or not old["failure"]:
            raise ValueError("Invalid archived HMC generation")
        checked_chains(old["chains"],policy,dimension,len(base["observed_events"]))
    if status not in ("unknown","conflict"):
        checked_chains(state["chains"],policy,dimension,len(base["observed_events"]))
    if status in ("qualified","continuation_required") and (state["failure"] is not None
                or any(c["divergences"] for c in state["chains"])
                or len({c["completed"] for c in state["chains"]})>1):
        raise ValueError("A failed HMC generation cannot qualify or continue")
    if status=="readaptation_required" and (not state["failure"] or generation+1>=policy["max_adaptation_generations"]):
        raise ValueError("No valid HMC readaptation remains")
    if status=="qualified" and dimension and not (
            all(len(c["draws"])>=policy["min_draws"] for c in state["chains"])
            and qualified(state["parameter_diagnostics"],policy,probabilities=False)
            and qualified(state["predictive_diagnostics"],policy,probabilities=True)):
        raise ValueError("Posterior lacks its qualified diagnostic window")


def hmc_move(target, position, epsilon, policy, rng, current=None):
    # The endpoint of one transition is exactly the start of the next,
    # including rejections. Carry only its detached value and gradient within
    # this chain. The momentum, proposed trajectory and diagnostics stay fresh.
    if current is None:
        try:
            current = target.potential(position)
        except ArithmeticError as error:
            return position,0.0,str(error),True,None
    logp, grad = current
    mom = torch.randn(position.shape,dtype=torch.float64,generator=rng)*math.sqrt(policy["mass"])
    q,p = position.clone(),mom.clone()
    accept,reason = 0.0,None
    try:
        p += 0.5*epsilon*grad
        for j in range(policy["leapfrog_steps"]):
            q += epsilon*p/policy["mass"]
            proposed,grad = target.potential(q)
            p += (0.5 if j==policy["leapfrog_steps"]-1 else 1)*epsilon*grad
        delta = proposed-logp+float((mom.square()-p.square()).sum())/(2*policy["mass"])
        if not math.isfinite(delta):
            reason = "nonfinite_energy_error"
        elif abs(delta)>policy["max_energy_error"]:
            reason = "excessive_energy_error"
        else:
            accept = math.exp(min(0.0,delta))
    except ArithmeticError as error:
        reason = str(error)
    if float(torch.rand((),generator=rng)) < accept:
        position, current = q, (proposed, grad)
    return position,accept,reason,False,current


def continue_chain(target, saved, index, policy):
    rng = checkpoint_rng(saved["rng"])
    pos = torch.tensor(saved["position"],dtype=torch.float64)
    count,epsilon = saved["completed"],saved["step_size"]
    rows,pred = list(saved["draws"]),list(saved["predictive"])
    divergent,warmup_divergent = saved["divergences"],saved["warmup_divergences"]
    limit = min(count+policy["transitions_per_slice"],policy["max_transitions_per_generation"])
    failure = current = None
    while count<limit:
        pos,accept,reason,invalid_position,current = hmc_move(target,pos,epsilon,policy,rng,current)
        count += 1
        warmup = count<=policy["warmup"]
        if warmup:
            warmup_divergent += reason is not None
            step = epsilon * math.exp((accept-policy["target_acceptance"])/math.sqrt(count))
            if not math.isfinite(step) or step<=0:
                reason,invalid_position = "invalid_adapted_step_size",True
            else:
                epsilon = step
        elif reason is None:
            try:
                target.set_position(pos)
                prediction = target.diagnostic_prediction()
            except ArithmeticError as error:
                reason = str(error)
            else:
                rows.append(pos.tolist())
                pred.append(prediction)
        if invalid_position or not warmup and reason is not None:
            divergent += not warmup
            failure = {"chain":index,"transition":count,"phase":"warmup" if warmup else "retained","reason":reason}
            break
    return ({"position":pos.tolist(),"completed":count,"rng":rng.get_state().tolist(),"step_size":epsilon,
             "draws":rows,"predictive":pred,"divergences":divergent,"warmup_divergences":warmup_divergent}, failure)


def configure_threads(threads):
    # Foreground queries and background sampling have separate native workers.
    # Bind the sealed policy before either worker constructs a tensor graph.
    if type(threads) is not int or threads < 1:
        raise ValueError("Invalid posterior thread count")
    if torch.get_num_threads() != threads:
        torch.set_num_threads(threads)


def sample(payload):
    policy = payload["policy"]
    validate_policy(policy)
    threads = payload["threads"]
    configure_threads(threads)
    contract = payload["contract"]
    schema = checked_schema_digest(payload["schema_sha256"])
    target = CircuitTarget(payload["artifact"],payload["samples"],contract,policy["prior_scale"])
    base = {"format":FORMAT,"target":target_identity(payload),"layout":target.layout,"policy":policy,"threads":threads,
            "artifact_sha256":digest(payload["artifact"]),"schema_sha256":schema,"contract":contract,
            "sample_events":target.sample_events,"observed_events":target.observed_events}
    state = payload.get("resume")
    if state is not None:
        check_progress(state,base,target.dimension)
        if state["status"] not in ("continuation_required","readaptation_required"):
            return state
    generation = 0 if state is None else state["generation"]
    history = [] if state is None else list(state["history"])
    if state is not None and state["status"]=="readaptation_required":
        history.append({k:state[k] for k in ("generation","strategy","failure","chains")})
        generation += 1
        state = None
    strategy = adaptation_strategy(policy,generation)
    record = {**base,"generation":generation,"strategy":strategy,"history":history,"failure":None,
              "chains":[],"parameter_diagnostics":None,"predictive_diagnostics":None}
    if not target.data:
        return {**record,"status":"unknown","reason":"no_observed_joint_outputs"}
    if any(not supported_assignment(target.model.structure,row) for row in target.data):
        return {**record,"status":"conflict","reason":"outside_structural_support"}
    if not target.dimension:
        return {**record,"status":"qualified","reason":"no_free_coordinates"}
    target.prepare_sampling()
    chains = [fresh_chain(target,strategy,i) for i in range(policy["chains"])] if state is None else list(state["chains"])
    for index, chain in enumerate(chains):
        chains[index],failure = continue_chain(target,chain,index,policy)
        if failure is not None:
            again = generation+1 < policy["max_adaptation_generations"]
            return {**record,"status":"readaptation_required" if again else "diagnostic_unresolved",
                    "reason":"failed_adaptation_generation" if again else "adaptation_generations_exhausted",
                    "failure":failure,"chains":chains}
    enough = all(len(c["draws"])>=policy["min_draws"] for c in chains)
    pdiag = chain_diagnostics([c["draws"] for c in chains]) if enough else None
    fdiag = chain_diagnostics([c["predictive"] for c in chains]) if enough else None
    good = enough and qualified(pdiag,policy,probabilities=False) and qualified(fdiag,policy,probabilities=True)
    exhausted = all(c["completed"]>=policy["max_transitions_per_generation"] for c in chains)
    status = "qualified" if good else "diagnostic_unresolved" if exhausted else "continuation_required"
    reason = None if good else "diagnostic_budget_exhausted" if exhausted else "diagnostics_imprecise" if enough else "insufficient_retained_draws"
    return {**record,"status":status,"reason":reason,"chains":chains,
            "parameter_diagnostics":pdiag,"predictive_diagnostics":fdiag}


def projection_axes(projections, width, dimensions=None):
    if not isinstance(projections,list):
        raise ValueError("Output projections must be an ordered list")
    seen=set()
    axes=[]
    for columns in projections:
        if isinstance(columns,dict):
            column=columns.get("position")
            classes=columns.get("classes")
            if set(columns)=={"classes"}:
                if (dimensions is None or not isinstance(classes,list) or not classes or len(classes)!=math.prod(dimensions)
                        or any(type(c) is not int or not 0<=c<len(classes) for c in classes)
                        or set(classes)!=set(range(max(classes)+1))):
                    raise ValueError("Output partition needs one class per assignment in the frozen carrier")
                key=("partition",tuple(classes))
                if key in seen:
                    raise ValueError("Repeated output partition")
                seen.add(key)
                axes.append(None)
                continue
            if (set(columns)!={"position","classes"} or dimensions is None
                    or type(column) is not int or not 0<=column<width or not isinstance(classes,list)
                    or len(classes)!=dimensions[column]
                    or any(type(c) is not int or not 0<=c<len(classes) for c in classes)
                    or set(classes)!=set(range(max(classes)+1))):
                raise ValueError("Output quotient needs one class per value in a frozen coordinate")
            key=(column,tuple(classes))
            if key in seen:
                raise ValueError("Repeated output quotient")
            seen.add(key)
            axes.append(tuple(i for i in range(width) if i != column))
            continue
        if (not isinstance(columns,list) or any(type(i) is not int or not 0<=i<width for i in columns)
                or columns!=sorted(set(columns)) or tuple(columns) in seen):
            raise ValueError("Projection must identify distinct positions in the frozen output")
        seen.add(tuple(columns))
        axes.append(tuple(i for i in range(width) if i not in columns))
    return axes


def projected_parameter_information(array, dimensions, projections, axes, weights, policy):
    records=[]
    shaped=array.reshape(*array.shape[:2],*dimensions)
    for projection, dropped in zip(projections,axes,strict=True):
        if dropped is None:
            classes=np.asarray(projection["classes"])
            marginal=np.stack([array[:,:,classes==c].sum(axis=-1) for c in range(int(classes.max())+1)],axis=-1)
            row={"partition":projection}
        else:
            marginal=shaped.sum(axis=tuple(i+2 for i in dropped)).reshape(*array.shape[:2],-1)
            row={"positions":projection}
        if isinstance(projection,dict) and dropped is not None:
            classes=np.asarray(projection["classes"])
            marginal=np.stack([marginal[:,:,classes==c].sum(axis=-1) for c in range(int(classes.max())+1)],axis=-1)
            row={"quotient":projection}
        if weights is None:
            records.append({**row,"parameter_information":0.0,"status":"supported"})
            continue
        draws=marginal.reshape(len(weights),-1)
        mean=weights@draws
        centered=weights[:,None]*len(weights)*(draws-mean)
        diagnostics=chain_diagnostics(centered.reshape(marginal.shape))
        if not qualified(diagnostics,policy,probabilities=True):
            records.append({**row,"parameter_information":None,"status":"unknown",
                            "reason":"projected_parameter_integral_unqualified"})
            continue
        safe=np.where(draws>0,draws,1.0)
        log_mean=np.log(np.where(mean>0,mean,1.0))
        information=float(weights@np.sum(draws*(np.log(safe)-log_mean),axis=1))
        records.append({**row,"parameter_information":max(0.0,information),"status":"supported"})
    return records


def conditional_parameter_updates(logs, mass, log_weights, shape, policy):
    """Compute the one-receipt parameter KL on the same finite draw measure."""
    rows = np.asarray(logs)
    weights = np.exp(log_weights)
    estimates = [None] * rows.shape[1]
    for i in np.flatnonzero(np.isfinite(rows).all(axis=0)):
        likelihood = rows[:, i]
        expected = float(weights @ likelihood)
        change = float(mass[i] - expected)
        if not math.isfinite(change) or change < -1e-8:
            continue
        # Both expectations use the same draw and covariate weight.
        updated = np.exp(log_weights + likelihood - mass[i])
        influence = len(weights)*(updated-weights-weights*(likelihood-expected))
        diagnostic = chain_diagnostics(influence.reshape((*shape[:2],1)))
        estimates[i] = {"expected_log_probability":expected, "kl":max(0.0,change), "draws":len(weights),
                        "mcse_nats":None if diagnostic is None else diagnostic["max_mcse"],
                        "diagnostic_status":"qualified" if qualified(diagnostic, policy, probabilities=False) else "unqualified"}
    return estimates


def receipt_conditioned_prediction(forecast, log_rows, log_weights, cells, shape, policy):
    """Read the next prediction at the original design after updating each draw by one receipt."""
    rows = np.asarray(log_rows)
    event = np.logaddexp.reduce(rows[:, cells], axis=1)
    log_event = float(np.logaddexp.reduce(event + log_weights))
    result = {k:forecast[k] for k in ("status", "posterior", "log_evidence")}
    result["event_supported"] = math.isfinite(log_event)
    result["event_log_probability"] = log_event if result["event_supported"] else None
    result["event_probability"] = math.exp(log_event) if result["event_supported"] else 0.0
    if not result["event_supported"]:
        result["receipt_prediction"] = {"status":"structural_zero"}
        result["conditional_parameter_updates"] = [None]
        return result

    weights = event + log_weights - log_event
    predictive = np.logaddexp.reduce(rows + weights[:,None], axis=0)
    predictive_logs = [float(v) if math.isfinite(v) else None for v in predictive]
    if shape is None:
        result["conditional_parameter_updates"] = [
            {"expected_log_probability":log_event, "kl":0.0, "draws":0, "mcse_nats":0.0, "diagnostic_status":"exact"}]
        result["receipt_prediction"] = {"status":"supported", "draws":0, "log_probabilities":predictive_logs}
        return result

    result["conditional_parameter_updates"] = conditional_parameter_updates(
        event[:, None], [log_event], log_weights, shape, policy)
    ess = math.exp(-float(np.logaddexp.reduce(2*weights)))
    influence = np.exp(weights)[:,None] * len(weights) * (np.exp(rows) - np.exp(predictive))
    diagnostics = chain_diagnostics(influence.reshape(shape))
    supported = ess >= policy["min_ess"] and qualified(diagnostics,policy,probabilities=True)
    result["receipt_prediction"] = {
        "status":"supported" if supported else "unknown",
        "draws":len(weights), "weight_ess":ess, "diagnostics":diagnostics,
        "log_probabilities":predictive_logs if supported else None,
        "reason":None if supported else "receipt_parameter_integral_unqualified",
    }
    return result


def query(payload):
    posterior = payload["posterior"]
    contract = payload["contract"]
    schema = checked_schema_digest(payload["schema_sha256"])
    if (posterior.get("format")!=FORMAT or posterior["artifact_sha256"]!=digest(payload["artifact"])
            or posterior["contract"]!=contract or posterior["schema_sha256"]!=schema):
        raise ValueError("Cannot use posterior draws with another circuit or phase contract")
    validate_policy(posterior["policy"])
    configure_threads(posterior.get("threads"))
    target = CircuitTarget(payload["artifact"],[],contract,posterior["policy"]["prior_scale"])
    if target.layout!=posterior["layout"]:
        raise ValueError("Posterior parameter map changed")
    targets = [payload["target"]] if type(payload["target"]) is int else payload["target"]
    target.check_targets(targets)
    projections=payload.get("projections",[])
    dimensions=[target.model.dimensions[i] for i in targets]
    axes=projection_axes(projections,len(targets),dimensions)
    rows = payload["evidence"]
    random = payload.get("random_evidence",[[] for _ in rows])
    events = payload.get("outcome_evidence",[None for _ in rows])
    update_prediction = payload.get("predict_after_outcome", False)
    if type(update_prediction) is not bool or update_prediction and any(e is None for e in events):
        raise ValueError("A parameter update needs an explicitly observed receipt")
    if projections and any(e is not None for e in events):
        raise ValueError("Projection information needs a complete output distribution")
    for row, columns in zip(rows,random,strict=True):
        target.check_query(row,columns)
    if posterior["status"] != "qualified":
        return {"status":"unknown","reason":"parameter_chains_unqualified","parameter_status":posterior["status"]}
    base = {k:posterior[k] for k in ("format","target","layout","policy","threads","artifact_sha256","schema_sha256",
                                     "contract","sample_events","observed_events")}
    check_progress(posterior,base,target.dimension)
    # Validate the public layout and every continuation before selecting
    # the execution graph. Queries bind their own evidence and never need
    # the training mass plans.
    if target.dimension and rows:
        target.prepare_coordinates()
        target.model.frozen_query = True
    if (target.dimension and len(rows)>1 and len(events)==len(rows)
            and not update_prediction and all(e is None for e in events)):
        from .design_batch import design_batch
        return {"status":"supported","rows":design_batch(
            target, posterior, targets, rows, random, dimensions, projections, axes, integral)}
    output=[]
    for row, columns, observed in zip(rows,random,events,strict=True):
        cells = None
        if update_prediction:
            alternatives = checked_outcome_relation(observed, dimensions)
            cells = [i for i, values in enumerate(itertools.product(*(range(n) for n in dimensions)))
                     if any(all(a is None or a == v for a,v in zip(alt,values,strict=True)) for alt in alternatives)]

        def prediction():
            if observed is None or update_prediction:
                return conditional(target.model,row,payload["target"])
            return conditional_event(target.model,row,payload["target"],observed)

        if columns and not supported_assignment(target.model.structure,row) and supported_assignment(target.model.structure,[None if i in columns else value for i,value in enumerate(row)]):
            output.append({"status":"excluded_by_evidence","reason":"structurally_impossible_random_evidence"})
            continue
        if not target.dimension:
            forecast=prediction()
            if forecast["status"]=="supported":
                log_evidence=design_conditioning(target.model,row,columns)
                if log_evidence is None:
                    forecast={"status":"unknown","reason":"random_evidence_mass_unavailable"}
                else:
                    forecast.update(parameter_information=0.0,posterior=posterior["target"],log_evidence=log_evidence)
                    if update_prediction:
                        log_rows = [[v if v is not None else -math.inf for v in forecast["log_probabilities"]]]
                        output.append(receipt_conditioned_prediction(
                            forecast, log_rows, np.array([0.0]), cells, None, posterior["policy"]))
                        continue
                    forecast["conditional_parameter_updates"] = [
                        {"expected_log_probability":value,"kl":0.0,"draws":0,"mcse_nats":0.0,"diagnostic_status":"exact"}
                        if value is not None else None for value in forecast["log_probabilities"]]
                    if projections:
                        array=np.asarray(forecast["probabilities"]).reshape(1,1,-1)
                        forecast["projections"]=projected_parameter_information(
                            array,dimensions,projections,axes,None,posterior["policy"])
            output.append(forecast if observed is None else event_probability(forecast))
            continue
        chains=[]
        logrows=[]
        evidence_mass=[]
        unknown=None
        for chain in posterior["chains"]:
            draws=[]
            for draw in chain["draws"]:
                target.set_position(torch.tensor(draw,dtype=torch.float64))
                forecast=prediction()
                if forecast["status"]!="supported":
                    unknown=forecast
                    break
                fixed_mass=design_conditioning(target.model,row,columns)
                if fixed_mass is None:
                    unknown={"status":"unknown","reason":"random_evidence_mass_unavailable"}
                    break
                evidence_mass.append(fixed_mass)
                draws.append(forecast["probabilities"])
                logrows.append([v if v is not None else -math.inf for v in forecast["log_probabilities"]])
            if unknown is not None:
                break
            chains.append(draws)
        if unknown is not None:
            output.append(unknown)
            continue
        output.append(integral(posterior, dimensions, projections, axes, chains, logrows, evidence_mass,
                               forecast["structural_support"], observed, update_prediction, cells))
    return {"status":"supported","rows":output}


def integral(posterior, dimensions, projections, axes, chains, logrows, evidence_mass, support,
             observed=None, update_prediction=False, cells=None):
    # Conditioning a mixture on additional random evidence changes the
    # parameter weights. Fixed design inputs already present in the
    # conditional training likelihood are not counted a second time.
    lognormal=float(np.logaddexp.reduce(evidence_mass))
    log_weights=np.asarray(evidence_mass)-lognormal
    weights=np.exp(log_weights)
    a=np.asarray(chains)
    array=a.reshape(-1,len(logrows[0]))
    logs=np.logaddexp.reduce(np.asarray(logrows)+np.asarray(evidence_mass)[:,None],axis=0)-lognormal
    mean=np.exp(logs)
    # Evaluate MC error of the self-normalized estimate via its influence
    # function on the original autocorrelated chains.
    centered=weights[:,None]*len(weights)*(array-mean)
    diagnostics=chain_diagnostics(centered.reshape(a.shape))
    if not qualified(diagnostics,posterior["policy"],probabilities=True):
        return {"status":"unknown","reason":"design_parameter_integral_unqualified","diagnostics":diagnostics}
    result = {"status":"supported","probabilities":mean.tolist(),
              "log_probabilities":[v if math.isfinite(v) else None for v in logs],
              "structural_support":support,"log_evidence":lognormal-math.log(len(weights)),
              "posterior":posterior["target"],"diagnostics":diagnostics}
    if update_prediction:
        return receipt_conditioned_prediction(result, logrows, log_weights, cells, a.shape, posterior["policy"])
    result["conditional_parameter_updates"] = conditional_parameter_updates(
        logrows, logs, log_weights, a.shape, posterior["policy"])
    if observed is None:
        safe=np.where(array>0,array,1)
        information=float(np.sum(weights*np.sum(np.where(array>0,array*(np.log(safe)-np.where(np.isfinite(logs),logs,0)),0),axis=1)))
        result["parameter_information"] = max(0.0,information)
        if projections:
            result["projections"]=projected_parameter_information(
                a,dimensions,projections,axes,weights,posterior["policy"])
    return result if observed is None else event_probability(result)
