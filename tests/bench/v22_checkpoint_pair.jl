# Revisit exactly the same restored owners with the pinned pre-change walker,
# the production walker, and a full descent. No process-local owner is rebuilt
# between the three checks. The old code is used only in this offline test.
include("v22_checkpoint_edges.jl")

const REFERENCE="ce5d57e91360026e990467f9ac84e52dfb6ae4d0"
const REFERENCE_FILE_SHA="a8c6937e3637e3b9004a6cbdc08d9e136258d173b64479dcbdad24df9db54d70"
function install_reference()
    root=normpath(joinpath(@__DIR__,"../.."))
    file=read(`git -C $root show $(REFERENCE):julia/TddESCat/src/CognitiveStore.jl`,String)
    bytes2hex(sha256(file))==REFERENCE_FILE_SHA || error("Incorrect reference source")
    a=first(findfirst("const CheckedWireContainer",file))
    b=first(findfirst("function unpack_cognition(",file))
    walker=replace(file[a:prevind(file,b)],"pack_cognition"=>"benchmark_old_pack",
        "CheckedWireContainer"=>"BenchmarkOldWireContainer",
        "same_wire_child"=>"benchmark_old_child",
        "same_wire_container"=>"benchmark_old_container")
    Base.include_string(T,walker,"pinned_cognitive_walker.jl")
end

function writer_copy(prior)
    # Keep exact owner identities. The restored node payloads are unwritten
    # values, replaced as a unit. Each writer owns its marks, edges and slots.
    candidate=T.CognitiveEpoch()
    @assert isempty(prior.digest_columns)
    for name in fieldnames(T.CognitiveEpoch)
        name===:lock && continue
        value=getfield(prior,name)
        if name===:edges
            value=copy.(value)
        elseif name===:replacements
            value=deepcopy(value)
        elseif value isa Union{AbstractVector,AbstractSet,AbstractDict}
            value=copy(value)
        end
        setfield!(candidate,name,value)
    end
    candidate
end

function matched(reference,candidate,a,b)
    @assert a.root==b.root && a.reachable==b.reachable && a.examined==b.examined
    @assert a.incremental==b.incremental && a.sealed==b.sealed && a.unchanged_vectors==b.unchanged_vectors
    @assert keys(a.first_visits)==keys(b.first_visits)
    @assert all(x.examined==b.first_visits[k].examined for (k,x) in a.first_visits)
    @assert isequal(reference.nodes,candidate.nodes)
    @assert reference.edges==candidate.edges && reference.live==candidate.live
    @assert reference.types==candidate.types && reference.free==candidate.free
    @assert reference.dirty==candidate.dirty && reference.private_tables==candidate.private_tables
end

function pair_measure(visit,owners,epoch,store)
    GC.gc()
    r=@timed visit(owners;epoch,store)
    x=r.value
    @assert isempty(epoch.dirty)
    @assert x.incremental.changed_slots==x.incremental.new_slots==0
    (;x,timing=(;r.time,r.bytes,r.gctime,r.compile_time,x.examined,x.reachable,x.sealed,x.unchanged_vectors))
end

function paired(source,manifest)
    store=T.RunStore(source)
    data=T.parse_json(String(T.read_blob(store,manifest)))
    candidate=T.CognitiveEpoch()
    decoded=@timed T.unpack_epoch_graph(store,data["graph"];epoch=candidate)
    owners=(run=decoded.value["run"],)
    reference=writer_copy(candidate)
    @show manifest decoded.time
    flush(stdout)
    mktempdir() do dir
        scratch=T.RunStore(dir)
        old=@timed T.benchmark_old_pack(owners;epoch=reference,store=scratch)
        new=@timed T.pack_cognition(owners;epoch=candidate,store=scratch)
        @show old.time new.time new.value.incremental
        flush(stdout)
        matched(reference,candidate,old.value,new.value)
        empty!(reference.dirty);empty!(candidate.dirty)
        before,after=NamedTuple[],NamedTuple[]
        for i in 1:3
            legacy()=pair_measure(T.benchmark_old_pack,owners,reference,scratch)
            current()=pair_measure(T.pack_cognition,owners,candidate,scratch)
            (left,right)=isodd(i) ? (legacy(),current()) : reverse((current(),legacy()))
            matched(reference,candidate,left.x,right.x)
            push!(before,left.timing)
            push!(after,right.timing)
            @show i left.timing right.timing
            flush(stdout)
        end
        id=fingerprint(reference,old.value.root)
        full=@timed T.pack_cognition(owners;epoch=candidate,store=scratch,full_walk=true)
        @assert full.value.root==old.value.root && full.value.reachable==old.value.reachable
        @assert full.value.incremental.new_slots==full.value.incremental.changed_slots==0
        @assert isempty(candidate.dirty)
        @assert id==fingerprint(candidate,full.value.root)
        (;manifest,phase=data["changes"]["phase"],sequence=data["sequence"],graph_sha256=id,
          reference=REFERENCE,writer_sha256=bytes2hex(sha256(read(joinpath(dirname(pathof(T)),"CognitiveStore.jl")))),
          restored=decoded.time,warm=(before=old.time,after=new.time),before,after,full=full.time)
    end
end

if abspath(PROGRAM_FILE)==abspath(@__FILE__)
    output,source,manifest=ARGS
    ispath(output) && error("Existing result")
    install_reference()
    T.atomic_json(output,Base.invokelatest(paired,source,manifest))
end
