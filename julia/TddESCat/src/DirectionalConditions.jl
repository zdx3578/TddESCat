"""Scoped, independently falsifiable directions over an observed effect.

The meaning of a claim includes its comparison domain, version and purpose.
A proof is one route to using the claim. An observed counterexample is about
the claim itself, and cannot be undone by switching proof routes.
"""
module DirectionalConditions
import ..TddESCat as T
using ..TddESCat: Truth, proven, disproven, unknown_truth, semantic_hash

const Command=NTuple{3,Int}
const SIDES=(:necessary,:sufficient)

value(x::Truth)=x
value(x::Bool)=x ? proven : disproven
value(::Nothing)=unknown_truth
opposite(x)=x==proven ? disproven : x==disproven ? proven : unknown_truth

function conjunction(values)
    uncertain=false
    for input in values
        truth=value(input)
        truth==disproven && return disproven
        uncertain |= truth==unknown_truth
    end
    uncertain ? unknown_truth : proven
end

"""Each deletion is evaluated in three-valued logic on the same occurrence."""
function deletions(values)
    nfalse=count(x->value(x)==disproven,values)
    nunknown=count(x->value(x)==unknown_truth,values)
    [nfalse>Int(value(x)==disproven) ? disproven :
     nunknown>Int(value(x)==unknown_truth) ? unknown_truth : proven for x in values]
end

# Only an observed effect exercises necessity. Only a true condition
# exercises sufficiency. A missing value exercises neither direction.
function directions(condition,effect)
    c=value(condition)
    y=value(effect)
    if c==unknown_truth || y==unknown_truth
        reason=c==y ? :missing_both : c==unknown_truth ? :missing_condition : :missing_effect
        return (;necessary=reason,sufficient=reason)
    end
    necessary=y==disproven ? :untriggered : c==proven ? :supported : :refuted
    sufficient=c==disproven ? :untriggered : y==proven ? :supported : :refuted
    (;necessary,sufficient)
end

function consequences(c)
    (;necessary=value(c)==disproven ? disproven : unknown_truth,
      sufficient=value(c)==proven ? proven : unknown_truth)
end

struct Statement
    scope::String
    purpose::String
    version::String
    predicate::String
    effect::String
    function Statement(scope,purpose,version,predicate,effect)
        all(x->x isa String && !isempty(x),(scope,purpose,version,predicate,effect)) ||
            throw(ArgumentError("Missing predicate identity"))
        new(scope,purpose,version,predicate,effect)
    end
end

function claim_key(q::Statement,side)
    side in SIDES || throw(ArgumentError("Unknown implication direction"))
    "implication/"*semantic_hash((q.scope,q.purpose,q.version,q.predicate,q.effect,String(side)))
end

mutable struct Ledger
    proofs::Dict{String,Vector{Vector{String}}}
    invalid::Set{String}
    facts::Dict{String,Vector{NamedTuple}}
    receipts::Dict{String,String}
    revoked::Set{String}
    used::Set{Tuple{String,String}}
    serial::Int
    pending::Union{Nothing,String}
    # Only the failed, actually executed direction may consume this trace.
    graphs::Dict{Tuple{Command,String,String},String}
end
Ledger()=Ledger(Dict(),Set(),Dict(),Dict(),Set(),Set(),0,nothing,Dict())

# Proofs are a disjunction of conjunctions. Dependencies can also be
# registered claims. Check reachability on insert, including dormant paths.
function reaches(l,source,target,seen=Set{String}())
    source==target && return true
    (source in seen || !haskey(l.proofs,source)) && return false
    push!(seen,source)
    any(p->any(s->reaches(l,s,target,seen),p),l.proofs[source])
end

function available(l,ref,exclude)
    (ref in l.invalid || ref in l.revoked || ref in exclude) && return false
    startswith(ref,"implication/") || return true
    any(p->viable(l,p,exclude),get(l.proofs,ref,()))
end

viable(l,path,exclude=())=all(ref->available(l,ref,exclude),path)
function active(l::Ledger,key)
    key in l.revoked && return Vector{String}[]
    filter(p->viable(l,p),get(l.proofs,key,Vector{String}[]))
end

function judgment(l::Ledger,q::Statement,side)
    key=claim_key(q,side)
    facts=get(l.facts,key,NamedTuple[])
    state=T.reduce_scoped_facts(facts)
    paths=active(l,key)
    (;key,state...,refuted=!isempty(state.against),paths)
end

# Evidence grants a forecast for this side only, never control.
function support!(l::Ledger,q::Statement,side,roots)
    isnothing(l.pending) || throw(ArgumentError("Cannot change a frozen comparison"))
    key=claim_key(q,side)
    !isempty(roots) && all(x->x isa String && !isempty(x) && !reaches(l,x,key) &&
        (!startswith(x,"implication/") || haskey(l.proofs,x)),roots) ||
        throw(ArgumentError("Missing or circular support"))
    paths=get!(l.proofs,key,Vector{String}[])
    path=sort!(unique(String[roots...]))
    path in paths || push!(paths,path)
    key
end

function withdraw!(l::Ledger,source::String)
    (isempty(source) || startswith(source,"implication/")) && throw(ArgumentError("Missing withdrawn source"))
    push!(l.invalid,source)
end



struct Opportunity
    q::Statement
    command::Command
    binding::String
    value::Truth
    function Opportunity(q,command,binding,v)
        command isa Command && T.GeneratedReads.legal(command) && !isempty(binding) ||
            throw(ArgumentError("Incomplete command or binding"))
        new(q,command,binding,value(v))
    end
end

# Validity of the scope and membership in a hypothesized action set
# are deliberately independent. A false condition is a payable opportunity.
function freeze!(l::Ledger,before::String,history::String,legal,opportunities)
    isnothing(l.pending) && !isempty(before) && !isempty(history) && allunique(legal) &&
        all(c->c isa Command && (T.GeneratedReads.legal(c) || c==(7,-1,-1)),legal) ||
        throw(ArgumentError("Invalid prospective comparison"))
    records=NamedTuple[]
    skipped=0
    unique_edges=Set{Tuple{Command,String,String}}()
    for o in opportunities
        if !(o.command in legal)
            skipped+=1
            continue
        end
        needs=claim_key(o.q,:necessary)
        ensures=claim_key(o.q,:sufficient)
        identity=(o.command,o.binding,needs)
        identity in unique_edges && throw(ArgumentError("Duplicate comparison"))
        push!(unique_edges,identity)
        predict=consequences(o.value)
        paths=(;necessary=deepcopy(active(l,needs)),sufficient=deepcopy(active(l,ensures)))
        push!(records,(;o.command,o.binding,condition=Int(o.value),effect=o.q.effect,needs,ensures,paths,
            excludes=predict.necessary==disproven && !isempty(paths.necessary),
            expects=predict.sufficient==proven && !isempty(paths.sufficient)))
    end
    data=(;serial=l.serial+1,before,history,menu=collect(legal),records,skipped)
    seal=semantic_hash(data)
    l.serial+=1
    empty!(l.graphs)
    l.pending=seal
    (;data,seal)
end

"""Read effects by frozen measurement identity, including when no predictor ran.
The caller supplies the *executed* public command and its independent receipt."""
function settle!(l::Ledger,ticket,before,history,sent,echo,event::String,group::String,read_effect;
                 comparable=true)
    data=ticket.data
    semantic_hash(data)==ticket.seal==l.pending && data.serial==l.serial &&
        before==data.before && history==data.history && sent isa Command && echo isa Command && sent==echo && sent in data.menu && comparable isa Bool &&
        !isempty(event) && !isempty(group) && event!=before && !haskey(l.receipts,event) ||
        throw(ArgumentError("Unbound, changed or previously paid occurrence"))
    pending=NamedTuple[]
    spent=Set{Tuple{String,String}}()
    measurements=Dict{Tuple{String,String},Truth}()
    skipped=0
    for r in data.records
        if r.command!=sent
            skipped+=1
            continue
        end
        y=get!(measurements,(r.binding,r.effect)) do
            comparable ? value(read_effect(r.binding,r.effect)) : unknown_truth
        end
        results=directions(Truth(r.condition),y)
        for side in SIDES
            scope=side==:necessary ? r.needs : r.ensures
            outcome=comparable ? getproperty(results,side) : :incomparable
            paths=getproperty(r.paths,side)
            id=semantic_hash((ticket.seal,event,r.binding,scope))
            eligible=outcome in (:supported,:refuted)
            voted=side==:necessary ? r.excludes : r.expects
            # A true condition with a true effect tests necessity even
            # though necessity alone cannot forecast this positive effect.
            # A new test never grants a vote that was not frozen beforehand.
            independent_test=eligible && (scope,group) ∉ l.used && (scope,group) ∉ spent &&
                any(p->viable(l,p,(event,group)),paths)
            independent=independent_test && voted
            eligible && push!(spent,(scope,group))
            proof=semantic_hash((ticket.seal,paths))
            graph=get(l.graphs,(sent,r.binding,scope),nothing)
            push!(pending,(;id,event,group,proof,graph,scope,outcome,eligible,independent,independent_test,voted,
                side,paths,r.binding,r.effect,condition=Truth(r.condition),measured=y))
        end
    end
    # No partial update on a failed measurement. The same strong counterexample
    # is effective even if it arrived while its authorization was suspended.
    semantic_hash(data)==ticket.seal==l.pending || error("Comparison changed during effect read")
    union!(l.used,spent)
    for row in pending
        row.outcome==:refuted && push!(l.revoked,row.scope)
        push!(get!(l.facts,row.scope,NamedTuple[]),deepcopy(row))
    end
    l.receipts[event]=ticket.seal
    empty!(l.graphs)
    l.pending=nothing
    (;facts=pending,skipped,outside=data.skipped,readings=length(measurements),
        denied=unique([row.scope for row in pending if row.outcome==:refuted]))
end



"""Learn incomparable sufficient conjunctions and necessary disjunctions.
The signed literals refer to the caller's frozen, pre-action columns."""
function propose(columns,outcomes,ids;limit=nothing)
    length(outcomes)==length(ids) && allunique(ids) && all(x->x isa String && !isempty(x),ids) &&
        all(c->length(c)==length(ids),columns) || throw(ArgumentError("Misaligned pre-action features"))
    isnothing(limit) || T.positive_integer(limit) || throw(ArgumentError("Invalid search work"))
    cols=[value.(c) for c in columns]
    y=value.(outcomes)
    successes=findall(==(proven),y)
    failures=findall(==(disproven),y)
    unknown=findall(==(unknown_truth),y)
    proposals=Dict{Tuple,NamedTuple}()
    conflicts=NamedTuple[]
    checked=0
    complete=true
    function emit(side,terms,anchor;complement=false)
        # A necessary predicate excludes the whole negative anchor.
        expression=Tuple((column=j,required=(cols[j][anchor]==proven)!=complement) for j in terms)
        mode=(side,expression)
        if !haskey(proposals,mode)
            proposals[mode]=(;side,expression,anchors=String[])
        end
        push!(proposals[mode].anchors,ids[anchor])
    end
    if !isempty(successes) && isempty(failures)
        # Ask the necessity question on the very first success, before
        # the mixed-evidence guard has any reason to run.
        for (j,column) in pairs(cols)
            observed=unique(filter(!=(unknown_truth),column[successes]))
            length(observed)==1 || continue
            for i in successes
                column[i]==only(observed) || continue
                emit(:necessary,[j],i;complement=true)
            end
        end
    elseif !isempty(successes)
        for (side,anchors,contrast) in ((:sufficient,successes,failures),(:necessary,failures,successes))
            for i in anchors
                rows=[BitSet(k for k in eachindex(cols) if cols[k][i]!=unknown_truth &&
                    cols[k][j]==opposite(cols[k][i])) for j in contrast]
                empty=findfirst(isempty,rows)
                if !isnothing(empty)
                    j=contrast[empty]
                    missing=findall(c->unknown_truth in (c[i],c[j]),cols)
                    push!(conflicts,(;side,pair=(ids[i],ids[j]),missing))
                    continue
                end
                if !isnothing(limit) && checked>=limit
                    complete=false
                    break
                end
                result=T.OperationDomains.minimal_checks(rows;limit=isnothing(limit) ? nothing : limit-checked)
                checked+=result.visited
                complete &= result.complete
                for terms in result.checks
                    emit(side,terms,i)
                end
            end
        end
    end
    candidates=sort!(collect(values(proposals));by=x->repr((x.side,x.expression)))
    (;candidates,conflicts,complete,checked,unmeasured=ids[unknown])
end

function evaluate(candidate,values)
    terms=[t.required ? value(values[t.column]) : opposite(value(values[t.column])) for t in candidate.expression]
    c=conjunction(terms)
    candidate.side==:necessary ? opposite(c) : c
end


"""
Within one complete model family, evaluate deterministic alternatives once
per output. Equal training partitions do not license permanent substitution.
"""
function distinctions(columns,targets)
    all(c->length(c)==length(targets),columns) && !isempty(targets) ||
        throw(ArgumentError("Incomplete distinction table"))
    groups=Dict{BitVector,Vector{Int}}()
    programs=NamedTuple[]
    for (j,c) in pairs(columns)
        all(x->x isa Bool,c) || continue
        mask=BitVector(c .== first(c))
        push!(get!(groups,mask,Int[]),j)
        all(mask) && continue
        left=targets[.!c]
        right=targets[c]
        allequal(left) && allequal(right) &&
            push!(programs,(;column=j,absent=first(left),present=first(right)))
    end
    (;groups,programs)
end

function predict(programs,query)
    map(programs) do r
        c=value(query[r.column])
        c==unknown_truth ? nothing : c==proven ? r.present : r.absent
    end
end

# A compact, paired ledger. A hypothesis may be scored on either
# implication even after authorization of its converse has been revoked.
struct Rule
    goal::Int
    column::Int
    positive::Bool
    commands::UInt64
end

struct Family{A}
    commands::Vector{A}
    rules::Vector{Rule}
    schema::String
    width::Int
    complete::Bool
end

const StateCount=NTuple{4,Int}
function status(counts::StateCount)
    both,only_condition,only_effect,_=counts
    supported=both>0 ? :unrefuted : :untested
    (;necessary=only_effect>0 ? :refuted : supported,
      sufficient=only_condition>0 ? :refuted : supported)
end

function filter_family(family,keep)
    Family(copy(family.commands),family.rules[keep],family.schema,family.width,family.complete)
end

"""Generate candidate goals, signed tests and action subsets from a paid
prefix. Membership in a subset is an expression, never the comparison scope."""
function candidates(menu,columns,target;schema::String,limit)
    !isempty(schema) && !isempty(menu) && allunique(menu) && length(menu)<=63 && !isempty(target) &&
        all(x->x isa Int,target) && all(col->length(col)==length(target),columns) &&
        T.positive_integer(limit) || throw(ArgumentError("Invalid signed program domain"))
    usable=findall(col->any(v->value(v)==proven,col) && any(v->value(v)==disproven,col),columns)
    rules=Rule[]
    for goal in sort!(unique(target)), j in usable, positive in (false,true),
        subset in UInt64(1):((UInt64(1)<<length(menu))-UInt64(1))
        length(rules)<limit || return Family(collect(menu),rules,schema,length(columns),false)
        push!(rules,Rule(goal,j,positive,subset))
    end
    Family(collect(menu),rules,schema,length(columns),true)
end

function test_conditions(family,cmd,features)
    length(features)==family.width || throw(DimensionMismatch())
    index=findfirst(==(cmd),family.commands)
    isnothing(index) && throw(ArgumentError("Unbound action"))
    bit=UInt64(1)<<(index-1)
    vals=value.(features)
    [iszero(r.commands & bit) ? disproven : r.positive ? vals[r.column] :
        opposite(vals[r.column]) for r in family.rules]
end

# Pair the grid with its exact schema. The label order (including command
# coordinates) is part of the meaning of a bit in the condition program.
mutable struct Counts
    family::Family
    truth::Vector{StateCount}
    missing::Vector{NTuple{3,Int}}
    first_necessary::Vector{String}
    first_sufficient::Vector{String}
    seen::Set{String}
end
Counts(f::Family)=Counts(deepcopy(f),fill((0,0,0,0),length(f.rules)),fill((0,0,0),length(f.rules)),
                         fill("",length(f.rules)),fill("",length(f.rules)),Set{String}())

function observe!(log::Counts,family,values,actual,event::String)
    f=log.family
    family.commands==f.commands && family.width==f.width && family.schema==f.schema &&
        family.rules==f.rules && family.complete==f.complete && !isempty(event) && event ∉ log.seen && length(log.truth)==length(family.rules)==length(values) &&
        all(x->x isa Truth,values) && (isnothing(actual) || actual isa Int) ||
        throw(ArgumentError("Invalid directed payment"))
    push!(log.seen,event)
    for (i,r) in enumerate(family.rules)
        y=isnothing(actual) ? unknown_truth : value(actual==r.goal)
        c=values[i]
        if c==unknown_truth || y==unknown_truth
            j=c==y ? 3 : c==unknown_truth ? 1 : 2
            log.missing[i]=Base.setindex(log.missing[i],log.missing[i][j]+1,j)
            continue
        end
        verdict=directions(c,y)
        j=c==proven ? (y==proven ? 1 : 2) : y==proven ? 3 : 4
        if verdict.necessary==:refuted && isempty(log.first_necessary[i])
            log.first_necessary[i]=event
        elseif verdict.sufficient==:refuted && isempty(log.first_sufficient[i])
            log.first_sufficient[i]=event
        end
        log.truth[i]=Base.setindex(log.truth[i],log.truth[i][j]+1,j)
    end
    log
end

function retained(counts::Counts)
    findall(c->all(==(:unrefuted),status(c)),counts.truth)
end

function consensus(family,answers,goal)
    length(answers)==length(family.rules) || throw(DimensionMismatch())
    values=Truth[answers[i] for (i,r) in pairs(family.rules) if r.goal==goal]
    family.complete && !isempty(values) && allequal(values) ? first(values) : unknown_truth
end

end
