# A secondary reader can only target unanswered terminal positions. An
# incompatible edit is never painted on a different input. Every answer
# comes from actual trials on this exact command, position set and prior.
const REBIND_RULE="terminal_unavailable/repeated_same_typed_input/changed/v1"
rebind_id(body)="generated-read/rebind/"*semantic_hash(body)

function rebind_frontier(masks,labels,matches,prior)
    length(matches)==length(labels)>=2 && allunique(matches) || error("Misaligned typed input")
    length(matches)==length(masks) || error("Incomplete measurement")
    absent(mode)=(;mode,value=nothing,keys=Vector{Int}[],support=Int[])
    # No alternative old guard is needed for the primary, unanimous arm.
    if allequal(labels)
        first(labels)==prior && return absent("unchanged")
        image=N.projection(ones(Int,length(labels)),N.labels(labels),ones(Int,length(labels)))
        image.classes==1 || error("Nonconstant terminal response")
        return (;mode="strict",value=first(labels),keys=Vector{Int}[],support=matches)
    end
    # Diagnostics only. Inclusion-maximal, not maximum-cardinality.
    # Process larger sets first to avoid enumerating guard subsets.
    distinct=sort!(unique(masks);by=length,rev=true)
    maximal=Vector{Int}[]
    for key in distinct
        any(m->issubset(key,m),maximal) || push!(maximal,key)
    end
    sort!(maximal)
    keep=findall(in(Set(maximal)),masks)
    image=N.projection(N.labels(masks[keep]),N.labels(labels[keep]),ones(Int,length(keep)))
    image.blocks==length(maximal) || error("Lost incomparable branch")
    image.conflicts==0 && allequal(labels[keep]) || return absent("conflict")
    v=labels[first(keep)]
    v==prior && return absent("unchanged")
    all(m->count(==(m),masks)>=2,maximal) || return absent("insufficient")
    (;mode="diagnostic",value=v,keys=maximal,support=matches[keep])
end

function rebind_row(d,c,block,r,indices,invalid,charge)
    r.status in ("unseen","inapplicable") && r.sites==block.sites && isnothing(r.value) &&
        r.id==required_id(block.sites,0,r.prior,nothing) && all(i->ink(d.frame,i)==r.prior,r.sites) ||
        error("Detached missing terminal request")
    isnothing(r.projection) || return "projected"
    r.id ∉ invalid && isdisjoint(invalid,r.causes) && isempty(get(r,:withdrawn,())) || return "withdrawn"
    isempty(indices) && return "no_command"
    # All members of this original nonempty edit history have the same
    # prior. Use one representative to prune, then verify every member.
    charge("prior_tests",length(indices))
    matches=Int[i for i in indices if ink(d.samples[i].frame,first(r.sites))==r.prior]
    isempty(matches) && return "no_prior"
    length(matches)==1 && return "singleton"
    labels=Int[]
    charge("outcomes",length(matches)*length(r.sites))
    for i in matches
        s=d.samples[i]
        next=i==length(d.samples) ? d.frame : d.samples[i+1].frame
        v=ink(next,first(r.sites))
        s.command==c && block.answers[i]==token(r.prior,v) &&
            all(k->ink(s.frame,k)==r.prior && ink(next,k)==v,r.sites) ||
            error("Mixed paid terminal group")
        push!(labels,v)
    end
    all(==(r.prior),labels) && return "unchanged"
    masks=Vector{Int}[]
    if allequal(labels)
        masks=fill(Int[],length(labels))
    else
        for i in matches
            mask=Int[]
            for (j,g) in pairs(r.path)
                charge("guard_tests",1)
                measured=read_at(d,i,get_port(g))
                measured==OMIT && return "unmeasured"
                measured==last(g) && push!(mask,j)
            end
            push!(masks,mask)
        end
    end
    result=rebind_frontier(masks,labels,matches,r.prior)
    isnothing(result.value) && return result.mode
    (;q,created,withdrawn)=rebound_query(d,c,block,invalid)
    expected=q.status=="known" && q.value!=0 && q.value÷256!=r.prior ? "inapplicable" : q.status
    expected==r.status && q.path==r.path && q.active==r.support && created.ids==r.causes &&
        isempty(withdrawn) && isnothing(study(d,c,block)) || error("Changed old caller or existing projection")
    program=semantic_hash((REBIND_RULE,result.mode,c,r.sites,r.prior,result.value,
        [r.path[key] for key in result.keys]))
    program in invalid && return "retired"
    (;caller=r.id,r.status,r.sites,r.prior,r.causes,r.path,matches,result...,program)
end

# The original plan must already have passed its issuer's permissions or
# have been authenticated against the immutable original receipt archive.
function rebind_terminal(d,plan,invalid)
    plan.before==d.before && plan.anchor==d.anchor && plan.extent==size(d.frame) &&
        plan.image==screen(d.frame) && legal(plan.command) && plan.reads==source_ids(d) &&
        isdisjoint(invalid,plan.reads) || error("Stale terminal scope")
    counts=Dict{String,Int}()
    charge(k,n)=(counts[k]=get(counts,k,0)+n)
    rows=NamedTuple[]
    eligible=filter(r->r.status in ("unseen","inapplicable"),plan.rows)
    if !isempty(eligible)
        indices=findall(s->s.command==plan.command,d.samples)
        charge("command_tests",length(d.samples))
        blocks=Dict(first(b.sites)=>b for b in d.groups)
        for r in eligible
            block=get(blocks,first(r.sites),nothing)
            !isnothing(block) || error("Substituted position group")
            answer=rebind_row(d,plan.command,block,r,indices,invalid,charge)
            mode=answer isa String ? answer : answer.mode
            charge(r.status*"."*mode,1)
            answer isa String || push!(rows,answer)
        end
    end
    allunique(r.caller for r in rows) || error("Duplicated terminal claim")
    reads=isempty(rows) ? String[] : plan.reads
    body=(;version=1,control=false,source=plan.seal,plan.before,plan.command,plan.extent,reads,counts,rows)
    id=rebind_id(body)
    id ∉ invalid || error("Retired terminal binding")
    (;body...,id)
end

function close_rebindings!(index,claim,frame,ref)
    active=!isnothing(frame) && ref ∉ index.invalid
    claim.version==1 && !claim.control && ref!=claim.before && ref ∉ claim.reads &&
        claim.id ∉ index.invalid && isdisjoint(index.invalid,claim.reads) &&
        (isnothing(frame) || size(frame)==claim.extent) &&
        claim.id==rebind_id(Base.structdiff(claim,(;id=nothing))) || error("Changed or late terminal claim")
    uses=NamedTuple[]
    reads=String[claim.reads;ref]
    for row in claim.rows
        refs=[row.caller;row.program;row.causes]
        isdisjoint(index.invalid,refs) && row.mode in ("strict","diagnostic") &&
            row.value!=row.prior && length(row.support)>=2 && allunique(row.support) &&
            issubset(row.support,row.matches) || error("Unqualified terminal reply")
        actual=active ? Int[ink(frame,k) for k in row.sites] : nothing
        status=!active ? "unknown" : all(==(row.value),actual) ? "supported" : "refuted"
        push!(uses,(;row.caller,row.program,status,actual))
        append!(reads,refs)
    end
    result=(;id=claim.id,event=ref,uses)
    existing=get(index.owners,claim.id,nothing)
    if !isnothing(existing)
        existing.origin.result==result || error("Changed rebinding receipt")
    elseif active && !isempty(uses)
        register_consumer!(index,claim.id,(;kind=:terminal_rebinding,source=ref,control=false,result);reads)
    end
    result
end
