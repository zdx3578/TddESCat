"""Hamiltonian sampling on the free logits of the actual normalized CirKit model."""

import hashlib
import math

import numpy as np
import torch

from .circuit_adapter import Mixture, checked_row, conditional, design_conditioning, encode_training, stable_bytes, supported_assignment


def validate_policy(policy):
    positive = {"prior_scale", "mass", "step_size", "max_energy_error", "max_rhat", "min_ess", "max_probability_mcse"}
    ints = {"chains", "warmup", "transitions_per_slice", "leapfrog_steps", "min_draws"}
    if set(policy) != positive | ints | {"seed", "prior", "target_acceptance"}:
        raise ValueError("Incomplete HMC policy")
    if policy["prior"] != "reference-logit-normal" or type(policy["seed"]) is not int or policy["seed"] < 0:
        raise ValueError("Invalid free-coordinate prior or seed")
    if any(type(policy[k]) is not int or policy[k] < 1 for k in ints):
        raise ValueError("Invalid HMC transition count")
    if any(type(policy[k]) not in (float, int) or not math.isfinite(policy[k]) or policy[k] <= 0 for k in positive):
        raise ValueError("Invalid HMC scale")
    if policy["chains"] < 2 or policy["min_draws"] < 4 or not 0 < policy["target_acceptance"] < 1:
        raise ValueError("HMC requires independent chains and a diagnostic window")


class CircuitTarget:
    def __init__(self, artifact, samples, targets, prior_scale):
        self.model = Mixture.restore(artifact)
        self.targets = list(targets)
        if not self.targets or len(set(targets)) != len(targets) or any(type(i) is not int or not 0 <= i < len(self.model.dimensions) for i in targets):
            raise ValueError("Invalid joint posterior target")
        if self.model.compiled is not None:
            self.model.compiled.double()
        self.params = [] if self.model.compiled is None else [
            (name, p) for name, p in self.model.compiled.named_parameters() if p.requires_grad
        ]
        self.layout = [{"parameter": n, "shape": list(p.shape), "reference": p.shape[-1]-1} for n,p in self.params]
        self.dimension = sum(p.numel() - p.numel()//p.shape[-1] for _,p in self.params)
        self.sigma = prior_scale
        self.data = []
        self.designs = []
        for row in encode_training(samples, self.model.dimensions).values():
            if all(row[i] is None for i in targets):
                continue
            self.data.append(row)
            self.designs.append([None if i in targets else value for i,value in enumerate(row)])

    def set_position(self, position):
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
        log_likelihood = (self.model.log_mass(self.data)-self.model.log_mass(self.designs)).sum()
        log_prior = -0.5*position.square().sum()/self.sigma**2
        if not torch.isfinite(log_likelihood):
            raise ArithmeticError("nonfinite_conditional_log_mass")
        gradients = torch.autograd.grad(log_likelihood, [p for _,p in self.params], allow_unused=True)
        grad = torch.cat([(torch.zeros_like(p) if g is None else g)[..., :-1].reshape(-1) for (_,p),g in zip(self.params,gradients,strict=True)])
        grad = grad.detach()-position/self.sigma**2
        if not torch.isfinite(grad).all():
            raise ArithmeticError("nonfinite_conditional_gradient")
        return float((log_likelihood.detach()+log_prior).item()), grad

    def diagnostic_prediction(self):
        # This function is evaluated on the identifiable frozen observations.
        # Query-specific effective sample sizes are checked again at use.
        with torch.no_grad():
            return (self.model.log_mass(self.data)-self.model.log_mass(self.designs)).exp().tolist()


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
    rho = []
    for lag in range(n):
        cov = (residual[:, :n-lag]*residual[:,lag:]).sum(axis=1).mean(axis=0)/n
        rho.append(np.where(var_plus>0,1-np.divide(within-cov,var_plus,out=np.zeros_like(within),where=var_plus>0),0))
    rho[0] = np.ones_like(within)
    tau = np.zeros_like(within)
    alive = np.ones_like(within,dtype=bool)
    previous = np.full_like(within,np.inf)
    for lag in range(0,n-1,2):
        pair = np.minimum(previous,rho[lag]+rho[lag+1])
        alive &= pair > 0
        tau += np.where(alive,pair,0)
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


def sample(payload):
    policy = payload["policy"]
    validate_policy(policy)
    torch.set_num_threads(payload["threads"])
    target = CircuitTarget(payload["artifact"],payload["samples"],payload["targets"],policy["prior_scale"])
    identity = hashlib.sha256(stable_bytes({k:payload[k] for k in ("artifact","samples","targets","schema_sha256","policy","threads")})).hexdigest()
    base = {"format":"conditional-pc-hmc/v1","target":identity,"layout":target.layout,"policy":policy,
            "artifact_sha256":hashlib.sha256(stable_bytes(payload["artifact"])).hexdigest(),
            "conditioning":"fixed_design_conditional_likelihood","targets":target.targets,"sample_events":list(encode_training(payload["samples"],target.model.dimensions))}
    if not target.data:
        return {**base,"status":"unknown","reason":"no_observed_joint_outputs"}
    if any(not supported_assignment(target.model.structure,row) for row in target.data):
        return {**base,"status":"conflict","reason":"outside_structural_support"}
    if not target.dimension:
        return {**base,"status":"qualified","reason":"no_free_coordinates","chains":[]}
    state = payload.get("resume")
    if state is not None and (state["target"] != identity or state["layout"] != target.layout):
        raise ValueError("Posterior target or parameter map changed")
    chains = []
    for chain in range(policy["chains"]):
        rng = torch.Generator().manual_seed(policy["seed"]+chain)
        if state is None:
            pos = torch.randn(target.dimension,generator=rng,dtype=torch.float64)*policy["prior_scale"]
            rows, pred, count, divergent = [], [], 0, 0
            epsilon = policy["step_size"]
        else:
            saved = state["chains"][chain]
            rng.set_state(torch.tensor(saved["rng"],dtype=torch.uint8))
            pos = torch.tensor(saved["position"],dtype=torch.float64)
            rows,pred,count,divergent,epsilon = list(saved["draws"]),list(saved["predictive"]),saved["completed"],saved["divergences"],saved["step_size"]
        for _ in range(policy["transitions_per_slice"]):
            mom = torch.randn(pos.shape,dtype=torch.float64,generator=rng)*math.sqrt(policy["mass"])
            q,p = pos.clone(),mom.clone()
            logp,grad = target.potential(pos)
            accept = 0.0
            try:
                p += 0.5*epsilon*grad
                for j in range(policy["leapfrog_steps"]):
                    q += epsilon*p/policy["mass"]
                    proposed,grad = target.potential(q)
                    p += (0.5 if j==policy["leapfrog_steps"]-1 else 1)*epsilon*grad
                delta = proposed-logp+float((mom.square()-p.square()).sum())/(2*policy["mass"])
                if not math.isfinite(delta) or abs(delta)>policy["max_energy_error"]:
                    divergent += count>=policy["warmup"]
                else:
                    accept = math.exp(min(0.0,delta))
            except ArithmeticError:
                divergent += count>=policy["warmup"]
            if float(torch.rand((),generator=rng)) < accept:
                pos=q
            count += 1
            if count<=policy["warmup"]:
                epsilon *= math.exp((accept-policy["target_acceptance"])/math.sqrt(count))
            else:
                target.set_position(pos)
                rows.append(pos.tolist())
                pred.append(target.diagnostic_prediction())
        chains.append({"position":pos.tolist(),"completed":count,"rng":rng.get_state().tolist(),"step_size":epsilon,
                       "draws":rows,"predictive":pred,"divergences":divergent})
    enough = all(len(c["draws"])>=policy["min_draws"] for c in chains)
    pdiag = chain_diagnostics([c["draws"] for c in chains]) if enough else None
    fdiag = chain_diagnostics([c["predictive"] for c in chains]) if enough else None
    good = enough and not any(c["divergences"] for c in chains) and qualified(pdiag,policy,probabilities=False) and qualified(fdiag,policy,probabilities=True)
    return {**base,"status":"qualified" if good else "continuation_required","chains":chains,
            "parameter_diagnostics":pdiag,"predictive_diagnostics":fdiag}


def query(payload):
    posterior = payload["posterior"]
    if posterior["status"] != "qualified":
        return {"status":"unknown","reason":"parameter_chains_unqualified"}
    target = CircuitTarget(payload["artifact"],[],payload["target"],posterior["policy"]["prior_scale"])
    if target.targets!=posterior["targets"] or target.layout!=posterior["layout"] or posterior["artifact_sha256"]!=hashlib.sha256(stable_bytes(payload["artifact"])).hexdigest():
        raise ValueError("Cannot use posterior draws with another circuit")
    output=[]
    evidence=payload["evidence"]
    random=payload.get("random_evidence",[[] for _ in evidence])
    for row, columns in zip(evidence,random,strict=True):
        checked_row(row,target.model.dimensions)
        if columns and not supported_assignment(target.model.structure,row) and supported_assignment(target.model.structure,[None if i in columns else value for i,value in enumerate(row)]):
            output.append({"status":"excluded_by_evidence","reason":"structurally_impossible_random_evidence"})
            continue
        if not target.dimension:
            forecast=conditional(target.model,row,payload["target"])
            if forecast["status"]=="supported":
                log_evidence=design_conditioning(target.model,row,columns)
                if log_evidence is None:
                    forecast={"status":"unknown","reason":"random_evidence_mass_unavailable"}
                else:
                    forecast.update(parameter_information=0.0,posterior=posterior["target"],log_evidence=log_evidence)
            output.append(forecast)
            continue
        chains=[]
        logrows=[]
        evidence_mass=[]
        unknown=None
        for chain in posterior["chains"]:
            draws=[]
            for draw in chain["draws"]:
                target.set_position(torch.tensor(draw,dtype=torch.float64))
                forecast=conditional(target.model,row,payload["target"])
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
        # Conditioning a mixture on additional random evidence changes the
        # parameter weights. Fixed design inputs already present in the
        # conditional training likelihood are not counted a second time.
        lognormal=float(np.logaddexp.reduce(evidence_mass))
        weights=np.exp(np.asarray(evidence_mass)-lognormal)
        a=np.asarray(chains)
        array=a.reshape(-1,len(logrows[0]))
        logs=np.logaddexp.reduce(np.asarray(logrows)+np.asarray(evidence_mass)[:,None],axis=0)-lognormal
        mean=np.exp(logs)
        # Evaluate MC error of the self-normalized estimate via its influence
        # function on the original autocorrelated chains.
        centered=weights[:,None]*len(weights)*(array-mean)
        diagnostics=chain_diagnostics(centered.reshape(a.shape))
        if not qualified(diagnostics,posterior["policy"],probabilities=True):
            output.append({"status":"unknown","reason":"design_parameter_integral_unqualified","diagnostics":diagnostics})
            continue
        safe=np.where(array>0,array,1)
        information=float(np.sum(weights*np.sum(np.where(array>0,array*(np.log(safe)-np.where(np.isfinite(logs),logs,0)),0),axis=1)))
        output.append({"status":"supported","probabilities":mean.tolist(),"log_probabilities":[v if math.isfinite(v) else None for v in logs],
                       "structural_support":forecast["structural_support"],"parameter_information":max(0.0,information),
                       "log_evidence":lognormal-math.log(len(weights)),"posterior":posterior["target"],"diagnostics":diagnostics})
    return {"status":"supported","rows":output}
