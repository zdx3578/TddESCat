# Endpoint addresses use the observation frame, including when the reference
# moves. The part without a predecessor can still have independent screen
# programs (e.g. a fixed layer) or a checked earlier binding.
struct ReferenceDomain
    overlap::BitMatrix
    independent::BitMatrix
    rebound::BitMatrix
    unknown::BitMatrix
end

function reference_domain(prior,proof,programs)
    dx,dy=proof.shift
    h,w=size(prior)
    abs(dx)<w && abs(dy)<h && (dx!=0 || dy!=0) || error("invalid reference domain")
    overlap=falses(h,w)
    overlap[max(1,1+dy):min(h,h+dy),max(1,1+dx):min(w,w+dx)].=true
    fixed=screen_domain(prior,programs.sweeps)
    if proof.mode==:visible
        isnothing(proof.source) || error("open view cited a previous registration")
        pose=programs.heading
        i,j=pose.origin.+pose.step
        for (x,y,_) in pose.output
            fixed[j+y+1,i+x+1]=true
        end
    elseif proof.mode!=:rebound || isnothing(proof.source)
        error("no witness for reference domain")
    end
    chart=proof.mode==:visible ? first(proof.visibility) : last(proof.visibility)
    count(overlap)==chart.common && chart.entered+chart.common==length(prior) ||
        error("domain and registered members disagree")
    independent=fixed .& .!overlap
    exposed=.!overlap .& .!fixed
    rebound=proof.mode==:rebound ? exposed : falses(h,w)
    unknown=proof.mode==:visible ? exposed : falses(h,w)
    ReferenceDomain(overlap,independent,rebound,unknown)
end

function domain_sizes(d::ReferenceDomain)
    (;version=1,overlap=count(d.overlap),independent=count(d.independent),
        rebound=count(d.rebound),unknown=count(d.unknown))
end

function check_domain(d::ReferenceDomain,forecast)
    for (phase,x,y,_,_) in forecast.edits
        phase==0 && d.unknown[y+1,x+1] && error("unbound endpoint claim")
    end
end

function bind_domain(prior,proof,programs,forecast)
    isnothing(proof) && return nothing
    d=reference_domain(prior,proof,programs)
    check_domain(d,forecast)
    merge(proof,(;domain=domain_sizes(d)))
end

# Never interpret an omitted edit as a prediction of stability on an unknown
# cell. Only the raw full-screen metric retains the historical convention.
function score_domain(prior,endpoint,proof,programs,forecast)
    d=reference_domain(prior,proof,programs)
    domain_sizes(d)==proof.domain || error("changed reference after issue")
    check_domain(d,forecast)
    predicted=write_edits!(copy(prior),Edit[Base.tail(e) for e in forecast.edits if first(e)==0])
    changed=prior .!= endpoint
    writes=prior .!= predicted
    equal=endpoint .== predicted
    function stats(mask)
        cells=count(mask)
        changes=count(mask .& changed)
        hits=count(mask .& changed .& equal)
        (;cells,changes,writes=count(mask .& writes),hits,
            exact=cells>0 && all(i->!mask[i] || equal[i],eachindex(mask)))
    end
    (;overlap=stats(d.overlap),independent=stats(d.independent),rebound=stats(d.rebound),
      unknown=(;cells=count(d.unknown),changes=count(d.unknown .& changed)),
      known=stats(.!d.unknown),whole=stats(trues(size(prior))))
end
