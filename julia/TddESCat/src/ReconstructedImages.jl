# Recovery is an offline construction request. It never reads motion
# discoveries, previous orders, target games or supervised class names.
# Only the downstream support and terminal-image interfaces are shared.
const PROBE_LANGUAGE="joint-reconstruction/v1"

function generated_supports(before,after,event;budget=65536)
    F=T.FactorUses.FiniteDiscovery
    result=F.discover(before,after;origin=event,budget)
    cert=result.certificate
    seeds=NamedTuple[]
    evidence=NamedTuple[]
    seen=Set{String}()
    excluded=0
    for r in result.candidates
        # The consuming operation preserves the meaning of each axis.
        # Other well-typed wirings were enumerated, not assumed impossible.
        if !all(i->r.ports[i]==i,eachindex(r.ports))
            excluded+=1
            continue
        end
        # The requested downstream function changes the relation between
        # distinct labels within a common domain. A single class has no
        # such observable internal assignment.
        length(r.colors)>1 || continue
        r.shared && length(r.source)==length(r.target) || error("Missing projection support")
        low=(minimum(first,r.source),minimum(last,r.source))
        offsets=Point[p.-low for p in r.source]
        paint=Int[ink(before,p) for p in r.source]
        all(i->F.point(cert.plans[r.request],r.source[i])==r.target[i],eachindex(offsets)) ||
            error("Detached generated correspondence")
        seed=(;kind="union",r.colors,marker=Point[],offsets,paint)
        id=support_id(seed)
        id in seen && error("Repeated projected support")
        push!(seen,id)
        ref=T.semantic_hash((PROBE_LANGUAGE,event,id,cert.input,cert.binding,r.evidence))
        push!(seeds,seed)
        push!(evidence,(;method="minimal",ref))
    end
    report=(;event,result.state,requests=cert.distinct,cert.charged,cert.checked,
        candidates=length(result.candidates),excluded,joint=length(seeds),
        proof=T.semantic_hash(result),origins=[e.ref for e in evidence])
    (;seeds,evidence,report)
end

# This stream uses the same immutable samples and the same downstream
# composition evaluator as an ordinary call. Its own support registry is
# private to this segment and catalogue. No specialized discovery runs.
function extend_reconstruction!(d;budget=65536)
    budget isa Int && budget>=0 || throw(ArgumentError("Bad reconstruction budget"))
    key=PROBE_LANGUAGE
    previous=get(d.motion,key,nothing)
    if isnothing(previous) || previous.scope!=equation_scope() || previous.budget!=budget
        previous=d.motion[key]=(;memory(d.anchor)...,budget,reports=NamedTuple[])
    end
    m=previous
    n=length(d.samples)
    k=length(m.events)
    m.anchor==d.anchor && k<=n && all(i->d.samples[i].event==m.events[i],1:k) ||
        error("Reconstruction crossed a public segment")
    for i in k+1:n
        s=d.samples[i]
        after=i==n ? d.frame : d.samples[i+1].frame
        s.before==(i==1 ? d.anchor : d.samples[i-1].event) &&
            s.event==(i==n ? d.before : d.samples[i+1].before) &&
            !isempty(s.event) && s.event!=d.anchor && s.event ∉ m.events && D.legal(s.command) ||
            error("Detached reconstruction")
        (;seeds,evidence,report)=generated_supports(s.frame,after,s.event;budget)
        record_supports!(m,s.frame,after,s.command,s.event,layers(s.frame),layers(after),
            seeds,evidence;components=false)
        push!(m.reports,report)
    end
    m
end

# Select only the caller's target shape. The empty and interrupted
# catalogues cannot publish answers, including a zero-edit answer.
function reconstructed_image(d,c,invalid;budget=65536,clock=true,method=true)
    D.legal(c) && clock isa Bool && method isa Bool && budget isa Int && budget>=0 ||
        throw(ArgumentError("Bad image purpose"))
    F=T.FactorUses.FiniteDiscovery
    models=NamedTuple[]
    language=PROBE_LANGUAGE
    function result(state)
        plan=(;version=VERSION,control=false,models,trial=nothing)
        image=commitment(plan,c)
        (;language,authority=false,state,models,image)
    end
    (!method || language in invalid) && return result("removed")
    isempty(d.samples) && return result("no_consumer")
    m=extend_reconstruction!(d;budget)
    any(r->r.state=="pending",m.reports) && return result("pending")
    cells=layers(d.frame)
    for model in m.models
        model.id in invalid && continue
        roots=Int[j for j in model.roots if m.events[j] ∉ invalid && model.origins[j].ref ∉ invalid]
        isempty(roots) && continue
        start=first(roots)
        body=bind(model.roots[1]==start ? model.seed : get(model.rebindings,start,model.seed),d.frame,cells)
        isnothing(body) && continue
        rows=[r for r in model.rows if r.slot>=start && r.event ∉ invalid]
        any(r->r.command==c,rows) || continue
        predictions=NamedTuple[(;command=c)]
        compose_calls!(predictions,d,model,rows,body,roots,invalid,"full",
            clock ? "rebuilt" : "removed",F.rebuild)
        hasproperty(only(predictions),:composition) || continue
        push!(models,(;model.id,predictions))
    end
    result(isempty(models) ? "no_consumer" : "evaluated")
end
