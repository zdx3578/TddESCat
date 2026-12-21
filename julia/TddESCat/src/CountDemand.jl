# Decision-local only. A negative answer to "needed now?" is not evidence
# against a guard. Never alter the learned guard or the proof of a program.
const COUNT_BRANCH_DEMAND=Base.ScopedValues.ScopedValue(false)

function count_display_scope(a,template)
    isnothing(a) && return nothing
    plan=a.projection
    length(plan.displays)==plan.bindings && plan.rejected==0 || return nothing
    matches=count_exclusions(CountDomain(MeterBinding[d.binding for d in plan.displays]),template)
    length(matches)==1 || return nothing
    reading=get(plan.templates,template,nothing)
    if isnothing(reading)
        # No invented zero for an unchecked or missing target.
        reading=project_meter_template(plan,template;record_rejection=false)
    end
    n,checked=reading
    checked || return nothing
    return (;meter=meter_identity(only(matches)),absent=iszero(n))
end

function count_branch_plan!(demand,p,model,a,digest,guards,condition,probe;work=nothing,frame=nothing)
    scope=count_display_scope(a,model.template)
    demand[]=(;channel=p.channel,scope,forms=length(p.alternatives),guards=length(guards),
        terms=isnothing(model.numeric) ? 0 : length(model.numeric.terms),
        hypotheses=isnothing(model.numeric) ? 0 : length(model.numeric.claims),
        representative=nothing,deferred=String[],separated=nothing)
    # Multiplicity can change the ranking of a contested port. Also retain
    # all original keys on recheck, recovery without a complete feedback
    # index, withdrawal or an ambiguous binding. A calibrated zero with an
    # unrelated lookalike outside the display is not an absent target.
    !isnothing(scope) && scope.absent && a.version==3 && !isnothing(a.digests) &&
        digest ∉ a.digests && get(a.channels,p.channel,0)==1 && p.scoped &&
        isnothing(p.joint_prediction) && isnothing(p.open_owner) && isempty(p.output_reads) &&
        length(guards)>1 && isempty(first(guards)) &&
        all(g->length(g)==1 && inner_predicate(only(g)) isa ComponentColor,Iterators.drop(guards,1)) &&
        !isempty(p.alternatives) && all(o->o.value===0 && option_applicability(o)===proven &&
            o.expression isa ScalarEffectExpression,p.alternatives) || return nothing
    # One probe per branch, even on fallback. A false branch needs two
    # semantics. A missing branch must not inherit a positive decision.
    isnothing(work) || bind_count_frame!(work,frame)
    evaluated=isnothing(work) ? map(g->only(probe(g)),guards) :
        map(g->checked_count_probe!(work,probe,g),guards)
    separated=count(b->b.truth!==proven,evaluated)
    demand[]=merge(demand[],(;separated))
    if iszero(separated) && all(b->isempty(b.relations),evaluated)
        witnesses=guard_witnesses(condition,first(guards))
        if all(g->guard_witnesses(condition,g)==witnesses,guards)
            ids=String[content_hash(JSON.json(Vector{UInt8},b.guard)) for b in evaluated]
            if allunique(ids)
                demand[]=merge(demand[],(;representative=first(ids),deferred=ids[2:end]))
            end
        end
    end
    return evaluated
end

# One cache belongs to one candidate and its immutable public frame. Only
# complete, single-port absolute colour predicates may read it. Never memoize
# answers across frames, relative bindings, evidence paths or relation readers.
const COUNT_GUARD_PLAN=Base.ScopedValues.ScopedValue(false)
mutable struct CountGuardWork
    answers::Dict{Tuple{Int,Pixel,Vector{Pixel},UInt8},NamedTuple}
    requests::Int
    hits::Int
    frame::Union{Nothing,Matrix{UInt8}}
end
CountGuardWork()=CountGuardWork(Dict(),0,0,nothing)

# Snapshot only on the first eligible group. Reusing a workspace on a changed
# public frame (including an in-place edit) must never inherit an earlier truth.
function bind_count_frame!(work,frame)
    isnothing(frame) && throw(ArgumentError("Missing public frame for guard probes"))
    if isnothing(work.frame) || work.frame != frame
        empty!(work.answers)
        work.frame=copy(frame)
    end
end

function checked_count_probe!(work,probe,g)
    isempty(g) && return only(probe(g))
    atom=only(g)
    p=inner_predicate(atom)
    work.requests+=1
    if !(atom isa ComponentColor || (atom isa EffectPortPredicate && atom.port==1)) || !(p isa ComponentColor)
        return only(probe(g))
    end
    key=(atom isa ComponentColor ? 0 : 1,p.at,p.offsets,p.pigment)
    prior=get(work.answers,key,nothing)
    if !isnothing(prior)
        work.hits+=1
        return prior
    end
    answer=only(probe(g))
    isempty(answer.relations) || error("Unexpected provenance on a pure component guard")
    return work.answers[key]=answer
end

# Relation atoms can produce an unknown number of legal guards. Never execute
# their generator to estimate the size of the generator itself.
function guard_obligation(guards,forms)
    for g in guards, atom in g
        inner_predicate(atom) isa RelationPredicate && return nothing
    end
    return Base.checked_mul(2forms,length(guards))
end

function begin_count_plan!(work,demand,p,model,a,digest,guards,condition,probe,frame)
    before=time_ns()
    raw=guard_obligation(guards,length(p.alternatives))
    requests,hits=work.requests,work.hits
    evaluated=count_branch_plan!(demand,p,model,a,digest,guards,condition,probe;work,frame)
    skipped=2length(p.alternatives)*length(demand[].deferred)
    attempted=isnothing(raw) ? nothing : raw-skipped
    actual=work.requests-requests
    forecast=(;raw,attempted,probes=actual,physical=actual-(work.hits-hits))
    return evaluated,merge(forecast,(preparation_ns=time_ns()-before,))
end

# Mixed, fresh ports still owe every identity. Rank only the distinct answers,
# retaining the original guard order and both semantics for each unknown.
const COUNT_PARTITION=Base.ScopedValues.ScopedValue(false)

function count_partition(p,evaluated,guards,condition,row)
    # evaluated is only supplied after count_branch_plan! verified the frame,
    # unique channel, complete feedback index, fresh digest and readable zeros.
    length(guards)>2 && length(p.alternatives)>1 && row.separated>0 &&
        first(evaluated).truth===proven &&
        all(b->b.truth in (proven,unknown_truth) && isempty(b.relations),evaluated) ||
        return nothing
    isnothing(p.dormant) || !isnothing(p.dormant.active) || return nothing
    witnesses=guard_witnesses(condition,first(guards))
    all(g->guard_witnesses(condition,g)==witnesses,guards) || return nothing
    first_unknown=findfirst(b->b.truth===unknown_truth,evaluated)
    isnothing(first_unknown) && return nothing
    leaders=Int[b.truth===proven ? 1 : first_unknown for b in evaluated]
    # There is no relationship between equality of truth and equality of
    # authorization. Keep an explicit descriptor for each deferred predicate.
    branches=NamedTuple{(:index,:predicate,:truth,:bytes),Tuple{Int,String,Truth,Vector{UInt8}}}[]
    return (;leaders,branches,anchors=similar(branches,0))
end

function postpone_count_branch!(partition,index,bytes,predicate,truth,p,attempted)
    push!(partition.branches,(;index,predicate,truth,bytes))
    # Maintain the original logical denominator. No expression, qualification
    # or withdrawal is looked up per cell here. Report actual work separately.
    attempted[]+=2length(p.alternatives)
    d=p.dormant
    if !isnothing(d)
        a=d.account
        a.candidates+=2d.size
        a.dormant+=2d.size
        a.prefiltered+=2d.size
        a.mixed+=2d.mixed_count
    end
end

struct CountFormula
    expression::ScalarEffectExpression
    reads::Vector{String}
    definition_reads::Vector{String}
end

function attach_count_partition!(c::ProjectedClaims,plan,p,scope,demand,recipes=nothing)
    positions=isnothing(p.dormant) ? eachindex(p.alternatives) : p.dormant.active
    width=2length(positions)
    compact=!isnothing(recipes)
    anchors=compact ? 4 : 2width
    width>0 && length(c.slots)==anchors && length(c.programs)==2 ||
        error("Mixed port lacks distinct proven and unresolved representatives")
    # Only the two anchor columns are materialized. Store neither a closure
    # over a frame nor a live reference to the feedback or definition cache.
    encodings=Vector{UInt8}[]
    for pos in positions
        encoding=p.materialized[pos].encoding
        push!(encodings,encoding isa EffectExpressionEncoding ? encoding.bytes : encoding)
    end
    for truth in (proven,unknown_truth)
        # Each recipe reuses the anchor's verified expression partition.
        i=p.partitions[truth].index
        program=c.programs[i]
        c.programs[i]=merge(program,(reuses=count(b->b.truth===truth,plan.branches),))
    end
    compact && !(length(plan.anchors)==2 && 2length(recipes)+2==width) &&
        error("Incomplete mixed count formulas")
    missing=length(plan.leaders)*width-anchors
    work=Dict("branches"=>length(plan.branches),"postponed"=>missing,
              "restored"=>0,"restore_ns"=>0,"definition_reads"=>0,"definition_ns"=>0)
    definitions=Dict{Int,Vector{NTuple{2,String}}}()
    c.pending=(;missing,plan.branches,width,encodings,definitions,p.definition_head,p.qualification_tail,
               p.frozen_scope,scope.qualification_prefix,work,recipes,plan.anchors)
    demand[]=merge(demand[],(partition=work,))
    return c
end

# An effect-discrimination proposal names every definition that predicts a
# value. A channel dispute elsewhere in this action need not instantiate
# qualifications, query references, or the unresolved guard's definitions.
function discrimination_definitions(forecasts)
    ids=String[]
    for group in forecasts
        claims=group.claims
        pending=has_pending_count(claims)
        retained=pending ? materialized_count_claims(claims) : claims
        for (q,id) in claim_parts(retained)
            isnothing(q.holds) || push!(ids,id.definition)
        end
        pending && append_count_definitions!(ids,claims)
    end
    return sort!(unique!(ids))
end

function append_count_definitions!(ids,c::ProjectedClaims)
    memo=effect_definition_memo()
    memory=isnothing(memo) ? nothing : memo.planner
    captures=isnothing(memory) ? nothing : memory.definition_reads
    data=c.pending
    first_read=!isnothing(captures) && isempty(data.definitions)
    offset=length(ids)
    append_count_pairs!(ids,data,time_ns())
    first_read && capture_count_definitions!(captures,data,ids,offset)
    return ids
end

# The optional recipe field is abstract. Dispatch on its concrete wire types
# once per port, outside both loops. Charge first specialization to the reader.
function append_count_pairs!(ids,data,start)
    for b in Iterators.flatten((data.anchors,data.branches))
        b.truth===proven || continue
        pairs=get(data.definitions,b.index,nothing)
        if isnothing(pairs)
            prefix=query_hash_prefix(data.definition_head,b.bytes,",")
            # The first expression of a sparse anchor already has two ids.
            first_index=b.index==1 ? 2 : 1
            pairs=NTuple{2,String}[effect_definition_pair(prefix,data.encodings[i])
                                   for i in first_index:length(data.encodings)]
            data.definitions[b.index]=pairs
            data.work["definition_reads"]+=2length(pairs)
        end
        for (sufficient,total) in pairs
            push!(ids,sufficient,total)
        end
    end
    data.work["definition_ns"]+=Int(time_ns()-start)
    return ids
end

# Publish all columns atomically to the first identity reader. An early reader
# (including a contrast proposal on a losing candidate) pays for its own rows.
# Preserve interleaved predicate order, witness lists and definition reads.
function restore_count_identities!(c::ProjectedClaims)
    data=c.pending
    isnothing(data) && return c
    return restore_count_columns!(c,data,time_ns())
end

function restore_count_columns!(c,data,started)
    slots=Vector{Int}(undef,length(c))
    aliases=Vector{Union{Nothing,DeclarationAlias}}(undef,length(c))
    width=data.width
    pending=1
    anchor=1
    compact=!isnothing(data.recipes)
    stride=compact ? 2 : width
    for block in 1:length(data.branches)+2
        base=(block-1)*width
        first_index=1
        if pending>length(data.branches) || data.branches[pending].index!=block
            copyto!(slots,base+1,c.slots,anchor,stride)
            copyto!(aliases,base+1,c.aliases,anchor,stride)
            anchor+=stride
            compact || continue
            b=data.anchors[block==1 ? 1 : 2]
            b.index==block || error("Wrong count anchor")
            first_index=2
        else
            b=data.branches[pending]
            pending+=1
        end
        offset=b.truth===proven ? 0 : stride
        saved=get(data.definitions,b.index,nothing)
        prefix=isnothing(saved) ? query_hash_prefix(data.definition_head,b.bytes,",") : nothing
        for j in first_index:length(data.encodings)
            definitions=isnothing(saved) ? effect_definition_pair(prefix,data.encodings[j]) : saved[j-first_index+1]
            for k in 1:2
                i=2(j-1)+k
                source=offset+(compact ? k : i)
                slot=c.slots[source]
                a=c.aliases[source]
                identity=compact && j>1 ? data.recipes[j-1] : isnothing(a) ? c.bodies[slot] : a
                definition=definitions[k]
                qualification=complete_query_hash(data.qualification_prefix,definition,data.qualification_tail)
                ref=frozen_query_ref(data.frozen_scope,definition)
                branch=(;b.predicate,relation_reads=c.bodies[slot].relation_reads,semantics=k==1 ? :sufficient : :total)
                slots[base+i]=slot
                aliases[base+i]=DeclarationAlias(definition,qualification,ref,identity.expression,
                    identity.reads,identity.definition_reads,branch)
            end
        end
    end
    pending==length(data.branches)+1 && anchor==length(c.slots)+1 ||
        error("Incomplete mixed guard restoration")
    c.slots=slots
    c.aliases=aliases
    c.pending=nothing
    data.work["restored"]=data.missing
    data.work["restore_ns"]=Int(time_ns()-started)
    return c
end
