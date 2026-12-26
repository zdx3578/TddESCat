# The two effect sources were sealed independently. The bridge receives no
# current action, reply, game key, archived outcomes or arbitration result.
using TddESCat, JSON
const A=TddESCat.AdjacentEffects
const C=TddESCat.CommonControl
const N=TddESCat.NativeActionCategory
isdefined(C,:contact_request) || Base.include(C,joinpath(dirname(pathof(TddESCat)),"ContactOffers.jl"))
command(value)=Tuple(Int.(value))::A.Command
pixels(text,h,w)=permutedims(reshape(hex2bytes(text),w,h))

function model(entry)
    text=entry["generated"]
    edits=A.Edit[]
    if text ∉ ("hold","unknown")
        for part in split(text)
            push!(edits,Tuple(parse.(Int,split(part,','))))
        end
    end
    holds=A.Edit[Tuple(Int.(e[2:end])) for e in entry["held"]]
    A.ControlReading(command(entry["command"]),edits,holds,text=="hold",String.(entry["reads"]))
end

function history!(memory,row)
    h,w=Int.(row["extent"])
    frame=pixels(row["before"],h,w)
    entries=row["history"]
    row["reset"] && A.boundary!(memory)
    # Reconstruct the event endpoint view only. Windows were consumed at
    # segment.jl model time and are not invented for this separate check.
    history=memory.history
    for i in eachindex(entries)
        raw=entries[i]
        event=Int(raw["step"])
        image=pixels(raw["before"],h,w)
        next=i<length(entries) ? pixels(entries[i+1]["before"],h,w) : frame
        if i==1 && !isnothing(history.previous)
            history.previous==image || error("stale predecessor")
        end
        c=command(raw["command"])
        change=A.Change(string(event),string(event-1),c,(h,w),Vector{A.Edit}[],A.edits(image,next))
        push!(history.events,A.EvidenceRow(change,image,Int.(raw["menu"])))
    end
    history.previous=frame
    frame
end

function trial(memory,frame,row,scene,source,inverted)
    N.begin_dispatch!()
    available=source["available"]
    memory.generated.reads=Set{String}(available)
    lookup=Dict{A.Command,A.ControlReading}()
    entries=source["models"]
    for e in (inverted ? reverse(entries) : entries)
        f=model(e)
        haskey(lookup,f.command) && error("duplicate model")
        lookup[f.command]=f
    end
    original=A.Command[command(c) for c in row["commands"]]
    menu=Int.(row["menu"])
    if inverted
        reverse!(original)
        reverse!(menu)
    end
    target=A.Edit[Tuple(Int.(e)) for e in row["target"]]
    anchor=command(row["anchor"])
    rival=command(row["baseline"])
    before=string(row["step"]-1)
    plan=C.contact_request(memory,frame,menu,scene,before,target,original,anchor,rival;
        locked=false,fallback=true,forecast=c->lookup[c],
        equalize=N.equalize,binding_proof=N.binding_proof)
    # A venue may withhold offers or retain control. Without the actual
    # authorisation record this historical review must never grant one.
    candidate=C.contact_candidate(plan,memory,frame,menu,scene,before,target,original,anchor,rival;
                                  locked=false)
    isnothing(candidate) || error("unsolicited dispatch")
    certificate=N.certificate()
    incumbent=nothing
    if plan.status==:already_covered
        # A separate ablation asks the existing reader to compare the
        # unchanged original command domain. It never enlarges that menu.
        N.begin_dispatch!()
        readings=A.ControlReading[lookup[c] for c in sort(original)]
        all(r->C.contact_forecast(r,r.command,frame,memory.generated.reads,Set{String}())==:ready,readings) ||
            error("invalid original reading")
        vote=A.compare_controls(target,readings,anchor,rival;equalize=N.equalize)
        incumbent=(;vote,reading=lookup[vote.selected],certificate=N.certificate())
    end
    (;plan,certificate,incumbent,granted=false)
end

function run(inverted)
    memory=A.Memory()
    for line in eachline()
        row=JSON.parse(line)
        frame=history!(memory,row)
        scene=TddESCat.intervention_scene(frame,TddESCat.public_components(frame))
        modes=NamedTuple[]
        for source in row["views"]
            push!(modes,trial(memory,frame,row,scene,source,inverted))
        end
        println(JSON.json((;step=row["step"],modes)))
        flush(stdout)
    end
end

native=N.contract()
isnothing(native) && error("native CAP must be active")
N.with_backend(native) do
    run(only(ARGS)=="reverse")
end
