# Only geometry and relations are exported from development. There is no
# historical scene, absolute pose, raw frame, command transcript or target.
using JSON
using SHA

function marker_values(basis)
    all(form->iszero(form.x) && iszero(form.y),basis.forms) ||
        error("development rule contained a pose")
    (;marker=basis.marker,ground=Int(basis.ground),size=size(basis.domain),
        visible=collect(findall(vec(basis.domain))),
        forms=[(;w=p.w,h=p.h,on=p.on,off=p.off) for p in basis.forms],
        moves=sort!([(k,v) for (k,v) in basis.moves]),
        switches=sort!([(k,i,v) for ((k,i),v) in basis.switches]),
        clipped=basis.clipped,preferred=sort!([(k...,v) for (k,v) in basis.preferred]),
        retained=sort!(collect(basis.retained)),passive=sort!(collect(basis.passive)))
end

function marker_record!(out,seen,basis,rejected)
    isnothing(basis) && return
    isempty(basis.moves) && return
    any(r->any(p->r.form==p.on,basis.forms),rejected) && return
    values=marker_values(basis)
    signature=bytes2hex(sha256(JSON.json(values)))
    signature in seen && return
    receipts=[(;event=r.event,action=r.action,kind=string(r.kind)) for r in basis.evidence]
    isempty(receipts) && error("missing rule evidence")
    push!(seen,signature)
    println(out,JSON.json((;signature,values,receipts)))
end

function export_segment!(out,seen,memory)
    for prior in memory.markers.prior
        marker_record!(out,seen,prior,memory.markers.rejected)
    end
    marker_record!(out,seen,Effects.marker_basis(memory.layer),memory.markers.rejected)
end

function deserialize_basis(data)
    value=data.values
    domain=falses(Int.(value.size)...)
    domain[Int.(value.visible)].=true
    cells(xs)=Effects.RebindCell[Tuple(x) for x in xs]
    forms=Effects.RebindPlate[Effects.RebindPlate(0,0,p.w,p.h,cells(p.on),cells(p.off)) for p in value.forms]
    receipts=Effects.RebindPoseReceipt[Effects.RebindPoseReceipt(r.event,Tuple(r.action),Symbol(r.kind),Int[])
        for r in data.receipts]
    b=Effects.MarkerBasis(value.marker,value.ground,domain,forms,
        Dict(Tuple(k)=>Tuple(v) for (k,v) in value.moves),
        Dict((Tuple(k),i)=>v for (k,i,v) in value.switches),
        value.clipped,Dict((a,b)=>c for (a,b,c) in value.preferred),
        Set(Tuple(x) for x in value.retained),Set(Tuple(x) for x in value.passive),receipts)
    bytes2hex(sha256(JSON.json(marker_values(b))))==data.signature || error("rule round trip failed")
    b
end

function read_rules(path)
    rules=Effects.MarkerBasis[]
    sources=Set{String}()
    for line in eachline(path)
        data=JSON.parse(line)
        candidate=deserialize_basis(data)
        isempty(candidate.evidence) && error("unsigned prior")
        for r in candidate.evidence
            occursin(r"^dev/[0-9a-f]{64}/[1-9][0-9]*$",r.event) || error("invalid prior origin")
            push!(sources,r.event)
        end
        push!(rules,candidate)
    end
    isempty(rules) && error("empty development rules")
    rules,sources
end
