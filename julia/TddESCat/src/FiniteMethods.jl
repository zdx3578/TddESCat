# A method stores only the typed skeleton and the producer of necessary
# inequalities. Coordinates, labels, commands and fitted arguments do
# not cross to the child application.
signature(orders)=T.semantic_hash([(o.axis,o.sign,[[p[1] for p in r] for r in o.roles]) for o in orders])
seal_record(data)=merge(data,(;seal=T.semantic_hash(data)))
function validate(record)
    raw=Base.structdiff(record,(;seal=nothing))
    T.semantic_hash(raw)==record.seal || error("Changed method record")
    raw
end

function parameter_edits(term,counts)
    word=Int[only(findall(==(op),OPERATORS)) for op in term.word]
    sums=[0;cumsum(counts)]
    input=term.port==1 ? collect(1:length(counts)) : sums[1:end-1]
    output=term.goal==1 ? counts : sums[2:end]
    drops=Int[]
    for i in eachindex(word)
        other=deleteat!(copy(word),i)
        args=deleteat!(copy(term.args),i)
        row=findfirst(j->application(input[j],other,args)!=output[j],eachindex(output))
        push!(drops,isnothing(row) ? 0 : row)
    end
    drops
end

function accelerator(program;screened=false)
    code=recipes(program.word)
    !isnothing(code) && code==program.code && program.passes>=1 ||
        error("Unreproducible verification program")
    Accelerator(program.role,program.goal,program.port,
        Int[only(findall(==(op),OPERATORS)) for op in program.word],
        code,program.passes,Region[],0,0,0,0,0,coupling(program;screened))
end

function usable(method,parent,roots,epoch,invalid)
    parent in invalid && return "withdrawn"
    isnothing(method) && return "absent"
    validate(method)
    !isdisjoint([method.seal;method.lineage;method.roots],invalid) && return "withdrawn"
    epoch>method.through || return "order"
    (parent in method.parents || !isdisjoint(roots,method.roots)) && return "overlap"
    "bound"
end

"""Freeze the ordinary search or a checked rewrite on a fresh parent.

Roots must be the actual support of that input. Missing or shared roots
suppress transfer. No receipt or next-count parameter exists here.
"""
function propose(blocks;parent,roots,epoch=0,method=nothing,invalid=String[],extent=nothing,
        frame=nothing,budget=65536,screened::Bool=false)
    parent isa String && !isempty(parent) || throw(ArgumentError("Unbound parent"))
    epoch isa Int && epoch>=0 || throw(ArgumentError("Invalid issue order"))
    known=epoch>0 && length(roots)==length(blocks) && all(x->x isa String && !isempty(x),roots) &&
        allunique(roots) && isdisjoint(roots,invalid)
    support=known ? String[roots...] : String[]
    state=known ? usable(method,parent,support,epoch,invalid) : "missing"
    active=state=="bound"
    engine=active ? accelerator(method.program;screened) : nothing
    answer=search(blocks,engine;extent,frame,budget)
    usage=active ? projected_usage(engine,(;engine.calls,engine.contracted,engine.rejected,
        engine.inequalities,engine.tested,generated=length(engine.rows))) : nothing
    parents=active ? method.parents : String[]
    dependencies=active ? [method.seal;method.lineage;method.roots] : String[]
    used=active ? method.seal : nothing
    seal_record((;parent,epoch,roots=support,state,used,parents,dependencies,usage,
        counts=length.(blocks),answer,authority=false))
end

"""Compare the frozen edit set with one later public receipt.

Only a nonempty correction to the identity, with an independently
confirmed root and a necessary node at every slot, may teach a method.
"""
function settle(packet,actual,confirmation;invalid=String[])
    validate(packet)
    a=packet.answer
    offered=a.state=="solved"
    labels,_=normalized([actual],a.certificate.extent,nothing)
    correct=offered && a.edits==only(labels)
    blocked=[packet.roots;packet.dependencies;packet.parent;packet.seal]
    fresh=confirmation isa String && !isempty(confirmation) && confirmation ∉ blocked &&
        !isempty(packet.roots) && isdisjoint([blocked;confirmation],invalid)
    eligible=correct && fresh && !isempty(a.edits) && length(a.certificate.terms)==1 &&
        length(a.certificate.orders)==1 && packet.state in ("absent","bound")
    lesson=nothing
    if eligible
        t=only(a.certificate.terms)
        drops=parameter_edits(t,packet.counts)
        if !isempty(drops) && all(!iszero,drops)
            shape=(;role=signature(a.certificate.orders),t.goal,t.port,t.word)
            lesson=seal_record((;packet.parent,packet.epoch,roots=[packet.roots;confirmation],packet.used,
                packet.usage,issue=packet.seal,shape,t.args,drops,missed=length(only(labels))))
        end
    end
    (;offered,correct,fresh,lesson,authority=false)
end

"""Anti-unify two checked edits and propose the derived verification program."""
function induce(left,right;ancestor=nothing,invalid=String[])
    (isnothing(left) || isnothing(right)) && return nothing
    validate(left)
    validate(right)
    left.epoch<right.epoch && left.parent!=right.parent && isdisjoint(left.roots,right.roots) &&
        left.args!=right.args && left.shape==right.shape || return nothing
    shape=left.shape
    code=recipes(shape.word)
    isnothing(code) && return nothing
    parents=[left.parent,right.parent]
    roots=[left.roots;right.roots]
    lineage=String[left.seal,right.seal,left.issue,right.issue,left.parent,right.parent]
    passes=1
    if isnothing(ancestor)
        isnothing(left.used) && isnothing(right.used) || return nothing
    else
        validate(ancestor)
        ancestor.program.role==shape.role && ancestor.program.word==shape.word &&
            ancestor.program.port==shape.port && ancestor.program.goal==shape.goal &&
            isdisjoint(parents,ancestor.parents) && isdisjoint(roots,ancestor.roots) || return nothing
        for receipt in (left,right)
            receipt.used==ancestor.seal && receipt.usage.contracted>0 || return nothing
        end
        append!(roots,ancestor.roots)
        append!(parents,ancestor.parents)
        append!(lineage,[ancestor.seal;ancestor.lineage])
        # A surviving strict contraction is a new application site for
        # the same necessary-bound transfer. Publish only a proposal.
        passes+=ancestor.program.passes
    end
    isdisjoint([lineage;roots],invalid) || return nothing
    program=(;shape...,code,passes)
    seal_record((;program,parents,roots,lineage,through=right.epoch,authority=false))
end
