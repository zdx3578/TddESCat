"""Finite predictive-state identification on a declared history and action domain."""
module PredictiveStates

using LinearAlgebra
const Q = Rational{BigInt}

"""
    identify(histories, tests, outputs, response; source)

Each test is a tuple of (action, observation) pairs. The empty test has probability one.
`response(h, t)` returns a conditional probability for performing t's prescribed actions
after h. Supply `missing` for an unmeasured test. Exact qualifications apply only to the
declared finite domain and exact input model. Frequencies from public traces are empirical.
"""
function identify(histories, tests, outputs, response; source)
    source in (:exact_model,:empirical) || throw(ArgumentError("Unknown response source"))
    isempty(histories) && throw(ArgumentError("Expected history representatives"))
    allunique(histories) && allunique(tests) || throw(ArgumentError("Duplicate history or test"))
    empty_test = findfirst(isequal(()),tests)
    isnothing(empty_test) && throw(ArgumentError("The empty test is required"))
    isempty(outputs) && throw(ArgumentError("Expected actions with declared outcomes"))
    all(obs -> !isempty(obs) && allunique(obs),values(outputs)) || throw(ArgumentError("Invalid outcome alphabet"))
    alphabet = [(a,o) for (a,observations) in outputs for o in observations]
    all(test -> all(in(alphabet),test),tests) || throw(ArgumentError("Test outside the declared alphabet"))
    required = unique([collect(tests); [(symbol,test...) for symbol in alphabet for test in tests]])
    # A single cell can serve both as an ordinary test and a shifted test.
    cells = Dict((h,t) => response(h,t) for h in histories for t in required)
    for ((history,test),p) in cells
        ismissing(p) && continue
        if !(p isa Real && isfinite(p) && 0 <= p <= 1) || (isempty(test) && p != 1)
            return (;status=:invalid_probability,history,test,value=p)
        end
    end
    gaps = filter(key -> ismissing(cells[key]),collect(keys(cells)))
    isempty(gaps) || return (;status=:missing_tests,gaps)
    if source == :empirical
        observed = Float64[cells[(h,t)] for h in histories, t in tests]
        return (;status=:empirical_only,observed_cells=length(cells),
            singular_values=svdvals(observed),sample_rank=rank(observed))
    end
    all(p -> p isa Union{Integer,Rational},values(cells)) ||
        throw(ArgumentError("Exact qualification requires integer or rational input"))

    block(ts) = Q[cells[(h,t)] for h in histories, t in ts]
    H = block(tests)
    approximate = Float64.(H)
    # Numerical rank proposes a core. Every accepted identity below uses exact rationals.
    dimension = rank(approximate)
    core = qr(approximate,ColumnNorm()).p[1:dimension]
    rows = qr(transpose(approximate[:,core]),ColumnNorm()).p[1:dimension]
    states = H[:,core]
    pivot = states[rows,:]
    iszero(det(pivot)) && return (;status=:unresolved_rank,dimension)
    decode = pivot \ H[rows,:]
    states * decode == H || return (;status=:unresolved_rank,dimension)
    finish = decode[:,empty_test]
    operators = Dict()
    for symbol in alphabet
        shifted = block([(symbol,t...) for t in tests])
        op = pivot \ shifted[rows,core]
        states * op * decode == shifted || return (;status=:inconsistent_shift,symbol)
        operators[symbol] = op
    end

    for (i,history) in enumerate(histories), (action,observations) in outputs
        total = zero(Q)
        for outcome in observations
            after = transpose(states[i,:]) * operators[(action,outcome)]
            mass = only(after * finish)
            total += mass
            if iszero(mass)
                all(iszero,after) || return (;status=:invalid_zero_mass,history,action,outcome)
            elseif !any(j -> vec(after) == mass * states[j,:], axes(states,1))
                return (;status=:unknown_successor,history,action,outcome)
            end
        end
        total == 1 || return (;status=:invalid_normalization,history,action,total)
    end
    model = (;states,operators,finish)
    for (i,h) in enumerate(histories), (j,t) in enumerate(tests)
        probability(model,i,t) == H[i,j] || return (;status=:inconsistent_test,history=h,test=t)
    end
    return (;status=:verified_finite_model,dimension,core,model)
end

function probability(model,history_index,test)
    state = transpose(model.states[history_index,:])
    for symbol in test
        haskey(model.operators,symbol) || throw(ArgumentError("Symbol outside qualified domain"))
        state = state * model.operators[symbol]
    end
    return only(state * model.finish)
end

end
