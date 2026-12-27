# A response belongs to a concrete prefix, command and original member.
# Codes 1, 0, -1, -2 mean observed hold, untested, unavailable and mixed.
# Positive outcome codes are local to one projection and one evidence log.
const ResponseCell=NTuple{3,Int}
const ResponsePurposes=(:endpoint,:participation,:process)

function response_diagram(worker,n,m,overrides;
        rows=ones(Int,n),cols=ones(Int,m),premises=collect(1:m),base=1,edges=ResponseCell[])
    n>0 && m>0 && length(rows)==n && length(cols)==length(premises)==m &&
        all(>(0),rows) && all(>(0),cols) && all(>(0),premises) && base in (-1,0,1) ||
        throw(ArgumentError("invalid observation scope"))
    cells=Dict{Address,Int}()
    counts=zeros(Int,4)
    counts[base+3]=n*m-length(overrides)
    for (i,j,v) in overrides
        1<=i<=n && 1<=j<=m && v>=-2 && v!=base && !haskey(cells,(i,j)) ||
            throw(ArgumentError("duplicate or unaligned observation"))
        cells[(i,j)]=v
        counts[min(v,1)+3]+=1
    end
    for (a,b,t) in edges
        all(x->-m<=x<=n && x!=0,(a,b)) && t>0 || throw(ArgumentError("invalid relation"))
    end
    request=IOBuffer()
    println(request,n)
    println(request,m,' ',base,' ',length(overrides),' ',length(edges))
    for values in (rows,cols,premises)
        println(request,join(values,' '))
    end
    for triples in (overrides,edges)
        isempty(triples) || println(request,join(Iterators.flatten(triples),' '))
    end
    sent=action_payload_bytes("incidence",request)
    fields=action_exchange(worker,request,"incidence")
    length(fields)>=11 || error("truncated incidence image")
    l,r,rounds,visits,known,untested,hidden,mixed,splits,blocks,disputes=fields[1:11]
    1<=l<=n && 1<=r<=m && 0<=rounds<=n+m && 0<=visits<=rounds*(n+m) &&
        counts==[mixed,hidden,untested,known] && splits==l+r-length(unique(rows))-length(unique(cols)) &&
        0<=blocks<=length(overrides) && 0<=disputes<=n*m && splits>=0 &&
        length(fields)==11+n+m+5splits+4blocks+3disputes || error("invalid incidence ledger")
    left=fields[12:11+n]; right=fields[12+n:11+n+m]
    for (classes,roles,count) in ((left,rows,l),(right,cols,r))
        classes==quotient_codes(classes) && maximum(classes)==count ||
            error("noncanonical incidence classes")
        owner=zeros(Int,count)
        for (k,role) in zip(classes,roles)
            owner[k] in (0,role) || error("role lost in incidence projection")
            owner[k]=role
        end
    end
    at=12+n+m
    witnesses=NTuple{5,Int}[]
    for _ in 1:splits
        pair=ntuple(k->fields[at+k-1],5)
        at+=5
        side,reason,i,j,q=pair
        labels=side==1 ? left : right
        side in (-1,1) && 1<=i<=length(labels) && 1<=j<=length(labels) &&
            labels[i]!=labels[j] || error("invalid response split")
        if reason in (1,2)
            1<=q<=(side==1 ? m : n) || error("missing response witness")
            a,b=(get(cells,side==1 ? (k,q) : (q,k),base) for k in (i,j))
            a!=b && (reason==1)==(min(a,b)>0) || error("invalid response witness")
        else
            (reason==3 && q==0 || reason==4 && 1<=q<=rounds && !isempty(edges)) ||
                error("unproved relation")
        end
        push!(witnesses,pair)
    end
    # Recompute non-default fibres and areas on the concrete inputs.
    sizes(labels,count)=begin
        result=zeros(Int,count)
        for i in labels
            result[i]+=1
        end
        result
    end
    ls=sizes(left,l); rs=sizes(right,r)
    rectangles=Dict{Address,Int}()
    area=0
    for _ in 1:blocks
        a,b,v,weight=fields[at:at+3]
        at+=4
        1<=a<=l && 1<=b<=r && weight==ls[a]*rs[b] && v!=base &&
            !haskey(rectangles,(a,b)) || error("incomplete response rectangle")
        rectangles[(a,b)]=v
        area+=weight
    end
    area==length(overrides) && all(get(rectangles,(left[i],right[j]),base)==v
        for (i,j,v) in overrides) || error("response reconstruction mismatch")
    conflicts=ResponseCell[]
    for _ in 1:disputes
        i,j,k=fields[at:at+2]
        at+=3
        a=get(cells,(i,j),base); b=get(cells,(i,k),base)
        1<=i<=n && 1<=j<=m && 1<=k<=m && premises[j]==premises[k] && min(a,b)>0 && a!=b ||
            error("spurious conflict")
        push!(conflicts,(i,j,k))
    end
    (;left,right,witnesses,rectangles,base,conflicts,known,untested,hidden,mixed,rounds,visits,sent)
end

response_at(view,i,j)=get(view.rectangles,(view.left[i],view.right[j]),view.base)

struct ResponseReceipt
    change::Change
    prior::Matrix{UInt8}
    menu::Vector{Int}
    net::Dict{Address,Int}
    phase::Dict{Address,Int}
    restored::Set{Address}
    dependencies::Vector{String}
end

mutable struct MemberPartition
    owner::Dict{Address,Int}
    groups::Vector{Set{Address}}
    witnesses::Vector{Tuple{Address,Address,String}}
end
MemberPartition()=MemberPartition(Dict(),Set{Address}[],Tuple{Address,Address,String}[])

const RolePattern=Vector{NTuple{3,Int}}
struct RoleExample
    id::Int
    origin::Address
    command::Command
    previous::Int
    answer::Vector{Int}
end

const BoundRole=Tuple{RolePattern,Address}

struct MemberProjection
    through::Int
    tests::Int
    examples::Vector{RoleExample}
end

mutable struct ProjectionWork
    scopes::Dict{BoundRole,MemberProjection}
    translations::Dict{BoundRole,Vector{RoleExample}}
    expected::Union{Nothing,BoundRole}
    queries::Int
    executed::Int
    prior_tests::Int
    tested::Int
end
ProjectionWork()=ProjectionWork(Dict(),Dict(),nothing,0,0,0,0)

mutable struct ResponseIndex
    records::Vector{ResponseReceipt}
    by_event::Dict{String,Int}
    phases::Dict{Tuple,Int}
    ports::Dict{Symbol,MemberPartition}
    roots::Dict{String,Vector{Int}}
    positions::Dict{Address,Vector{Int}}
    counters::Dict{Symbol,Int}
    work::ProjectionWork
end
ResponseIndex()=ResponseIndex(ResponseReceipt[],Dict(),Dict(),
    Dict(p=>MemberPartition() for p in ResponsePurposes),Dict(),Dict(),Dict(),ProjectionWork())

function count_response!(index,k,n=1)
    index.counters[k]=get(index.counters,k,0)+n
end

function response_record(index,change,frame,menu,dependencies)
    change.extent==size(frame) && 1<=change.command[1]<=6 && !isempty(change.windows) &&
        (isempty(menu) || change.command[1] in menu) || error("incomparable response receipt")
    haskey(index.by_event,change.event) && error("duplicate response receipt")
    net=Dict{Address,Int}()
    paths=Dict{Address,Vector{ResponseCell}}()
    for (i,window) in pairs(change.windows)
        for (x,y,old,value) in window
            site=(x,y)
            path=get!(Vector{ResponseCell},paths,site)
            source=isempty(path) ? Int(frame[y+1,x+1]) : last(path)[3]
            source==old && old!=value && 0<=value<=255 &&
                (isempty(path) || last(path)[1]<i) || error("broken phase correspondence")
            push!(path,(i,old,value))
        end
    end
    phase=Dict{Address,Int}()
    restored=Set{Address}()
    for site in sort!(collect(keys(paths)))
        path=paths[site]
        word=(length(change.windows),Tuple(path))
        phase[site]=get!(index.phases,word,2+length(index.phases))
        old=first(path)[2]; value=last(path)[3]
        if old==value
            push!(restored,site)
        else
            net[site]=2+256old+value
        end
    end
    length(net)==length(change.endpoint) && all(get(net,(x,y),1)==2+256old+value
        for (x,y,old,value) in change.endpoint) || error("endpoint and phase disagree")
    ResponseReceipt(change,copy(frame),collect(Int,menu),net,phase,restored,
        sort!(unique!(String[change.before,change.event,dependencies...])))
end

function response_value(record,site,purpose)
    purpose===:endpoint && return get(record.net,site,1)
    purpose===:participation && return 1+Int(haskey(record.phase,site))
    purpose===:process && return get(record.phase,site,1)
    throw(ArgumentError("unknown response purpose"))
end

# A restored site participated. Only the endpoint projection may forget
# intermediate movement. Insertion and withdrawal must touch the same sites.
response_sources(record,purpose)=purpose===:endpoint ? record.net : record.phase

# A new observation can only split a previous block. Collect the touched
# roles, keeping one original member per letter and its entire preimage.
# An unaffected class never enters the request. Missing sites represent
# visible *screen* holds only, with no claim of persistent object identity.
function refine_response!(worker,index,record)
    roles=Int[]
    overrides=ResponseCell[]
    touched=NamedTuple[]
    for purpose in ResponsePurposes
        partition=index.ports[purpose]
        sources=response_sources(record,purpose)
        by_role=Dict{Int,Dict{Int,Vector{Address}}}()
        for site in keys(sources)
            k=get(partition.owner,site,0)
            letters=get!(Dict{Int,Vector{Address}},by_role,k)
            value=response_value(record,site,purpose)
            push!(get!(Vector{Address},letters,value),site)
        end
        for k in sort!(collect(keys(by_role)))
            letters=by_role[k]
            count=sum(length,values(letters))
            unmodified=k>0 && count<length(partition.groups[k])
            # No distinction is created by a uniform change on an entire block.
            !unmodified && length(letters)==1 && k>0 && continue
            ids=sort!(collect(keys(letters)))
            for sites in values(letters)
                sort!(sites)
            end
            if unmodified
                retained=minimum(s for s in partition.groups[k] if !haskey(sources,s))
                letters[1]=[retained]
                pushfirst!(ids,1)
            end
            start=length(roles)
            for value in ids
                push!(roles,length(touched)+1)
                value==1 || push!(overrides,(length(roles),1,value))
            end
            push!(touched,(;purpose,k,letters,ids,start,unmodified))
            count_response!(index,:affected,count)
        end
    end
    isempty(touched) && return
    proof=response_diagram(worker,length(roles),1,overrides;rows=roles)
    count_response!(index,:projections)
    count_response!(index,:letters,length(roles))
    count_response!(index,:sent,proof.sent)
    for item in touched
        p=index.ports[item.purpose]
        selected=proof.left[item.start+1:item.start+length(item.ids)]
        allunique(selected) || error("different observed effects merged")
        firstsite=first(item.letters[first(item.ids)])
        for (i,value) in pairs(item.ids)
            sites=item.letters[value]
            if i==1 && item.k>0
                if !item.unmodified
                    p.groups[item.k]=Set(sites)
                end
                continue
            end
            if i>1
                item.unmodified && setdiff!(p.groups[item.k],sites)
                push!(p.witnesses,(firstsite,first(sites),record.change.event))
            end
            push!(p.groups,Set(sites))
            for site in sites
                p.owner[site]=length(p.groups)
            end
        end
    end
end

function register_response!(worker,index,change,frame;menu=Int[],dependencies=String[])
    record=response_record(index,change,frame,menu,dependencies)
    refine_response!(worker,index,record)
    index_response!(index,record)
end

function index_response!(index,record)
    change=record.change
    push!(index.records,record)
    k=length(index.records)
    index.by_event[change.event]=k
    for root in record.dependencies
        push!(get!(Vector{Int},index.roots,root),k)
    end
    for site in keys(record.phase)
        push!(get!(Vector{Int},index.positions,site),k)
    end
    count_response!(index,:observations)
    length(change.windows)>1 && count_response!(index,:multi_window)
    count_response!(index,:phase_sites,length(record.phase))
    count_response!(index,:net_sites,length(record.net))
    count_response!(index,:restored,length(record.restored))
    record
end

# A finite scope is explicitly rebound at query time. No row is a claim
# about the world outside its visibility mask. A masked column cannot
# support confirmation, including a zero-write target.
function response_scope(worker,index,sites,ids,purpose;
        mask=Dict{Address,Int}(),edges=ResponseCell[],roles=ones(Int,length(sites)))
    !isempty(sites) && allunique(sites) && !isempty(ids) && allunique(ids) ||
        throw(ArgumentError("empty or repeated binding"))
    overrides=ResponseCell[]
    bysite=Dict(site=>i for (i,site) in pairs(sites))
    byevent=Dict(id=>j for (j,id) in pairs(ids))
    for (i,site) in pairs(sites)
        for id in get(index.positions,site,Int[])
            j=get(byevent,id,0)
            (j==0 || haskey(mask,(i,j))) && continue
            value=response_value(index.records[id],site,purpose)
            value!=1 && push!(overrides,(i,j,value))
        end
    end
    for ((i,j),value) in mask
        value in (-2,-1,0) || throw(ArgumentError("a mask cannot supply an answer"))
        push!(overrides,(i,j,value))
    end
    records=index.records[ids]
    all(r->r.change.extent==first(records).change.extent,records) &&
        all(p->checkbounds(Bool,first(records).prior,p[2]+1,p[1]+1),keys(bysite)) ||
        throw(ArgumentError("out of scope binding"))
    premises=quotient_codes([(r.prior,r.change.command,r.menu) for r in records])
    response_diagram(worker,length(sites),length(ids),overrides;rows=roles,premises,edges)
end

# Restrict a settled domain after withdrawal. Before removal every old
# block was uniform at all retained positions, so no old block can split.
# Only a block changing on a retired column can acquire a new equal; use
# the first retained non-hold to find possible collision partners.
function restricted_responses(worker,index,keep)
    issorted(keep) && allunique(keep) && all(i->checkbounds(Bool,index.records,i),keep) ||
        throw(ArgumentError("not an ordered restriction"))
    retired=setdiff(eachindex(index.records),keep)
    isempty(retired) && return index
    out=ResponseIndex()
    isempty(keep) && return out
    out.phases=copy(index.phases)
    for id in keep
        index_response!(out,index.records[id])
    end
    function first_observed(site,purpose)
        for t in get(out.positions,site,Int[])
            v=response_value(out.records[t],site,purpose)
            v>1 && return (t,v)
        end
        (0,0)
    end
    for purpose in ResponsePurposes
        old=index.ports[purpose]
        partition=out.ports[purpose]
        affected=BitSet()
        for id in retired
            record=index.records[id]
            for site in keys(response_sources(record,purpose))
                push!(affected,old.owner[site])
            end
        end
        if isempty(affected)
            partition.groups=copy.(old.groups)
        else
            reps=minimum.(old.groups)
            starts=[first_observed(s,purpose) for s in reps]
            need=Set(starts[i] for i in affected if starts[i]!=(0,0))
            jobs=Dict{Address,Vector{Int}}()
            for (i,first) in pairs(starts)
                first==(0,0) && continue
                if first in need
                    push!(get!(Vector{Int},jobs,first),i)
                else
                    push!(partition.groups,copy(old.groups[i]))
                end
            end
            for key in sort!(collect(keys(jobs)))
                ids=jobs[key]
                length(ids)==1 && (push!(partition.groups,copy(old.groups[only(ids)]));continue)
                proof=response_scope(worker,out,reps[ids],collect(eachindex(out.records)),purpose)
                count_response!(out,:rechecked_blocks,length(ids))
                for group in 1:maximum(proof.left)
                    members=Set{Address}()
                    for i in findall(==(group),proof.left)
                        union!(members,old.groups[ids[i]])
                    end
                    push!(partition.groups,members)
                end
            end
        end
        sort!(partition.groups;by=minimum)
        for (i,group) in pairs(partition.groups), site in group
            partition.owner[site]=i
        end
        for (a,b,event) in old.witnesses
            haskey(out.by_event,event) && haskey(partition.owner,a) && haskey(partition.owner,b) &&
                partition.owner[a]!=partition.owner[b] && push!(partition.witnesses,(a,b,event))
        end
    end
    count_response!(out,:retired,length(retired))
    out
end

function withdraw_response_roots(worker,index,roots)
    retired=BitSet()
    for root in roots
        union!(retired,get(index.roots,root,Int[]))
    end
    restricted_responses(worker,index,setdiff(eachindex(index.records),retired))
end
