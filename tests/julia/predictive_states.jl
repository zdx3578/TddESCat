using Test
include(joinpath(@__DIR__,"../../julia/research/PredictiveStates.jl"))
const PS = PredictiveStates

# The reference process is defined by indexed transitions, independent of Hankel coordinates.
function reference(history,test)
    state = history == :left_copy ? :left : history
    p = 1//1
    for (action,outcome) in test
        if action == :switch
            outcome == :ok || return 0//1
            state = state == :left ? :right : :left
        elseif action == :read
            positive = state == :left ? 1//4 : 3//4
            p *= outcome == :on ? positive : 1-positive
        else
            error("Unknown action")
        end
    end
    return p
end

@testset "Finite predictive state and independent controlled-word replay" begin
    histories = [:left,:right,:left_copy]
    outputs = Dict(:read=>[:on,:off],:switch=>[:ok])
    symbols = [(:read,:on),(:read,:off),(:switch,:ok)]
    tests = [(), ((:read,:on),), ((:switch,:ok),(:read,:on))]
    fit(response;source=:exact_model) = PS.identify(histories,tests,outputs,response;source)
    found = fit(reference)
    @test found.status == :verified_finite_model && found.dimension == 2
    for (i,h) in enumerate(histories)
        for length in 0:4, symbols_in_word in Iterators.product(ntuple(_ -> symbols,length)...)
            @test PS.probability(found.model,i,symbols_in_word) == reference(h,symbols_in_word)
        end
    end
    @test_throws ArgumentError PS.probability(found.model,1,((:read,:other),))
    gap = (:left,((:read,:off),))
    sparse = fit((h,t) -> (h,t) == gap ? missing : reference(h,t))
    @test sparse.status == :missing_tests && only(sparse.gaps) == gap
    noisy(h,t) = isempty(t) ? 1.0 : 0.98 * Float64(reference(h,t)) + 0.01
    exploratory = fit(noisy;source=:empirical)
    @test exploratory.status == :empirical_only && !hasproperty(exploratory,:model)
    @test exploratory.sample_rank == 2 && all(isfinite,exploratory.singular_values)
    @test fit((h,t) -> (h,t) == gap ? -1//8 : reference(h,t)).status == :invalid_probability
    @test fit((h,t) -> h == :left_copy && t == ((:read,:off),) ? 1//2 : reference(h,t)).status == :inconsistent_shift
    empty_domain = [()]
    excessive(h,t) = isempty(t) ? 1//1 : 3//4
    @test PS.identify([0],empty_domain,Dict(:a=>[0,1]),excessive;source=:exact_model).status == :invalid_normalization
    # A fair flip makes the two histories indistinguishable, but its reached belief
    # has no representative. The finite closure requirement must remain open.
    function unresolved_successor(h,t)
        isempty(t) && return 1//1
        if first(t) == (:switch,:ok) && length(t) > 1
            return (reference(:left,Base.tail(t)) + reference(:right,Base.tail(t))) / 2
        end
        return reference(h,t)
    end
    core_tests = [(), ((:read,:on),)]
    open_fit = PS.identify(histories,core_tests,outputs,unresolved_successor;source=:exact_model)
    @test open_fit.status == :unknown_successor && open_fit.action == :switch
    @test_throws ArgumentError fit((h,t) -> Float64(reference(h,t)))
end
