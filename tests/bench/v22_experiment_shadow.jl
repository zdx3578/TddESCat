# Single recorded command per prefix. No dispatcher, payment or retention.
# The driver supplies public before/after lines in order and a separate quota
# stream. Only the checker sees archive names.
using JSON, TddESCat
const T=TddESCat
const A=T.AdjacentEffects
const D=T.GeneratedReads
const G=T.GeneratedRoutes
const X=T.ExperimentSearch
const N=T.NativeActionCategory
const CONTROLS=(:no_discovery,:no_failure,:no_opportunity)

raster(text)=permutedims(reshape(hex2bytes(text),64,64))

function prospective(k,d,book,prior,c,menu,remaining)
    # There is no preceding command inside the first visible prefix.
    previous=isempty(d.samples) ? Dict{String,Int}() : G.action(last(d.samples).command)
    obs=T.PublicObservation("opaque","segment",[prior],"NOT_FINISHED",0,1,previous,menu,false)
    commands=[c]
    forecasts=D.forecasts(d,obs,d.before,commands)
    route=G.prepare(book,obs,d.before,commands,forecasts,(),remaining;
        assess_value=true,observations=d.samples,review_sources=true)
    plan=X.prepare(k,d,book,obs,commands,forecasts,route,remaining,Dict(),T.SEARCH_BUILD[])
    plan.mode=="shadow" && isempty(plan.offers) || error("Unexpected authority in shadow replay")
    # Pure removals on this very prefix. None enters arbitration.
    controls=NamedTuple{CONTROLS}(map(CONTROLS) do mode
        X.discover(d,book,obs,commands,forecasts,route,remaining,mode,k.dependencies.invalid)
    end)
    p=route.offer
    alias=isnothing(p) ? nothing :
        (;p.kind,p.command,p.scope,p.proof,p.effect,trial=(;p.trial.answers))
    (;command=c,route=alias,plan,controls)
end

function replay(frames,quotas,out)
    k=T.OnlineKnowledge()
    d=D.History()
    book=G.Memory()
    i=0
    while !eof(frames)
        i+=1
        input=JSON.parse(readline(frames))
        quota=JSON.parse(readline(quotas))
        input["i"]==i==quota["i"] || error("Unbound prefix")
        prior=raster(input["prior"])
        c=Tuple(Int.(input["command"]))
        menu=collect(Int,input["menu"])
        if input["reset"]
            k=T.OnlineKnowledge()
            d=D.begin!(D.History(),"a"*string(i),prior)
            book=G.Memory()
            G.align!(book,d.anchor)
        end
        d.frame==prior && first(c) in menu || error("Broken command continuity")
        frozen=prospective(k,d,book,prior,c,menu,quota["remaining"])
        println(out,JSON.json((;i,frozen...)))
        flush(out)
        after=JSON.parse(readline(frames))
        after["i"]==i || error("Shifted receipt")
        delta=A.action_frame_diff("r"*string(i),d.before,c,prior,raster.(after["windows"]);menu)
        D.advance!(d,delta)
    end
    eof(quotas) || error("Unused budgets")
end

N.with_backend(N.contract()) do
    T.active_search_inventory()
    Base.ScopedValues.with(T.SEARCH_MODE=>:shadow,T.SEARCH_BUILD=>ARGS[2]) do
        root=ARGS[1]
        path=joinpath(root,"shadow.jsonl")
        ispath(path) && error("Existing experiment trace")
        open(joinpath(root,"frames.jsonl")) do frames
            open(joinpath(root,"quotas.jsonl")) do quotas
                open(path,"w") do out
                    @time replay(frames,quotas,out)
                end
            end
        end
    end
end
