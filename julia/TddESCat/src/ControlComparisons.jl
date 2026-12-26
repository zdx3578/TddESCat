# Rank interventions conditional on a fixed (pre-dispatch) relation.
# Each read is a covered previous value, an issued write, or unknown.
struct ControlReading
    command::Command
    edits::Vector{Edit}
    held::Vector{Edit}
    hold::Bool
    reads::Vector{String}
end

function control_reading(result)
    prediction=result.prediction
    rows=Edit[Base.tail(e) for e in prediction.edits if first(e)==0]
    written=Set(e[1:2] for e in rows)
    held=Edit[]
    for binding in result.trace.programs.bindings
        binding.status==:issued || continue
        for e in binding.held
            (e[2],e[3]) in written || push!(held,Base.tail(e))
        end
    end
    ControlReading(prediction.command,rows,sort!(unique!(held)),
                   prediction.expects_empty,sort!(unique(prediction.reads)))
end

function control_answers(target,trial,equalize)
    values=Dict{Address,Int}()
    for item in (trial.edits,trial.held), (x,y,_,b) in item
        haskey(values,(x,y)) && error("contradictory control read")
        values[(x,y)]=b
    end
    active=Int[]
    questions=Address[]
    for (i,(x,y,old,new)) in pairs(target)
        value=get(values,(x,y),trial.hold ? old : nothing)
        isnothing(value) && continue
        push!(active,i)
        push!(questions,(value,new))
    end
    verdict=zeros(Int8,length(target))
    if !isempty(active)
        answers=equalize(questions)
        length(answers)==length(active) || error("incomplete control answers")
        for (k,where) in pairs(active)
            verdict[where]=answers[k] ? 1 : -1
        end
    end
    verdict
end

function compare_controls(target::Vector{Edit},candidates,anchor,opponent;
                          equalize=local_equalizer,project=nothing)
    !isempty(target) && length(unique(e[1:2] for e in target))==length(target) &&
        all(e->e[3]!=e[4],target) || error("ambiguous or empty control purpose")
    commands=[r.command for r in candidates]
    allunique(commands) && anchor!=opponent && anchor in commands && opponent in commands &&
        all(c->first(c) in 1:6,commands) || error("invalid control alternatives")
    answers=[control_answers(target,r,equalize) for r in candidates]
    rival=answers[findfirst(==(opponent),commands)]
    # A whole target is never silently weakened to a favourable subset.
    # If an alternative can only partially cover it, retain the original attempt.
    scores=map(answers,commands) do row,c
        hit=count(==(1),row)
        contradicted=count(==(-1),row)
        unique=count(i->row[i]==1 && rival[i]==-1,eachindex(row))
        shared=count(i->row[i]==rival[i]==1,eachindex(row))
        status=c==opponent ? :comparison : hit==length(target) ? :covered :
            contradicted>0 ? :opposed : :unknown
        (;hit,contradicted,distinct=unique,shared,unknown=length(row)-hit-contradicted,status)
    end
    choice=anchor
    known=findfirst(==(anchor),commands)
    projection=isnothing(project) ? nothing : project([c!=opponent for c in commands],answers)
    accepted=isnothing(projection) ? findall(s->s.status==:covered,scores) : projection.selected
    accepted==findall(s->s.status==:covered,scores) || error("inconsistent control projection")
    possible=commands[accepted]
    if anchor in possible
        reason=:covered
    elseif isempty(possible)
        reason=scores[known].status==:opposed ? :no_complete_substitute : :unresolved
    else
        reason=:complete_substitute
        # Stable in the presence of reordered service responses.
        choice=argmin(c->(sum(c .!= anchor),sum(abs,c.-anchor),c),possible)
    end
    i=findfirst(==(choice),commands)
    strict=scores[i].status==:opposed || any(==(1),rival) ? :refuted :
        scores[i].distinct==length(target) ? :supported : :unknown
    result=(;selected=choice,reason,strict,scores)
    isnothing(projection) ? result : merge(result,(;projection))
end
