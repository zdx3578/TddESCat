# Factor the incidence relation of independently re-executed public clicks.
# This experiment never modifies the original live learner.
include(joinpath(@__DIR__,"../../julia/TddESCat/src/AdjacentEffects.jl"))
const Effects=AdjacentEffects
include(joinpath(@__DIR__,"../bench/v22_test_kernel.jl"))
codes(values)=Effects.quotient_codes(values)

function read_observation()
    count=parse(Int,readline())
    trials=NamedTuple[]
    for _ in 1:count
        row=parse.(Int,split(readline()))
        column,line,colour,matching,endpoint=row[1:5]
        writes=Dict((row[i],row[i+1])=>row[i+2]+1 for i in 6:3:length(row))
        push!(trials,(;site=(column,line),colour,matching=matching==1,endpoint,writes))
    end
    trials
end

function factor(worker,columns,answers)
    Effects.quotient_factor!(worker,Vector{Int}[codes(column) for column in columns],codes(answers))
end

# Dual view: group sites by their entire response to all actually tested
# commands, and commands by their whole effect restricted to those sites.
function incidence(worker,trials)
    sites=sort!([trial.site for trial in trials if trial.matching])
    isempty(sites) && error("empty support")
    rows=[[get(trial.writes,site,0) for site in sites] for trial in trials]
    projected=codes(rows)
    endpoints=[trial.endpoint for trial in trials]
    colours=[trial.colour for trial in trials]
    full=factor(worker,[endpoints],projected)
    full.witness==(0,0) || error("identical endpoints with different projections")
    reverse=factor(worker,[projected],endpoints)
    local_read=factor(worker,[colours],projected)
    response=factor(worker,rows,ones(Int,length(sites)))
    members=[sites[findall(==(group),response.classes)] for group in sort!(unique(response.classes))]
    println("tested=",length(trials)," screen_classes=",maximum(codes(endpoints)),
        " projected_classes=",maximum(projected)," members=",members,
        " projection_to_screen_conflict=",reverse.witness," colour_conflict=",local_read.witness)
    members
end

function role_input(trial,sites)
    column,line=trial.site
    anchor=(clamp(column,extrema(first,sites)...),clamp(line,extrema(last,sites)...))
    Effects.QuotientInput((6,column,line),(6,-1,-1),anchor,length(sites),1,zeros(UInt8,0,0))
end

function role_answer(trial,sites)
    values=[get(trial.writes,site,0) for site in sites]
    allequal(values) ? first(values) : -1
end

function transfer(worker,train,test,groups)
    inputs=[role_input(trial,sites) for trial in train for sites in groups]
    responses=[role_answer(trial,sites) for trial in train for sites in groups]
    labels=codes(responses)
    representatives=[responses[findfirst(==(code),labels)] for code in 1:maximum(labels)]
    axis=Effects.quotient_axis(inputs,(:from_effect,:identity,nothing))
    children=Effects.coarsen_quotient_axis(axis,inputs,[labels,codes(iszero.(responses))])
    programs=NamedTuple[]
    for variant in [axis;children]
        proof=factor(worker,[variant.column],labels)
        proof.witness==(0,0) || continue
        push!(programs,(;variant,proof))
    end
    println("role_programs=",[(item.variant.program[2],maximum(item.variant.column)) for item in programs])
    # The second observation contributes only pre-action support to binding.
    visible=Set(trial.site for trial in test if trial.matching)
    targets=[sites for sites in groups if issubset(sites,visible)]
    isempty(targets) && error("no completely retained role")
    attempts=answered=correct=changes=recovered=0
    for trial in test, sites in targets
        input=role_input(trial,sites)
        predictions=Int[]
        for item in programs
            value=Effects.quotient_read(input,item.variant.program)
            index=findfirst(==(value),item.variant.values)
            isnothing(index) && continue
            label=item.proof.table[item.proof.classes[index]]
            push!(predictions,representatives[label])
        end
        proposed=!isempty(predictions) && allequal(predictions) ? first(predictions) : -1
        actual=role_answer(trial,sites)
        attempts+=1
        answered+=proposed>=0
        correct+=proposed>=0 && proposed==actual
        changes+=actual>0
        recovered+=actual>0 && proposed==actual
    end
    println("retained_groups=",length(targets)," trials=",attempts," answered=",answered,
        " correct=",correct," changes=",changes," changes_correct=",recovered)
end

with_test_kernel(only(ARGS)) do worker
    for _ in 1:parse(Int,readline())
        println("pair=",readline())
        train=read_observation()
        groups=incidence(worker,train)
        test=read_observation()
        transfer(worker,train,test,groups)
        incidence(worker,test)
    end
    println("native=",Effects.quotient_stats(worker))
end
