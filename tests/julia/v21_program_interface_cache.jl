using Test, TddESCat

@testset "同一点击数值程序缓存接口摘要，角色读数与命令域变化必须重算" begin
    T=TddESCat
    literal(v)=(;sort="Integer",literal=v,variable=nothing)
    step=Dict("action"=>Dict("id"=>6),"effects"=>[Dict("family"=>"measurement")])
    params=(;action=literal(6),command=nothing,roles=[(;before=nothing,after=nothing)],ports=[[literal(-1)]])
    cursor=(;next_step=1,substitution=Dict{String,NamedTuple}(),
        program=(;definition="measure",steps=[step],parameters=[params]))
    model=(;rule=(effects=[(;family=:measurement,position=nothing,enclosed=false)],),
        condition=(atoms=T.MotionPredicate[],))
    function item(n,domain=2)
        action=Dict("id"=>6,"x"=>11,"y"=>12)
        program_command=(;action,contract=(;denominator=domain,offset=(1,1)))
        part=(;family=:measurement,instance="meter",basis=n,expected=n-1)
        return (;action,chosen=nothing,program_choice=(;model,fragments=[part]),program_command)
    end
    cache=T.program_interface_cache()
    function solve(row)
        applications=NamedTuple[]
        @test T.program_port_maps(cursor,row;applications,interface_cache=cache)==[[1]]
        original=T.program_application(cursor,row,[1])
        @test only(applications)==original && original.interface isa String
        return original.interface
    end
    initial=solve(item(50))
    @test solve(item(50))==initial && length(cache)==1
    @test solve(item(49))!=initial
    @test solve(item(50,3))!=initial && length(cache)==3
    @test isempty(cursor.substitution)
end
