include("ActionTransport.jl")
include("QuotientDimensions.jl")
include("PartitionSearch.jl")

const QuotientScope=Tuple{Bool,Bool,Bool}
quotient_scope(input)=(input.count>0,input.previous[1]==6,input.command[1]==6)

struct QuotientRule
    reference::Symbol
    axes::Vector{QuotientAxis}
    proof::QuotientProof
    answers::Vector{Vector{Edit}}
    unresolved::BitSet
    dependencies::Vector{String}
    kinds::Vector{Int}
end

include("QuotientMembers.jl")
include("ResponseIncidence.jl")
include("RoleBindings.jl")
include("OperationalRoles.jl")
include("NativeGoals.jl")
include("RoleProposals.jl")

mutable struct QuotientLearning
    worker::ActionKernel
    samples::Dict{QuotientScope,Vector{QuotientSample}}
    rules::Dict{QuotientScope,Vector{QuotientRule}}
    trials::Dict{Any,Tuple{Int,Int}}
    predictions::Dict{Command,NamedTuple}
    counts::Dict{Symbol,Int}
    members::MemberQuotients
    responses::ResponseIndex
end
QuotientLearning(worker)=QuotientLearning(worker,Dict(),Dict(),Dict(),Dict(),Dict(),MemberQuotients(),ResponseIndex())
function count_quotient!(learning,name,amount=1)
    learning.counts[name]=get(learning.counts,name,0)+amount
end

function relative_quotient_answer(sample,reference)
    reference===:port && return sample.endpoint
    column,row=quotient_origin(sample.input,reference)
    Edit[(edit[1]-column,edit[2]-row,edit[3],edit[4]) for edit in sample.endpoint]
end

# A step is a proper quotient iff each current class has one image and at
# least two distinct classes have the same image. Test the CURRENT pair,
# irrespective of the joint answer, the label numbers or their order.
# Keep a conflicting pair of original rows for a non-function.
const QuotientSteps=Dict{Tuple{Vector{Int},Vector{Int}},
    NamedTuple{(:strict,:witness),Tuple{Bool,Tuple{Int,Int}}}}

function quotient_step!(steps,parent,child)
    length(parent)==length(child) || throw(DimensionMismatch("Unaligned quotient observations"))
    get!(steps,(parent,child)) do
        first_row=Dict{Int,Int}()
        images=Set{Int}()
        merged=false
        for i in eachindex(parent,child)
            earlier=get!(first_row,parent[i],i)
            if earlier==i
                merged |= in!(child[i],images)
            elseif child[earlier]!=child[i]
                return (strict=false,witness=(earlier,i))
            end
        end
        (strict=merged,witness=(0,0))
    end
end

# Within one axis, recurse towards coarser forms while keeping the same
# joint purpose. Equal finite partitions share proofs, not their algorithms.
function quotient_descend!(solutions,selection,alternatives,answers,seen,checks,steps=QuotientSteps())
    identity=Tuple(axis.program for axis in selection)
    identity in seen && return
    push!(seen,identity)
    expanded=false
    for (position,axis) in pairs(selection)
        children=get(alternatives,axis.program[1],QuotientAxis[])
        for child in children
            child.column===axis.column && continue
            quotient_step!(steps,axis.column,child.column).strict || continue
            candidate=copy(selection)
            candidate[position]=child
            key=Tuple(item.column for item in candidate)
            sufficient=get!(checks,key) do
                quotient_conflict(key,answers)==(0,0)
            end
            sufficient || continue
            expanded=true
            quotient_descend!(solutions,candidate,alternatives,answers,seen,checks,steps)
        end
    end
    expanded || push!(solutions,selection)
end

function fit_quotient!(learning,samples,reference,rules)
    inputs=[sample.input for sample in samples]
    outputs=[relative_quotient_answer(sample,reference) for sample in samples]
    answers=quotient_codes(outputs)
    # No repeated output program has yet been witnessed.
    maximum(answers)==length(samples) && return
    worker=learning.worker
    primary=primitive_quotient_axes(inputs)
    axes=copy(primary)
    # First ask whether the command pair is sufficient. The witness is
    # from real earlier receipts. Position itself is deliberately absent.
    coarse=quotient_factor!(worker,[primary[1].column,primary[2].column],answers)
    if coarse.witness!=(0,0) && (first(inputs).count>0 || first(inputs).command[1]==6)
        anchor=first(inputs).command[1]==6 ? :click : :member
        candidates=relative_distinction(inputs,coarse.witness,anchor)
        # Keep the least distinguishing reads covering the most actual
        # disagreements. Multiple tied programs can define the same column.
        if !isempty(candidates)
            winners=separating_reads(learning,coarse.classes,(axis.column for axis in candidates),answers)
            for k in winners
                push!(axes,candidates[k])
                count_quotient!(learning,:relative_inventions)
            end
        end
    end
    primitive=[axis.column for axis in axes]
    initial=quotient_factor!(worker,primitive,answers)
    if initial.witness!=(0,0)
        count_quotient!(learning,:counterexamples)
        invented=invent_quotient_axes!(axes,inputs,answers,learning)
        count_quotient!(learning,:invented_reads,invented)
    end
    # Equal observable inputs with different endpoints remain undecided.
    # Preserve the ambiguous class, never erase its negative examples.
    groups=Dict{Vector{Int},Vector{Int}}()
    for position in eachindex(inputs)
        key=[axis.column[position] for axis in axes]
        push!(get!(Vector{Int},groups,key),position)
    end
    unresolved=BitSet()
    for group in values(groups)
        allequal(answers[group]) || union!(unresolved,group)
    end
    if !isempty(unresolved)
        answers=quotient_codes([position in unresolved ? 0 : answer for (position,answer) in pairs(answers)])
    end
    representatives=Vector{Edit}[outputs[findfirst(==(label),answers)] for label in 1:maximum(answers)]
    purposes=[answers,quotient_codes(length.(outputs)),
        quotient_codes([sort!(unique!([edit[4] for edit in output])) for output in outputs]),
        quotient_codes([isempty(output) for output in outputs])]
    # Both caches are local to this exact observation set. Two different
    # parents reaching the same candidate need independent order checks.
    steps=QuotientSteps()
    alternatives=Dict{Symbol,Vector{QuotientAxis}}()
    for axis in primary
        children=coarsen_quotient_axis(axis,inputs,purposes)
        filter!(child->quotient_step!(steps,axis.column,child.column).strict,children)
        isempty(children) && continue
        alternatives[axis.program[1]]=children
        count_quotient!(learning,:coarsenings,length(children))
        length(unique([child.column for child in children]))>1 && count_quotient!(learning,:branching_axes)
    end
    columns=[axis.column for axis in axes]
    search=partition_search(worker,columns,answers;scope=(objectid(samples),reference))
    for k in (:columns,:unique_columns,:queued,:pruned,:nodes,:asks,:constructed,:tested,:transmitted,:delta)
        count_quotient!(learning,Symbol("search_",k),getproperty(search,k))
    end
    minima=materialize_minima(search)
    count_quotient!(learning,:minimal_readings,length(minima))
    length(minima)>1 && count_quotient!(learning,:antichains)
    solutions=Vector{QuotientAxis}[]
    seen=Set{Any}()
    checks=Dict{Tuple,Bool}()
    for key in minima
        quotient_descend!(solutions,axes[key],alternatives,answers,seen,checks,steps)
    end
    count_quotient!(learning,:projection_checks,length(steps))
    count_quotient!(learning,:nonfunctional_projections,count(e->e.witness!=(0,0),values(steps)))
    count_quotient!(learning,:relaxation_checks,length(checks))
    dependencies=sort!(unique!(vcat([sample.before for sample in samples],[sample.event for sample in samples])))
    kinds=[input.command[1] for input in inputs]
    proofs=Dict{Vector{Int},QuotientProof}()
    for selection in solutions
        # Canonicalize the joint reading *before* constructing an expensive
        # diagram for another program with the same finite kernel.
        selected=Vector{Int}[axis.column for axis in selection]
        joint=joint_column(selected,length(inputs))
        maximum(joint)==length(inputs) && continue
        proof=get!(proofs,joint) do
            count_quotient!(learning,:proof_diagrams)
            quotient_factor!(worker,[joint],answers)
        end
        proof.witness==(0,0) || error("invalid sufficient reading")
        push!(rules,QuotientRule(reference,selection,proof,representatives,unresolved,dependencies,kinds))
        count_quotient!(learning,:operator_fits)
        any(is_invented_read,selection) && count_quotient!(learning,:invented_fits)
        length(primary)-length(selection)>=2 && count_quotient!(learning,:recursive_fits)
    end
end

quotient_identity(scope,rule,values,answer) =
    (scope,rule.reference,Tuple(axis.program for axis in rule.axes),Tuple(values),answer)

function bind_quotient(rule,input)
    values=Any[]
    indices=collect(eachindex(rule.proof.classes))
    for axis in rule.axes
        value=quotient_read(input,axis.program)
        isnothing(value) && return nothing
        push!(values,value)
        filter!(index->axis.values[index]==value,indices)
        length(indices)>=2 || return nothing
    end
    length(indices)>=2 || return nothing
    index=first(indices)
    index in rule.unresolved && return nothing
    # A quotient may predict a different binding of an observed command.
    # A never observed command cannot borrow another action's authority.
    any(position->rule.kinds[position]==input.command[1],indices) || return nothing
    group=rule.proof.classes[index]
    answer=rule.answers[rule.proof.table[group]]
    identity=quotient_identity(quotient_scope(input),rule,values,answer)
    (;identity,answer,support=length(indices),representative=index)
end

function instantiate_quotient(rule,input)
    binding=bind_quotient(rule,input)
    isnothing(binding) && return nothing
    answer=binding.answer
    col,row=quotient_origin(input,rule.reference)
    result=Edit[]
    for (horizontal,vertical,prior,observed) in answer
        column=col+horizontal
        line=row+vertical
        checkbounds(Bool,input.frame,line+1,column+1) && input.frame[line+1,column+1]==prior ||
            return nothing
        push!(result,(column,line,prior,observed))
    end
    # Approval follows the exact program, including its learned codebooks.
    # A new or refined program never inherits its parent's confirmations.
    (;binding.identity,result,binding.support,rule)
end

function quotient_forecast(memory,frame,command)
    learning=memory.quotient
    previous=memory.previous
    if isnothing(learning) || isnothing(previous) || command[1]==7
        return nothing
    end
    get!(learning.predictions,command) do
        input=quotient_input(previous,frame,command)
        candidates=NamedTuple[]
        reads=String[previous.before,previous.event]
        rules=get(learning.rules,quotient_scope(input),nothing)
        if !isnothing(rules)
            isempty(rules) || append!(reads,first(rules).dependencies)
            for rule in rules
                candidate=instantiate_quotient(rule,input)
                isnothing(candidate) || push!(candidates,candidate)
            end
        end
        confirmed=NamedTuple[]
        for candidate in candidates
            correct,wrong=get(learning.trials,candidate.identity,(0,0))
            correct>0 && wrong==0 && push!(confirmed,candidate)
        end
        # Different answers are competition, not evidence for the first.
        conflict=!isempty(candidates) && !allequal(candidate.result for candidate in candidates)
        admitted=!conflict && !isempty(confirmed)
        edits=admitted ? first(confirmed).result : Edit[]
        members=member_predictions(learning,input,reads)
        (;candidates,confirmed,edits,admitted,conflict,members,reads=sort!(unique!(reads)))
    end
end

function learn_quotient!(memory,change,frame;menu=Int[],response_roots=String[],index_response=true)
    learning=memory.quotient
    isnothing(learning) && return
    if !isnothing(memory.previous)
        # This lookup reads only the prior prefix, including on replay.
        report=quotient_forecast(memory,frame,change.command)
        count_quotient!(learning,:invented_candidates,
            count(item->any(is_invented_read,item.rule.axes),report.candidates))
        count_quotient!(learning,:trial_steps,Int(!isempty(report.candidates)))
        count_quotient!(learning,:disputes,Int(report.conflict))
        count_quotient!(learning,:admitted_steps,Int(report.admitted))
        count_quotient!(learning,:admitted_correct,Int(report.admitted && report.edits==change.endpoint))
        for candidate in report.candidates
            old=get(learning.trials,candidate.identity,(0,0))
            valid=candidate.result==change.endpoint
            learning.trials[candidate.identity]=(old[1]+Int(valid),old[2]+Int(!valid))
            count_quotient!(learning,valid ? :confirmations : :refutations)
        end
        input=quotient_input(memory.previous,copy(frame),change.command)
        learn_members!(learning,input,change,report)
        scope=quotient_scope(input)
        samples=get!(Vector{QuotientSample},learning.samples,scope)
        push!(samples,QuotientSample(input,copy(change.endpoint),change.before,change.event))
        rules=QuotientRule[]
        for reference in (:screen,:member,:click)
            reference===:member && !scope[1] && continue
            reference===:click && !scope[3] && continue
            fit_quotient!(learning,samples,reference,rules)
        end
        learning.rules[scope]=rules
    end
    index_response && register_response!(learning.worker,learning.responses,change,frame;
        menu,dependencies=response_roots)
    learning.members.ports=effect_ports(change.endpoint)
    empty!(learning.predictions)
end
