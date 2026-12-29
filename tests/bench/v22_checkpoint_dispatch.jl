# Republish already committed dispatch snapshots into two disposable copies.
# This measures recovered writes without making any public dispatch.
include("v22_checkpoint_pair.jl")
using Test
const WRITER_REF="57cb8192d95982bd0246eb4ad47107224d981884"
const WRITER_SHA="eb45d7c36ec40ef49f26470029dbf8ccf774387c70d63e0fe4c30b87f8bab295"

function old_dispatch_writer()
    root=normpath(joinpath(@__DIR__,"../.."))
    function pinned(name,expected)
        path="julia/TddESCat/src/"*name*".jl"
        file=read(`git -C $root show $(WRITER_REF):$path`,String)
        bytes2hex(sha256(file))==expected || error("Incorrect reference source for "*name)
        file
    end
    store=pinned("CognitiveStore",WRITER_SHA)
    window=pinned("WindowDiagnosis","c68b07cf1e153d1916fd6ab50d52876ff68b3d9ef8f797bbb19b420413ea197a")
    publication=pinned("GeneratorPublication","ef6a7fc5e7f9dd25fa7d5f992b0e09cd5234f8c5230e334815686a14e8096303")
    section(file,a,b)=file[first(findfirst(a,file)):prevind(file,first(findfirst(b,file)))]
    # Pin standalone functions as well as the writer. Two separately named
    # methods must each pay for their own ticket-specific compilation.
    functions=join([
        section(publication,"function generator_transaction(","function published_revision_probe("),
        section(window,"function next_window_diagnosis(","function available_window_requests("),
        section(store,"function cognitive_progress(","# Only bounded intervention writers"),
        section(store,"function stable_intervention_owners(","# Follow a field in the previous"),
        section(store,"function knowledge_release(","function release_descriptor("),
        section(store,"Base.@nospecializeinfer function pack_cognition(","function unpack_cognition("),
        section(store,"Base.@nospecializeinfer function checkpoint_cognition!(","\"\"\"Only a subsequent"),
        section(store,"Base.@nospecializeinfer function commit_cognitive_graph!(","function unpack_epoch_graph(")],"\n")
    # Only rename calls and definitions. Manifest keys stay unchanged.
    baseline=replace(functions,r"\bpack_cognition\b"=>"old_dispatch_pack",
        r"\b(generator_transaction|next_window_diagnosis|cognitive_progress|stable_intervention_owners|knowledge_release)\("=>s"legacy_\1(",
        "checkpoint_cognition!"=>"old_dispatch_checkpoint!",
        "commit_cognitive_graph!"=>"old_dispatch_commit!")
    Base.include_string(T,baseline,"pinned_dispatch_writer.jl")
end

function measure_dispatch(writer,dir,snapshot,epoch,id,data,event)
    epoch.parent=id
    T.atomic_json(joinpath(dir,"learning/cognitive-current.json"),(;manifest=id))
    T.with_knowledge_run(dir) do store
        results=NamedTuple[]
        manifests=Any[]
        for round in 1:2
            m=@timed writer(store,event,snapshot[],data["build"];response_refs=data["response_refs"],epoch)
            recorded=T.parse_json(String(T.read_blob(store,m.value)))
            @test recorded["changes"]["phase"]=="dispatch"
            @test recorded["event"]==data["event"] && recorded["response"]==data["response"]
            @test recorded["cognitive_progress"]==data["cognitive_progress"]
            @test recorded["source_watermarks"]==data["source_watermarks"]
            # The pinned writer always inlined cursors. Authenticate every
            # physical owner before comparing the complete scientific release.
            recorded["knowledge_release"]=T.read_construction_cursors(store,recorded["knowledge_release"])
            @test recorded["knowledge_release"]==T.read_construction_cursors(store,data["knowledge_release"])
            if round==1
                @test recorded["parent"]==id
            else
                @test isempty(recorded["changes"]["changed_pages"])
                @test recorded["graph"]==first(manifests)["graph"]
            end
            metrics=copy(epoch.metrics)
            push!(results,(;round,m.time,m.bytes,m.gctime,m.compile_time,metrics))
            # Timing fields are process-local, and the second parent binds
            # the first writer's elapsed counters. Verify all logical fields.
            pop!(recorded,"parent_timing",nothing)
            round==2 && pop!(recorded,"parent")
            for field in values(recorded["changes"]["first_visits"])
                delete!(field,"elapsed_ns")
            end
            push!(manifests,recorded)
        end
        return (;results,manifests)
    end
end

function real_prefix(source,output,n)
    ispath(output) && error("Existing result")
    store=T.RunStore(source)
    journal=joinpath(source,"learning/cognitive-journal")
    files=sort(filter(p->endswith(p,"-dispatch.json"),readdir(journal;join=true)))[1:n]
    summaries=NamedTuple[]
    mktempdir(dirname(output)) do workspace
        before,after=joinpath.(Ref(workspace),("before","after"))
        for path in (before,after)
            mkpath(path)
            for kind in ("blobs","events")
                cp(joinpath(source,kind),joinpath(path,kind))
            end
        end
        previous=nothing
        for (i,file) in enumerate(files)
            id=T.read_json(file)["manifest"]
            data=T.parse_json(String(T.read_blob(store,id)))
            event=T.read_json(joinpath(source,"events",data["event"]*".json"))
            @test event["before_ref"]==previous
            previous=event["event_id"]
            epoch=T.CognitiveEpoch()
            decoded=@timed T.unpack_epoch_graph(store,data["graph"];epoch)
            state=decoded.value["run"]
            @test !isnothing(state.ticket) && isnothing(state.intervention)
            snapshot=Ref{Any}((;run=state))
            old_epoch=writer_copy(epoch)
            legacy()=measure_dispatch(T.old_dispatch_checkpoint!,before,snapshot,old_epoch,id,data,event)
            current()=measure_dispatch(T.checkpoint_cognition!,after,snapshot,epoch,id,data,event)
            @show i id decoded.time
            flush(stdout)
            (a,b)=isodd(i) ? (legacy(),current()) : reverse((current(),legacy()))
            a.manifests==b.manifests || error("Writers disagree for "*id)
            @test isequal(epoch.nodes,old_epoch.nodes)
            @test epoch.edges==old_epoch.edges && epoch.live==old_epoch.live
            row=(;id,event=data["event"],sequence=data["sequence"],decoded.time,build=data["build"],
                graph_sha256=T.content_hash(T.JSON.json(first(a.manifests)["graph"])),
                before=a.results,after=b.results)
            push!(summaries,row)
            @show first(a.results).time first(b.results).time first(a.results).compile_time first(b.results).compile_time
            flush(stdout)
        end
    end
    source_hashes=Dict(name=>bytes2hex(sha256(read(joinpath(dirname(pathof(T)),name))))
        for name in ("CognitiveStore.jl","GeneratorPublication.jl","WindowDiagnosis.jl"))
    T.atomic_json(output,(;reference=WRITER_REF,writer_sha256=source_hashes["CognitiveStore.jl"],
        source_hashes,summaries))
end
old_dispatch_writer()
@testset "逐份恢复和重写原始公开派发检查点" begin
    Base.invokelatest(real_prefix,ARGS[1],ARGS[2],parse(Int,ARGS[3]))
end
