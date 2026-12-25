# Sparse claims carry a reference and explicit scope. Coordinates on the wire
# are zero based. The values of an unknown site in a backing matrix are inert.
struct PhaseClaim
    index::Int
    reference::Symbol
    mode::Symbol
    changes::Vector{Edit}
    retained::Vector{Address}
    conflicts::Vector{Address}
end
function phase_claim(index,reference,mode;changes=Edit[],retained=Address[],conflicts=Address[])
    PhaseClaim(index,reference,mode,changes,retained,conflicts)
end
end_claim(index)=phase_claim(index,:sequence,:end)

struct PhaseImage
    pixels::PublicImage
    known::BitMatrix
    conflict::BitMatrix
end
PhaseImage(initial::PublicImage)=PhaseImage(initial,trues(size(initial)),falses(size(initial)))

function full_phase(index,reference,changes)
    phase_claim(index,reference,isempty(changes) ? :hold : :complete;changes)
end

function order_claims(windows)
    claims=PhaseClaim[full_phase(k,:adjacent,rows) for (k,rows) in pairs(windows)]
    push!(claims,end_claim(length(windows)+1))
end

function phase_site(image,seen,at)
    x,y=at
    checkbounds(Bool,image.pixels,y+1,x+1) || error("phase address outside public domain")
    at in seen && error("repeated phase address")
    push!(seen,at)
    CartesianIndex(y+1,x+1)
end

function apply_phase(base::PhaseImage,claim::PhaseClaim)
    mode=claim.mode
    mode in (:hold,:complete,:partial,:unknown) || error("unknown phase mode")
    mode==:partial || (isempty(claim.retained) && isempty(claim.conflicts)) ||
        error("explicit domains require partial scope")
    mode in (:complete,:partial) || isempty(claim.changes) || error("write in a silent phase")
    mode==:complete && isempty(claim.changes) && error("empty change list needs hold or unknown")
    mode==:partial && isempty(claim.changes) && isempty(claim.retained) &&
        isempty(claim.conflicts) && error("empty partial claim")
    size(base.pixels)==size(base.known)==size(base.conflict) &&
        !any(base.known .& base.conflict) || error("ill-formed phase image")
    partial=mode in (:partial,:unknown)
    pixels=partial ? zeros(UInt8,size(base.pixels)) : copy(base.pixels)
    known=partial ? falses(size(pixels)) : copy(base.known)
    conflict=partial ? falses(size(pixels)) : copy(base.conflict)
    seen=Set{Address}()
    for at in claim.conflicts
        conflict[phase_site(base,seen,at)]=true
    end
    for at in claim.retained
        i=phase_site(base,seen,at)
        known[i]=base.known[i]
        conflict[i]=base.conflict[i]
        known[i] && (pixels[i]=base.pixels[i])
    end
    for (x,y,b,a) in claim.changes
        i=phase_site(base,seen,(x,y))
        base.known[i] && base.pixels[i]==b && b!=a && 0<=a<=255 ||
            error("unverified prior or invalid phase value")
        pixels[i]=a
        known[i]=true
    end
    PhaseImage(pixels,known,conflict)
end

# A view only claims a transition when BOTH sides are known. A later
# cumulative reading can recover a site without pretending to know its past.
function phase_view(index,reference,base::PhaseImage,result::PhaseImage)
    reference in (:adjacent,:cumulative,:endpoint) || error("unknown view")
    size(base.pixels)==size(result.pixels) || error("changed phase extent")
    known=base.known .& result.known
    conflict=base.conflict .| result.conflict
    rows=Edit[]
    for i in CartesianIndices(known)
        known[i] || continue
        b,a=base.pixels[i],result.pixels[i]
        b==a || push!(rows,(i[2]-1,i[1]-1,Int(b),Int(a)))
    end
    (;index,reference,changes=rows,known,conflict,retained=count(known)-length(rows))
end

function walk_claims(initial::PublicImage,claims;visit=(k,prior,result)->nothing)
    anchor=previous=PhaseImage(initial)
    n=0
    stopped=false
    for c in claims
        !stopped && c.index==n+1 || error("missing phase or output after termination")
        if c.mode==:end
            n>0 && c.reference==:sequence && isempty(c.changes) && isempty(c.conflicts) &&
                isempty(c.retained) || error("invalid termination")
            stopped=true
            continue
        end
        base=c.reference==:adjacent ? previous : c.reference==:cumulative ? anchor :
            error("a net effect cannot stand for a window")
        after=apply_phase(base,c)
        n+=1
        visit(n,previous,after)
        previous=after
    end
    endpoint=stopped ? phase_view(n,:endpoint,anchor,previous) : nothing
    (;emitted=n,duration=stopped ? n : nothing,endpoint)
end

function process_views(initial,claims)
    anchor=PhaseImage(initial)
    images=PhaseImage[]
    adjacent=NamedTuple[]
    cumulative=NamedTuple[]
    function collect_views(k,before,after)
        push!(images,after)
        push!(adjacent,phase_view(k,:adjacent,before,after))
        push!(cumulative,phase_view(k,:cumulative,anchor,after))
    end
    summary=walk_claims(initial,claims;visit=collect_views)
    (;summary...,images,adjacent,cumulative)
end

function verify_public_views(pattern::ActionFrameDiff,frames)
    # Resets and changes of domain have their own observed image anchors.
    length(pattern.windows)==length(frames)>0 || error("dropped public image")
    replay(pattern;visit=(k,image)->image==frames[k] || error("incorrect public replay"))
    pattern.boundary==:continuous || return nothing
    result=process_views(pattern.initial,order_claims(pattern.windows))
    result.endpoint.changes==pattern.endpoint || error("changed final projection")
    restored=PhaseClaim[full_phase(q.index,q.reference,q.changes) for q in result.cumulative]
    push!(restored,end_claim(length(restored)+1))
    function verify(k,previous,current)
        all(current.known) && current.pixels==frames[k] || error("cumulative reference mismatch")
        phase_view(k,:adjacent,previous,current).changes==pattern.windows[k] ||
            error("adjacent reference mismatch")
    end
    check=walk_claims(pattern.initial,restored;visit=verify)
    check.duration==length(frames) || error("wrong final duration")
    result
end
