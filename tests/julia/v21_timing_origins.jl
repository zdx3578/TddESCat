using Test,TddESCat

@testset "初始原图固定，普通动作证据缺组仍不可排除" begin
    T=TddESCat
    before=(event="z",child="a")
    known=Dict("a"=>"g1","b"=>"g2","c"=>"g3")
    rows=["z","a","b"]
    assess(first,g=known,s=rows)=T.timing_interventions(g,"c",s,first)
    @test assess(nothing)=="unknown"
    @test assess(before)=="separate"
    @test assess(before,merge(known,Dict("b"=>"g3")))=="overlap"
    @test assess(before,merge(known,Dict("z"=>"g3")))=="overlap"
    @test assess(before,merge(known,Dict("a"=>"g3")))=="overlap"
    @test assess(before,delete!(copy(known),"a"))=="unknown"
    @test assess(before,delete!(copy(known),"b"))=="unknown"
    @test assess(before,delete!(copy(known),"c"))=="unknown"
    @test assess(before,known,String[])=="unknown"
    @test assess(before,known,["b","a"])=="separate"
    @test assess(before,known,["a","z","b"])=="unknown"
    @test_throws ErrorException assess(merge(before,(;child="b")))
    @test_throws ErrorException assess(before,known,["z"])
    @test_throws ErrorException assess(before,known,["z","a","z"])
    @test_throws ErrorException T.timing_interventions(known,"z",rows,before)
    @test rows==["z","a","b"] && !haskey(known,"z")
end

if haskey(ENV,"TDDE_TIMING_RAW")
    @testset "重读 RESET 原件及首个真实子动作，拒绝调换和重复利用" begin
        T=TddESCat
        public=ENV["TDDE_TIMING_RAW"]
        store=T.RunStore(public)
        read_event(n)=T.read_json(joinpath(public,"commands",T.command_id(n)*".json"))["event_id"]
        reset,first,second=read_event.((2,3,4))
        initial=T.timing_initial(store,reset,first)
        @test !isnothing(initial) && initial.event==reset && initial.child==first
        @test T.verify_timing_initial(store,(;initial))===nothing
        @test isnothing(T.timing_initial(store,first,second))
        @test_throws ErrorException T.timing_initial(store,reset,second)
        @test_throws ErrorException T.timing_initial(store,reset,first;frame=zeros(UInt8,2,1))
        for key in (:response,:request)
            fake=merge(initial,NamedTuple{(key,)}(("replaced",)))
            @test_throws ErrorException T.verify_timing_initial(store,(;initial=fake))
        end
    end
end
