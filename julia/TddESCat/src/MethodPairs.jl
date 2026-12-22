# The counter below belongs to incidence construction only. Port schema
# discovery, certificate checking, and comparison all have separate uses.
const METHOD_PAIR_VERSION=1

function observed_fold!(reads,op,quantifier,x,ys)
    stop=quantifier==:any
    count=0
    for y in ys
        count+=1
        if compare_ports(op,x,y)==stop
            push!(reads,count)
            return stop
        end
    end
    push!(reads,count)
    return !stop
end

function paired_cover_method(proof,program,field,needs,strategies)
    # There can be at most one legal neighbour per binary field. If the
    # primary really tried it, cite that path. A budget interruption is
    # not a rejection, and a disabled production is not a failed method.
    g=proof.execution.generator.body
    domain=field==:quantifier ? g.quantifiers : g.recoveries
    reads=Int[]
    if length(domain)<2
        return (;field,mode=:unavailable,alternative=nothing,attempt=nothing,
            accepted=nothing,reads,conflict=nothing)
    end
    alternative=only(op for op in domain if op!=getproperty(program,field))
    trial=merge(program,NamedTuple{(field,)}((alternative,)))
    attempt=findfirst(p->p.program==trial,proof.paths)
    if !isnothing(attempt)
        return (;field,mode=:primary,alternative,attempt,accepted=proof.paths[attempt].accepted,
            reads,conflict=nothing)
    end
    cover=proof.solution.cover
    if field==:quantifier
        # An accepted witness fixes the *raw* incidence of every original
        # row. One disagreement suffices to refute its single-field sibling.
        # If there is none, both arms can use exactly the same lower proof.
        for (row,s) in pairs(strategies)
            ys=submitted_port(s,trial.right)
            expected=cover.requirements[row].columns
            for (column,n) in pairs(needs)
                x=submitted_port(n,trial.left)
                actual=observed_fold!(reads,trial.op,trial.quantifier,x,ys)
                actual==(column in expected) && continue
                return (;field,mode=:after_freeze,alternative,attempt,accepted=false,reads,
                    conflict=(;row,column,actual))
            end
        end
    end
    accepted=check_preservation_program((program=trial,cover=cover),needs,strategies)
    return (;field,mode=:after_freeze,alternative,attempt,accepted,reads,conflict=nothing)
end

function compare_method_pairs(problem,proof,reads,needs,strategies)
    start=time_ns()
    length(reads)==proof.work || error("A cover fold lost its actual access position")
    seal=response_digest((;problem,generator=proof.execution.generator.definition,
        proof.status,proof.paths,proof.execution.interrupted,reads))
    alternatives=NamedTuple[]
    if proof.status==:verified
        for field in (:quantifier,:recovery)
            push!(alternatives,paired_cover_method(proof,proof.solution.program,field,needs,strategies))
        end
    end
    return (;version=METHOD_PAIR_VERSION,seal,reads,alternatives,elapsed_ns=Int(time_ns()-start))
end

include("MethodFactors.jl")
