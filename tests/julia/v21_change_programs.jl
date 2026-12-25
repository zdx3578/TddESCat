module ChangeProgramTest
using Test,TddESCat
const A=TddESCat.AdjacentEffects
const P=A.ReadPort
const add=A.compose_read!
const rule=A.LocalChange
const program=A.ChangeProgram
const run=A.execute_changes
d(v)=A.ReadDatum(v,:before,"public")

@testset "有限关系的并行作用、歧义隔离与有序组合" begin
    g=A.ReadGraph(P(:from,:site),P(:destinations,:sites),P(:enabled,:truth),
        P(:source_value,:colour,:projected),P(:other,:links),P(:target,:site,:projected),
        P(:only_here,:site),P(:rewrite,:colour),P(:future,:duration))
    edges=add(g,:replicate,1,2)
    local_guard=add(g,:equal_site,6,7)
    a=rule(:spread,3,edges,4)
    b=rule(:merge,3,5,4)
    c=rule(:override,3,5,8,local_guard)
    frame=UInt8[7 1 2 4 0]
    vals=Dict(:from=>d((0,0)),:destinations=>d(Set([(1,0),(2,0)])),:enabled=>d(true),
        :other=>d(Set([((1,0),(3,0)),((2,0),(3,0)),((0,0),(4,0))])),
        :only_here=>d((3,0)),:rewrite=>d(6))
    x=run(program(g,[[a,b]],3;closed=true),frame,vals)
    y=run(program(g,[[b,a]],3;closed=true),frame,vals)
    image=only(A.process_views(frame,x.claims).images)
    @test x.status==:stopped && x.edges==5
    @test x.summary.endpoint==y.summary.endpoint
    @test image.known==Bool[1 1 1 0 1]
    @test image.conflict==Bool[0 0 0 1 0]
    @test image.pixels==UInt8[7 7 7 0 7]
    z=run(program(g,[[a],[b]],3;closed=true),frame,vals)
    @test only(A.process_views(frame,z.claims).images).pixels==fill(UInt8(7),1,5)
    z=run(program(g,[[a,b],[c]],3;closed=true),frame,vals)
    @test only(A.process_views(frame,z.claims).images).pixels==UInt8[7 7 7 6 7]
    @test all(z.summary.endpoint.known)
    unknown=run(program(g,[[a]],3),frame,vals)
    @test unknown.summary.endpoint.known==Bool[0 1 1 0 0]
    @test run(program(g,[[a]],3),frame,merge(vals,Dict(:from=>d((0,1))))).status==:outside
    @test run(program(g,[[a]],3),frame,merge(vals,Dict(:enabled=>d(nothing)))).status==:unknown_guard
    @test run(program(g,[[a]],3),frame,merge(vals,Dict(:from=>d(nothing)))).status==:unknown_domain
    @test run(program(g,[[a,b]],3),frame,vals;limit=4).status==:incomplete
    @test frame==UInt8[7 1 2 4 0]
    @test_throws ArgumentError program(g,[[a,a]],3)
    @test_throws ArgumentError program(g,[[a]],local_guard)
    @test_throws ArgumentError run(program(g,[[a]],3),frame,merge(vals,Dict(:start=>d(frame))))
end

@testset "由输入决定长度、提前终止及恢复" begin
    g=A.ReadGraph(P(:at,:site),P(:phase,:phase,:projected),P(:enabled,:truth),
        P(:path,:labels),P(:current,:image,:projected),P(:until,:colour))
    places=add(g,:single,1)
    links=add(g,:replicate,1,places)
    pigment=add(g,:sample,4,2)
    reading=add(g,:at,5,1)
    met=add(g,:equal_colour,reading,6)
    duration=add(g,:windows,add(g,:measure_count,add(g,:span,4)))
    finish=add(g,:or,add(g,:finish,2,duration),met)
    move=rule(:advance,3,links,pigment)
    p=program(g,[[move]],finish;closed=true)
    frame=UInt8[2 3 9]
    input(path,goal)=Dict(:at=>d((2,0)),:enabled=>d(true),:path=>d(path),:until=>d(goal))
    flow=run(p,frame,input([1,8,9],0))
    @test flow.summary.duration==3
    @test isempty(flow.summary.endpoint.changes)
    trace=A.process_views(frame,flow.claims)
    @test [length(r.changes) for r in trace.adjacent]==[1,1,1]
    @test [length(r.changes) for r in trace.cumulative]==[1,1,0]
    @test run(p,frame,input([1,8,9,2],8)).summary.duration==2
    @test run(p,frame,input([1,8,9,2],6)).summary.duration==4
    prefix=run(p,frame,input([1,8,9,2],6);max_windows=2)
    @test prefix.status==:incomplete && prefix.summary.emitted==2
    @test isnothing(prefix.summary.duration) && isnothing(prefix.summary.endpoint)
    unknown=run(p,frame,input([1,2],nothing))
    @test unknown.status==:unknown_stop && isnothing(unknown.summary.endpoint)
    @test_throws ArgumentError program(A.ReadGraph(P(:answer,:truth,:after)),[[move]],1)
end

@testset "目标前像须逐窗保持，候选解释分歧保留" begin
    g=A.ReadGraph(P(:cmd,:command),P(:path,:labels),P(:phase,:phase,:projected),
        P(:ok,:truth),P(:fixed,:colour))
    at=add(g,:click,1)
    links=add(g,:replicate,at,add(g,:single,at))
    until=add(g,:finish,3,add(g,:windows,add(g,:measure_count,add(g,:span,2))))
    a=program(g,[[rule(:write,4,links,add(g,:sample,2,3))]],until;closed=true)
    b=program(g,[[rule(:fixed,4,links,5)]],until;closed=true)
    menu=[(6,0,0),(6,1,0),(1,-1,-1)]
    bind(_,cmd)=Dict(:cmd=>d(cmd),:path=>d([2,7]),:ok=>d(true),:fixed=>d(4))
    frame=UInt8[7 1]
    goal=Dict((1,0)=>7)
    result=A.process_preimages([a,b],frame,menu,bind,goal)
    @test result.possible==menu[2:2] && isempty(result.guaranteed)
    @test result.unknown==menu[3:3]
    @test result.rows[2].results[1].first_met==2
    hold=Dict((0,0)=>7)
    q=A.process_preimages([a],frame,menu,bind,hold;hold)
    @test q.guaranteed==menu[2:2]
    @test q.rows[1].results[1].last_goal==:met
    @test q.rows[1].results[1].kept==:failed
    @test_throws ArgumentError A.process_preimages([a],frame,[(7,-1,-1)],bind,goal)
    @test_throws ArgumentError A.process_preimages([],frame,menu,bind,goal)
    @test_throws ArgumentError A.process_preimages([a],frame,menu,bind,Dict())
end

@testset "从同类先例合成关系，重新绑定作控制" begin
    function evidence(x,y)
        inputs=Dict(:click=>d((6,x,y)),:to=>d(Set([(x+1,y),(x+2,y)])))
        A.ReadExample("site$x/$y",inputs,Set([((x,y),(x+1,y)),((x,y),(x+2,y))]))
    end
    fit=A.synthesize_read([P(:click,:command),P(:to,:sites)],:links,
        [evidence(2,1),evidence(0,2)];allowed=[:replicate,:click,:sources,:targets])
    @test fit.status==:matched
    g=A.ReadGraph(P(:source_value,:colour,:projected),P(:issued,:command),P(:domain,:sites),
        P(:verified,:truth),P(:forbidden,:sites,:projected))
    id=only(fit.solutions)
    @test_throws ArgumentError A.bind_read!(g,fit.graph,id,Dict(:click=>2,:to=>5))
    @test_throws ArgumentError A.bind_read!(g,fit.graph,id,Dict(:click=>2,:to=>1))
    relation=A.bind_read!(g,fit.graph,id,Dict(:click=>2,:to=>3))
    p=program(g,[[rule(:unknown_extent,4,relation,1)]],4)
    before=UInt8[4 1 8 3 0 9]
    bind(_,cmd)=Dict(:issued=>d(cmd),:domain=>d(Set([(3,0),(5,0)])),:verified=>d(true))
    goals=Dict((3,0)=>8,(5,0)=>8)
    result=A.process_preimages([p],before,[(6,x,0) for x in 0:5],bind,goals)
    @test result.guaranteed==[(6,2,0)]
    @test result.unknown==A.Command[]
end
end
