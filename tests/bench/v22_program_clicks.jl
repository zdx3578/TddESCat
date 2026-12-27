# Compare native program bindings with the retained offline reader on
# verified public receipts. Reports occurrence counts, not effect credit.
include(joinpath(@__DIR__,"..","julia","v14_recorded_click_programs.jl"))
const N=T.NativeActionCategory

function compare_clicks(public,limit,catalog)
    game,entries=confirmed_prefix(public,limit,catalog)
    by_event=Dict(r.event["event_id"]=>r for r in entries)
    paid=count(e->e.observation.action["id"]!=0,entries)
    paid==limit || error("Missing paid actions in $game")
    read_corpus()=T.compile_sequence_corpus([entries];observations=Dict{String,T.PublicEffects}())
    legacy=Base.ScopedValues.with(read_corpus,N.CHANNEL=>nothing)
    corpus=read_corpus()
    for name in (:scopes,:programs,:obligations)
        T.JSON.json(getproperty(corpus,name))==T.JSON.json(getproperty(legacy,name)) ||
            error("Changed $name for $game")
    end
    rows=NamedTuple[]
    seen=Set{String}()
    groups=Dict{String,Any}()
    worker=N.CHANNEL[]
    for scope in corpus.scopes, step in scope["steps"]
        a=step["action"]
        a["id"]==6 || continue
        before=by_event[step["before_ref"]]
        witness=step["command_role"]
        witness["response_blob"]==before.event["response_blob"] || error("Changed evidence")
        shapes=get!(groups,step["before_ref"]) do
            T.color_components(last(before.observation.frames)).groups
        end
        original=T.recorded_program_click_bindings(step,shapes)
        clause=T.program_click_clause(step,T.recorded_program_click(step),nothing)
        result=only(T.native_program_clicks(worker,(clause,),shapes,6 in before.observation.available_actions))
        result.hits==original || error("Changed bindings for $(step["event_ref"])")
        count(h->h.action==a && Set(h.support)==Set(witness["support"]),original)==1 ||
            error("Missing recorded command")
        program=(steps=[step],)
        candidates=T.program_click_actions((programs=[program,program],),nothing,shapes,before.observation.available_actions)
        candidates==unique([h.action for h in original]) || error("Changed command order")
        push!(seen,step["event_ref"])
        push!(rows,(event=step["event_ref"],source=witness["response_blob"],groups=length(shapes),
            matches=length(original),result.rejected,commands=candidates))
    end
    (;game,paid,events=length(seen),occurrences=length(rows),programs=length(corpus.programs),
        groups=sum(r->r.groups,rows;init=0),matches=sum(r->r.matches,rows;init=0),rows)
end

if abspath(PROGRAM_FILE)==@__FILE__
    catalog=T.read_json(normpath(joinpath(@__DIR__,"../../config/official-public25-sources.json")))
    N.with_backend(N.contract()) do
        records=[compare_clicks(p,parse(Int,ARGS[2]),catalog) for p in ARGS[3:end]]
        for record in records
            println(Base.structdiff(record,NamedTuple{(:rows,)}))
        end
        any(r->r.events>0,records) || error("No recorded program click")
        T.atomic_json(abspath(ARGS[1]),records)
    end
end
