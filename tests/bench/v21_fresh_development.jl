# Unsealed regressions only. One already studied real public case is read
# independently under three purposes. No state or results enter the new run.
using Test
include("v21_cross_family_invention.jl")

@testset "可用历史只取连续新来源，画幅、行序与中间相位均参与" begin
    spec=fresh_registration()
    cost=family_charge(@timed(fresh_registration()),true)
    @test cost.ns>0 && min(cost.bytes,cost.gc_ns,cost.compilation_ns)>=0
    @test length(spec["old_phases"])==323 && spec["exclude_through"]==10
    mat=[2 1 7;0 8 3]
    id=fresh_phase_id(mat)
    @test id=="9cb1d96eb17fbad8bc4fca2c4cbb6c206cdc2f46364f7c50488539a0c93ff627"
    @test fresh_phase_id(permutedims(mat))!=id
    @test fresh_issue(4,10,[],10)=="prefix" && fresh_issue(6,11,[],10)=="needs_start"
    @test isnothing(fresh_issue(5,12,[1],10)) && fresh_issue(7,13,[1],10)=="isolated"
    @test_throws ErrorException fresh_issue(8,5,[],10)
    policy=fresh_scope(spec)
    push!(policy.old,id)
    other=permutedims(mat)
    @test fresh_endpoint([mat],10,2,policy,"a").endpoint=="unused"
    @test fresh_endpoint([other,mat,other],11,5,policy,"b").endpoint=="excluded"
    @test isempty(policy.owners)
    @test fresh_endpoint([other],12,3,policy,"a").endpoint=="fresh"
    @test fresh_endpoint([other],13,3,policy,"a").endpoint=="fresh"
    @test_throws ErrorException fresh_endpoint([other],14,2,policy,"c")
    @test fresh_endpoint([other],13,7,policy,"c").endpoint=="unused"
end

function exercise_family_boundary(dir,output)
    !ispath(output) || error("Output already exists")
    game=pinned_source(dir)
    ids=sort!(filter(f->endswith(f,".json"),readdir(joinpath(dir,"events");join=true)))
    source=T.content_hash_file(joinpath(dir,"arc-source.json"))
    events=T.content_hash(codeunits(join(T.content_hash_file.(ids))))
    actions=[T.read_json(path)["action"]["id"] for path in ids]
    rows=NamedTuple[]
    for stage in (1,3,5)
        spec=fresh_registration()
        entry=Dict("game"=>game,"source"=>source,"events"=>events,"receipts"=>length(ids),
            "budget"=>length(ids)-1,"stage"=>FAMILY_STAGES[stage],"resets"=>count(iszero,actions),
            "ordinary"=>count(in(1:6),actions),"isolated"=>count(==(7),actions))
        state=(;book=T.VerifiedGenerationLineage(),order=Ref(0),library=Dict{String,Vector{Vector{Int}}}(),
            owners=Dict{String,String}(),policy=fresh_scope(spec),extended=true)
        examples=NamedTuple[]
        result=compare_family!(state,dir,entry,stage,examples,empty(state.library),Set{Tuple{String,String}}())
        @test all(r->isempty(r.packets) && isempty(r.sources) && isnothing(r.score),result.opportunities[1:10])
        @test result.opportunities[11].status=="needs_start"
        @test state.order[]>0
        push!(rows,(;stage,result,examples))
        println("development ",stage," ",state.order[]," queries")
        flush(stdout)
    end
    T.atomic_json(output,(;development=true,rows))
end
abspath(PROGRAM_FILE)==abspath(@__FILE__) && !isempty(ARGS) && exercise_family_boundary(ARGS...)
