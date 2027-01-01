"""A fixed vocabulary comparison. The first qualifying prefix supplies all
candidate programs. The first unique screen and command pay once across
the six archives, irrespective of the calibration arm.
"""
module CalibrationStudy
using TddESCat
include("v22_directional_prefixes.jl")
const P=DirectionPrefixes
const T=TddESCat
const C=T.ScoreCalibration
const D=T.DirectionalConditions

function metrics(rows)
    n=length(rows)
    n>0 || return (;n)
    buckets=Dict{Int,NTuple{3,Float64}}()
    for r in rows
        bucket=min(9,floor(Int,10*r.confidence))
        prior=get(buckets,bucket,(0.0,0.0,0.0))
        buckets[bucket]=prior .+ (1.0,r.confidence,Float64(r.correct))
    end
    (;n,nll=sum(r.loss for r in rows)/n,brier=sum(r.brier for r in rows)/n,
      strict_correct=count(r->r.correct && !r.tie,rows),ties=count(r->r.tie,rows),
      first_label_correct=count(r->r.correct,rows),buckets)
end

function forecast(model,early,q)
    predictions=D.predict(early.programs,P.query(q.facts,early.keys))
    models=NamedTuple[]
    labels=Dict{String,String}()
    features=Dict{String,Vector{C.Feature}}()
    for (r,y) in zip(early.programs,predictions)
        isnothing(y) && continue
        key=T.semantic_hash(early.keys[r.column])
        push!(models,(;id=key,prior=1.0))
        labels[key]=string(y)
        features[key]=["source/"*key=>1.0]
    end
    T.circuit_score_ticket(model,q.event,"edit_count","fixed",q.command,q.menu,models,Dict(),labels;features)
end

function compare()
    earlier=P.Sample[]
    seen=Set{Tuple}()
    fixed=nothing
    calibrated=C.Model()
    before=NamedTuple[]
    after=NamedTuple[]
    outside=missing=changed=multiple=0
    tie(probs)=count(x->isapprox(x,maximum(probs);atol=1e-13,rtol=0.0),probs)>1
    function predict(q)
        q.command[1] in (3,4) || return nothing
        ticket=isnothing(fixed) ? nothing : forecast(calibrated,fixed,q)
        baseline=isnothing(ticket) || isempty(ticket.inputs) ? nothing : C.forward(ticket.inputs,calibrated.initial)
        (;q,ticket,baseline)
    end
    function observe(record,edits)
        isnothing(record) && return
        (;q,ticket,baseline)=record
        if isnothing(edits)
            missing+=1
            return
        end
        key=(q.key[1],q.command)
        y=length(edits)
        if q.batch=="final" && q.number<=6
            push!(seen,key)
            push!(earlier,P.sample(q,y))
            if q.number==6
                fixed=P.dictionary(earlier)
            end
            return
        end
        key in seen && return
        push!(seen,key)
        result=T.pullback_scores!(calibrated,ticket,q.event,q.command,q.command,"receipt/"*q.event,q.event,string(y))
        if result.status in (:uncovered,:coverage_gap)
            outside+=1
            return
        end
        @assert result.status==:updated
        push!(before,merge(C.backward(baseline,string(y)),(;tie=tie(baseline.probabilities))))
        push!(after,merge(result,(;tie=tie(ticket.probabilities))))
        multiple+=Int(length(ticket.probabilities)>1)
        changed+=Int(argmax(ticket.probabilities)!=argmax(baseline.probabilities))
    end
    P.stream(predict,observe)
    (;unchanged=metrics(before),learned=metrics(after),outside,missing,changed,multiple)
end
end
