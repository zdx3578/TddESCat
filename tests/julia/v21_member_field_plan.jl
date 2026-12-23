using Test,TddESCat

struct V21CountedHeader
    n::Int
    probes::Base.RefValue{Int}
end

function Base.length(h::V21CountedHeader)
    h.probes[]+=1
    return h.n
end

@testset "观察程序按原字段次序运行，量化条件只读一次已授权的范围" begin
    T=TddESCat
    used=V21CountedHeader(7,Ref(0))
    foreign=V21CountedHeader(83,Ref(0))
    e=(;atoms=Dict("r"=>(;rows=used),"s"=>(;rows=foreign)),withdrawn=Set{String}())
    request=(;site=(;reads=("r","r")),context=(;rights=("r","open"),))
    # A missing header is absent from physical work. A duplicate read in
    # the program does not license an additional physical probe.
    fields=("active_cut","repeated_input","observed_input","rows_at_most_6","rows_at_most_7","rows_at_most_8")
    values=(false,true,true,false,true,true)
    for indices in ((),(1,),(3,2),(1,1,3),(5,),(5,1,4),(4,5,1,5,3,6),Tuple(6:-1:1))
        selected=map(i->fields[i],indices)
        target=map(i->values[i],indices)
        for input in (selected,collect(String,selected))
            used.probes[]=0
            @test T.member_read_fields(request,e,nothing,input)===target
            @test used.probes[]==Int(any(>(3),indices))
            @test foreign.probes[]==0
        end
    end
    push!(e.withdrawn,"r")
    @test T.member_fields(request,e,nothing,("active_cut","observed_input"))===(true,true)
    used.probes[]=0
    @test_throws ArgumentError T.member_read_fields(request,e,nothing,("unbound","rows_at_most_7"))
    @test_throws ArgumentError T.member_read_fields(request,e,nothing,("rows_at_most_-1",))
    @test used.probes[]==foreign.probes[]==0
end
