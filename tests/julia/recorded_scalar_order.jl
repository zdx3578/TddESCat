# Export with the capture's exact Julia project, compare with the new one.
# Neither command runs the solver or edits the original or recovery copy.
using Test, TddESCat
const T=TddESCat

function collect_frontiers(directory)
    store=T.RunStore(directory)
    events=T.recover_run(store;read_only=true)
    config=T.load_run_config(joinpath(directory,"agent.toml"))
    saved=T.recover_cognition(store,events;build=T.cognitive_build(store,config))
    saved.manifest["changes"]["phase"]=="settled" && isempty(saved.remaining) ||
        error("Require a settled terminal snapshot")
    tables=saved.owners["run"].state.relations.transitions.frontiers
    source=T.read_json(joinpath(directory,"learning/cognitive-current.json"))["manifest"]
    return (;event=saved.manifest["event"],source,
        tables=[(;key,entry=T.scalar_checkpoint(tables[key])) for key in sort!(collect(keys(tables));by=repr)])
end

function export_comparison(original,copydir,path)
    for directory in (original,copydir)
        splitpath(relpath(realpath(dirname(abspath(path))),realpath(directory)))[1]==".." ||
            error("Choose a destination outside both captures")
    end
    left,right=map(collect_frontiers,(original,copydir))
    left.event==right.event && getproperty.(left.tables,:key)==getproperty.(right.tables,:key) ||
        error("Different event or scalar domains")
    T.atomic_json(path,(;left,right))
end

function projection_pair(a,b)
    @test a["key"]==b["key"]
    left,right=map(z->T.restore_scalar(z["entry"]),(a,b))
    original,restored=map(T.scalar_checkpoint,(left,right))
    @test original==restored
    again=T.restore_scalar(T.parse_json(T.JSON.json(original)))
    @test T.scalar_checkpoint(again)==original
    @test left.work==right.work==again.work
    @test T.scalar_checkpoint(T.advanced_numeric_frontier(left,40))==T.scalar_checkpoint(T.advanced_numeric_frontier(right,40))
    broken=deepcopy(a["entry"]); broken["scoped_digest"]=repeat("f",64)
    @test_throws ErrorException T.restore_scalar(broken)
    return (;key=a["key"],old=a["entry"]["scoped_digest"],reopened=b["entry"]["scoped_digest"],
        canonical=original.scoped_digest,rehydrated=restored.scoped_digest,claims=length(left.claims),queued=length(left.work))
end

function compare_reloaded_frontiers(path,output)
    r=T.read_json(path)
    a,b=r["left"],r["right"]
    local pairs
    @testset "Historical copies with colliding claim keys" begin
        @test a["event"]==b["event"]
        @test length(a["tables"])==length(b["tables"])>0
        pairs=map(projection_pair,a["tables"],b["tables"])
        @test any(x->x.old!=x.reopened,pairs)
        @test allunique(x.key for x in pairs)
    end
    # Do not leave a success artifact on a failed comparison.
    T.atomic_json(output,(;event=a["event"],original=a["source"],derived=b["source"],rows=pairs))
end

if abspath(PROGRAM_FILE)==@__FILE__
    isempty(ARGS) && error("Expected export or compare")
    ispath(last(ARGS)) && error("Choose a fresh output file")
    if ARGS[1]=="export" && length(ARGS)==4
        export_comparison(ARGS[2:end]...)
    elseif ARGS[1]=="compare" && length(ARGS)==3
        compare_reloaded_frontiers(ARGS[2:end]...)
    else
        error("Use export PUBLIC DERIVED FILE or compare FILE OUTPUT")
    end
end
