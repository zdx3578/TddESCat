# Predict a complete ordered response only for the command actually issued.
# Mere identity in the endpoint quotient cannot stand for an observed path.
# References to members are one-based row-major sites, just as in Sample.
function phase_support(c,samples,members)
    indices=Int[]
    kind="product"
    for axis in (2,3)
        hit=findfirst(i->samples[i].command[axis]==c[axis],members)
        if !isnothing(hit)
            push!(indices,members[hit])
        else
            kind="interval"
            for cmp in (<,>)
                j=findfirst(i->cmp(samples[i].command[axis],c[axis]),members)
                isnothing(j) && return nothing
                push!(indices,members[j])
            end
        end
    end
    (;kind,proof=String[samples[i].event for i in sort!(unique(indices))])
end

# Preserve existing partial predictions even in the presence of a new,
# incompatible whole trajectory. One witness per old prediction suffices.
function phase_comparison(frame,rows,phases,n,words)
    width=size(frame,2)
    changes=Dict(words)
    covered=Set{Point}()
    conflicts=NamedTuple[]
    function compare(id,k,value,sites)
        recorded=false
        for p in sites
            colour=ink(frame,p)
            if haskey(changes,p)
                for (when,_,v) in changes[p]
                    when>k && break
                    colour=v
                    when==k && push!(covered,(p,k))
                end
            end
            expected=k>n ? nothing : colour
            if !recorded && expected!=value
                push!(conflicts,(;id,phase=k,site=p,legacy=value,expected))
                recorded=true
            end
        end
    end
    for r in rows
        r.status=="known" && compare(r.id,n,r.value,r.sites)
    end
    for r in phases
        compare(r.id,r.phase,r.value,(site(width,x,y) for (x,y) in r.members))
    end
    (;added=sum(x->length(last(x)),words)-length(covered),conflicts)
end

phase_id(before,c,extent,image,claim)="generated-read/phase/"*semantic_hash((before,c,extent,image,claim))

function phase_region(d,plan,invalid)
    c=plan.command
    first(c)==6 && length(d.samples)>=2 && checkbounds(Bool,d.frame,c[3]+1,c[2]+1) || return nothing
    samples=Sample[]
    for s in d.samples
        first(s.command)==first(c) && s.frame==d.frame || continue
        s.command==c && return nothing
        push!(samples,s)
    end
    # Reject new addresses outside every verified bracket before invoking
    # CAP. Never expand addresses in an unobserved Cartesian product.
    length(samples)>=2 && any(s->s.phases>1 && !isempty(s.words),samples) &&
        !isnothing(phase_support(c,samples,eachindex(samples))) || return nothing
    key=N.labels([(s.phases,s.words) for s in samples])
    labels=if !isnothing(N.CHANNEL[])
        N.projection(N.labels([s.writes for s in samples]),key,ones(Int,length(samples))).representative
    else
        isnothing(LIVE_AUTHORITY[]) || error("Live ordered projection lost its CAP worker")
        key
    end
    options=NamedTuple[]
    for label in unique(labels)
        members=findall(==(label),labels)
        s=samples[first(members)]
        s.phases>1 && !isempty(s.words) && length(members)>=2 || continue
        support=phase_support(c,samples,members)
        isnothing(support) && continue
        x1,x2=extrema(i->samples[i].command[2],members)
        y1,y2=extrema(i->samples[i].command[3],members)
        # A different inclusion, even an empty or a single-frame answer,
        # prevents the proposed rectangle from explaining this history.
        any(i->labels[i]!=label && x1<=samples[i].command[2]<=x2 &&
            y1<=samples[i].command[3]<=y2,eachindex(samples)) && continue
        words=[(p,copy(d.words[s.words[p]])) for p in sort!(collect(keys(s.words)))]
        contrast=phase_comparison(d.frame,plan.rows,plan.phases,s.phases,words)
        push!(options,(;support...,bounds=(x1,y1,x2,y2),s.phases,words,contrast...))
    end
    isempty(options) && return nothing
    status=length(options)==1 && isempty(only(options).conflicts) ? "issued" : "disputed"
    claim=(;version=1,options,status,control=false)
    id=phase_id(plan.before,c,plan.extent,plan.image,claim)
    id in invalid ? nothing : (;claim...,id)
end

function phase_permissions(plan,invalid)
    r=plan.region
    r.version==1 && !r.control && !isempty(r.options) && r.id ∉ invalid &&
        all(o->length(o.proof)>=2 && allunique(o.proof) && issubset(o.proof,plan.reads),r.options) &&
        r.id==phase_id(plan.before,plan.command,plan.extent,plan.image,Base.structdiff(r,(;id=nothing)))
end

# A missing trailing identity frame is still a failed prediction. Site 0
# records a frame-count discrepancy, never a fabricated changed position.
function phase_difference(option,actual,n)
    expected=Dict(option.words)
    limit=min(n,option.phases)
    mismatch=n==option.phases ? nothing : (;phase=limit+1,site=0,expected=option.phases,actual=n)
    for p in sort!(collect(union(keys(expected),keys(actual))))
        left=get(expected,p,())
        right=get(actual,p,())
        left==right && continue
        for i in 1:max(length(left),length(right))
            a=i<=length(left) ? left[i] : nothing
            b=i<=length(right) ? right[i] : nothing
            a==b && continue
            phase=min(isnothing(a) ? limit+1 : a[1],isnothing(b) ? limit+1 : b[1])
            phase<=limit && (isnothing(mismatch) || phase<mismatch.phase) || break
            prior=isnothing(a) ? b[2] : a[2]
            u=!isnothing(a) && a[1]==phase ? a[3] : prior
            v=!isnothing(b) && b[1]==phase ? b[3] : prior
            mismatch=(;phase,site=p,expected=u,actual=v)
            break
        end
    end
    mismatch
end

function phase_settlement!(index,plan,delta,ref)
    r=plan.region
    outcomes=NamedTuple[]
    isnothing(delta) && return (;r.id,status="unknown",outcomes)
    actual=changes(delta).words
    for option in r.options
        mismatch=phase_difference(option,actual,length(delta.windows))
        push!(outcomes,(;complete=isnothing(mismatch),mismatch))
    end
    status=r.status=="disputed" ? "disputed" : only(outcomes).complete ? "supported" : "refuted"
    origin=(;kind=:generated_phase_read,plan.before,plan.command,source=ref,seal=plan.seal,
        status,qualified=status=="supported",control=false)
    register_consumer!(index,r.id,origin;reads=union(plan.reads,[ref]))
    (;r.id,status,outcomes)
end
