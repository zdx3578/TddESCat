"""Cross-context predictions from complete, ordered change groups.

Only pre-existing events and signed readers may contribute. A transfer is
a prediction at a fixed public binding, never an identity or control grant.
"""
module GeneratedObjects

using ..TddESCat: GeneratedReads, action_key, semantic_hash, receipt_query_boundary,
    register_consumer!, invalidate_dependents!, scoped_event_root

const G=GeneratedReads
const CURSOR="generated-objects/cursor"
const VERSION=1

# An ordered word includes every return to the starting colour. Keep the
# entire inverse image of each word before testing a single live member.
# Filter commands first and coalesce only equal words on the same sites.
function candidates(d,command)
    rows=NamedTuple[]
    grouped=Dict{Tuple{Int,Vector{Int}},Int}()
    matched=same=unrestored=eligible=0
    for (i,s) in pairs(d.samples)
        s.command==command || continue
        matched+=1
        isempty(s.words) && continue
        pieces=Dict{Int,Vector{Int}}()
        for (site,key) in s.words
            push!(get!(Vector{Int},pieces,key),site)
        end
        different=findfirst(p->G.ink(s.frame,p)!=G.ink(d.frame,p),1:length(d.frame))
        for (key,members) in sort!(collect(pieces);by=p->minimum(last(p)))
            length(members)>1 || continue
            if isnothing(different)
                same+=1
                continue
            end
            word=d.words[key]
            prior=first(word)[2]
            if !all(p->G.ink(d.frame,p)==prior,members)
                unrestored+=1
                continue
            end
            sort!(members)
            different ∉ members || error("Changed candidate precondition")
            eligible+=1
            j=get!(grouped,(key,members)) do
                push!(rows,(;members,word,sources=Int[],outside=NTuple{3,Int}[]))
                length(rows)
            end
            push!(rows[j].sources,i)
            push!(rows[j].outside,(different,G.ink(s.frame,different),G.ink(d.frame,different)))
        end
    end
    (;rows,counts=(;matched,same,unrestored,eligible))
end

# The independently recovered terminal projection gives each position at
# most one role. Zero denotes absence of a role, never a negative answer.
function assignment(read)
    roles=zeros(Int,prod(read.extent))
    for (k,r) in pairs(read.rows)
        isempty(r.sites) && error("Empty object role")
        for p in r.sites
            roles[p]==0 || error("Two terminal roles at the same member")
            roles[p]=k
        end
    end
    count(iszero,roles)==read.untouched || error("Lost terminal obligations")
    roles
end

# Indices point back into the original, independently checked minimal
# covers. A dispensable address is not promoted to a compulsory context.
function exterior(d,r,k,members)
    cuts=NTuple{5,Int}[]
    substitutes=0
    conditions=r.conditions
    isnothing(conditions) && return cuts,substitutes
    for (j,witness) in first(conditions.witnesses)
        lag,p,v=conditions.guards[j]
        lag==0 && p>0 && p ∉ members || continue
        forced=conditions.status=="factored" ? [j] in conditions.clauses :
            all(key->j in key,conditions.keys)
        if !forced || length(conditions.aliases[j])>1
            substitutes+=1
            continue
        end
        G.ink(d.frame,p)==v && G.ink(d.samples[witness].frame,p)!=v ||
            error("Unwitnessed external role")
        push!(cuts,(k,j,p,v,witness))
    end
    cuts,substitutes
end

function bind(d,read,roles,row)
    group=BitSet(row.members)
    links=sort!(unique!(roles[row.members]))
    bound=copy(row.sources)
    guards=NTuple{5,Int}[]
    aliases=0
    for k in links
        if k==0 || read.rows[k].status!="known" || read.rows[k].value!=last(row.word)[3]
            empty!(bound)
            break
        end
        role=read.rows[k]
        intersect!(bound,role.support)
        isempty(bound) && break
        cuts,n=exterior(d,role,k,group)
        append!(guards,cuts)
        aliases+=n
    end
    isempty(bound) && return (;row...,roles=links,bound,guards=NTuple{5,Int}[],aliases=0)
    (;row...,roles=links,bound,guards,aliases)
end

# Positive runs denote the union of observed change domains, so the
# protected complement includes untouched sites even on an empty frame.
function spans(sites)
    spans=G.Point[]
    for p in sites
        if !isempty(spans) && last(last(spans))+1==p
            spans[end]=(first(last(spans)),p)
        else
            push!(spans,(p,p))
        end
    end
    spans
end

function freeze(d,index,obs,before,read)
    G.verify_prefix(d,obs,before)
    read.before==before && read.reads==G.source_ids(d) && read.extent==size(d.frame) &&
        read.image==G.screen(d.frame) && G.legal(read.command) && first(read.command) in obs.available_actions &&
        isdisjoint(read.reads,index.invalid) || error("Invalid object question")
    (;counts,rows)=candidates(d,read.command)
    calls=NamedTuple[]
    domains=Vector{G.Point}[]
    if !isempty(rows)
        roles=assignment(read)
        bound=[bind(d,read,roles,row) for row in rows]
        unique_words=Dict{Int,G.Word}()
        conflict=BitSet()
        paths=String[]
        for q in bound
            if isempty(q.bound)
                push!(paths,"")
                continue
            end
            tests=sort!(unique!(G.Point[(g[3],g[4]) for g in q.guards]))
            path="generated-object/path/"*semantic_hash((read.anchor,read.command,q.members,q.word,tests))
            push!(paths,path)
            path in index.invalid && continue
            for p in q.members
                get!(unique_words,p,q.word)==q.word || push!(conflict,p)
            end
        end
        seen=Dict{Vector{G.Point},Int}()
        by_support=Dict{Vector{Int},Int}()
        for (q,path) in zip(bound,paths)
            if isempty(q.bound) || path ∉ index.invalid && !isdisjoint(q.members,conflict)
                reason=isempty(q.bound) ? "unbound" : "ambiguous"
                push!(calls,(;q...,status=reason))
                continue
            end
            # Use the same actual occurrence for *every* role. Do not
            # construct a fictitious common source from pairwise matches.
            domain=get!(by_support,q.bound) do
                open=BitSet()
                for i in q.bound
                    union!(open,keys(d.samples[i].words))
                end
                mask=spans(open)
                get!(seen,mask) do
                    push!(domains,mask)
                    length(domains)
                end
            end
            hold="generated-object/hold/"*semantic_hash((path,domains[domain]))
            status=path in index.invalid ? "withdrawn" : "issued"
            preserve=hold ∉ index.invalid && domains[domain]!=[(1,length(d.frame))]
            push!(calls,(;q...,status,path,hold,preserve,domain))
        end
    end
    base=(;version=VERSION,before,read.command,source=read.seal,counts,calls,domains,
        identity=false,control=false)
    (;base...,seal=semantic_hash(base))
end

function permissions(d,index,obs,before,read,plan)
    freeze(d,index,obs,before,read)==plan || error("Changed cross-context obligation")
    true
end

# Endpoint answers, path agreement, and the protected exterior are three
# different questions. Missing phases cannot be filled by the endpoint.
function terminal(read,roles,row,after)
    missing=correct=0
    wrong=Int[]
    pair=nothing
    exchange=nothing
    for p in row.members
        k=roles[p]
        if k==0 || read.rows[k].status!="known"
            missing+=1
            continue
        end
        expected=read.rows[k].value
        if G.ink(last(after.frames),p)!=expected
            push!(wrong,p)
        else
            correct+=1
            if isnothing(pair)
                pair=(p,expected)
            elseif isnothing(exchange) && last(pair)!=expected
                exchange=(first(pair),p)
            end
        end
    end
    status=!isempty(wrong) ? "refuted" : missing>0 ? "unknown" : "supported"
    (;status,correct,wrong,missing,exchange)
end

function words(before,after)
    changed=Dict{Int,G.Word}()
    prior=last(before.frames)
    for (t,frame) in pairs(after.frames)
        for i in eachindex(prior)
            a,b=Int(prior[i]),Int(frame[i])
            a==b && continue
            x,y=divrem(i-1,size(prior,1))
            p=G.site(size(prior,2),x,y)
            push!(get!(G.Word,changed,p),(t,a,b))
        end
        prior=frame
    end
    changed
end

function observed(row,changes,after)
    n=length(after.frames)
    short=n<last(row.word)[1]
    visible=short ? filter(x->first(x)<=n,row.word) : row.word
    wrong=Int[p for p in row.members if get(changes,p,())!=visible && !(isempty(visible) && !haskey(changes,p))]
    missing=short ? length(row.members)-length(wrong) : 0
    status=!isempty(wrong) ? "refuted" : short ? "unknown" : "supported"
    (;status,wrong,missing)
end

function protection(open,changes)
    # Only observed edges can violate preservation. Count a site once
    # even when it changed and returned in the same public response.
    changed=sort!(collect(keys(changes)))
    damage=Int[]
    i=1
    for p in changed
        while i<=length(open) && open[i][2]<p
            i+=1
        end
        (i>length(open) || p<open[i][1]) && push!(damage,p)
    end
    damage
end

# The pre-action binding and this receipt are mandatory. Distinct complete
# old occurrences form alternative proofs. Rejecting a transfer must not
# invalidate the old physical evidence or any other scoped consumer.
function charge!(index,plan,read,row,ref,key,status)
    id="generated-object/use/"*semantic_hash((plan.seal,key,ref))
    paths=[[read.reads[i],read.reads[i+1]] for i in row.bound]
    reads=String[key,plan.before,ref]
    for k in row.roles
        append!(reads,read.rows[k].causes)
    end
    isdisjoint(reads,index.invalid) && any(p->isdisjoint(p,index.invalid),paths) ||
        error("Missing object premise")
    origin=(;kind=:generated_object,key,source=plan.seal,event=ref,status,proof_paths=paths)
    register_consumer!(index,id,origin;reads)
    status=="refuted" && invalidate_dependents!(index,(key,))
    id
end

function settle!(index,before,after,event,read,plan)
    ref=event["event_id"]
    plan.version===VERSION && read.before==plan.before==event["before_ref"] &&
        read.command==plan.command==action_key(event["action"]) && after.action==event["action"] &&
        plan.source==read.seal && plan.seal==semantic_hash(Base.structdiff(plan,(;seal=nothing))) &&
        read.seal==semantic_hash(Base.structdiff(read,(;seal=nothing))) &&
        read.image==G.screen(last(before.frames)) && ref ∉ read.reads &&
        event["completion"]=="confirmed" || error("Unbound object settlement")
    root=scoped_event_root(event)
    digest=semantic_hash((root,plan.seal,after.guid,after.state,after.levels_completed,
        after.full_reset,[(size(f),G.screen(f)) for f in after.frames]))
    cursor=get(index.owners,CURSOR,nothing)
    if !isnothing(cursor)
        previous=cursor.origin
        if previous.event==ref
            previous.digest==digest || error("Changed object receipt")
            return previous.result
        end
        previous.sequence<event["sequence"] || error("Out-of-order object receipt")
    end
    boundary=receipt_query_boundary(before,after).history
    active=boundary==:continuous && ref ∉ index.invalid
    status=active ? "settled" : boundary==:continuous ? "withdrawn" : string(boundary)
    verdicts=NamedTuple[]
    if active && !isempty(plan.calls)
        roles=assignment(read)
        changes=words(before,after)
        damage=Dict{Int,Vector{Int}}()
        for row in plan.calls
            answer=terminal(read,roles,row,after)
            missing=count(p->!haskey(changes,p),row.members)
            outside=length(changes)-(length(row.members)-missing)
            process=preservation=nothing
            if row.status=="issued"
                match=observed(row,changes,after)
                path=charge!(index,plan,read,row,ref,row.path,match.status)
                process=(;match...,id=path)
            end
            if get(row,:preserve,false)
                violations=get!(damage,row.domain) do
                    protection(plan.domains[row.domain],changes)
                end
                outcome=isempty(violations) ? "supported" : "refuted"
                charged=charge!(index,plan,read,row,ref,row.hold,outcome)
                preservation=(;status=outcome,wrong=violations,id=charged)
            end
            push!(verdicts,(;terminal=answer,process,preservation,outside))
        end
    end
    result=(;event=ref,status,source=plan.seal,verdicts)
    register_consumer!(index,CURSOR,(;kind=:generated_object_cursor,event=ref,
        sequence=event["sequence"],digest,result))
    result
end

end # module GeneratedObjects
