# A missing image may already be the domain of another, uniquely
# determined map. Invert only a bijection on the measured support.
# Compare (row, port) pairs, so a single extra effect on an earlier
# *empty* row is a counterexample as well.
function complete_reciprocals!(d,g,fits,budget,endpoint)
    parents=Dict((p.value,p.prior)=>p for p in fits if p.status=="defined" &&
        p.context.state=="consistent" && !hasproperty(p.context,:timing))
    isempty(parents) && return true
    height,width=size(d.frame)
    for (slot,f) in pairs(fits)
        pair=(f.prior,f.value)
        arrival_gap(f) && haskey(g.arrivals,pair) && haskey(parents,pair) || continue
        p=parents[pair]
        domain=g.arrivals[pair]
        image=g.incident[(p.prior,p.value)]
        budget[]-=length(domain)+1
        budget[]<0 && return false
        # The focused solver keeps only incident pairs with identical
        # nonempty rows. Apply the same necessary test before fitting.
        unique(first.(domain))==p.context.hits || continue
        reject(reason)=merge(f,(;inverse=(;reason,forward=p.offset)))
        if length(domain)!=length(image) ||
           !all(t->(domain[t][1],move_site(domain[t][2],p.offset,height,width))==image[t],eachindex(domain))
            fits[slot]=reject("unequal_images")
            continue
        end
        # Only positions with measured input support can be predicted.
        # The opposite port, in contrast, is a directly readable input
        # which need not have changed in any previous observation.
        offset=(-p.offset[1],-p.offset[2])
        budget[]-=length(p.targets)
        budget[]<0 && return false
        targets=Int[move_site(k,offset,height,width) for k in p.targets]
        all(k->k in g.active && D.ink(d.frame,k)==f.prior,targets) || error("Detached inverse image")
        if !isnothing(endpoint)
            budget[]-=length(endpoint)+length(targets)
            budget[]<0 && return false
            predicted=sort!(Int[k for (k,v) in endpoint if v==f.prior && D.ink(d.frame,k)==f.value])
            if predicted!=p.targets || any(k->get(endpoint,k,f.prior) ∉ pair,targets)
                fits[slot]=reject("incompatible_endpoint")
                continue
            end
        end
        context=(;state="reciprocal",parent=f.status,forward=p.targets,guard=!isnothing(endpoint),
                  misses=Int[],missing=Int[])
        fits[slot]=merge(f,(;context,targets,offset,status="defined"))
    end
    true
end

function invoke_reciprocal(d,g,f,old,budget)
    height,width=size(d.frame)
    budget[]-=length(g.active)
    budget[]<0 && return nothing
    input=Int[]
    for k in g.active
        D.ink(d.frame,k)==f.prior || continue
        j=move_site(k,(-old.offset[1],-old.offset[2]),height,width)
        !iszero(j) && D.ink(d.frame,j)==old.value && push!(input,j)
    end
    input==f.context.forward || error("Changed forward image")
    input
end
