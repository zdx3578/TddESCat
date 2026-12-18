using Test, TddESCat

@testset "逐点核实公开局部坐标，不把重复格长当成新角色" begin
    T=TddESCat
    frame=zeros(UInt8,13,20)
    frame[3:6,4:7].=0x03
    frame[4:5,1:2].=0x02
    frame[3:10,11:18].=0x03
    obs=T.PublicObservation("click","s",[frame],"NOT_FINISHED",0,2,Dict("id"=>0),[1,6],false)
    view=T.click_binding_view(T.frame_regions(frame))
    action=T.click_action((4,4))
    candidates=[(action=a,question="q$i",source=:experiment,reason="contrast",ready=true) for (i,a) in enumerate((action,Dict("id"=>1),T.click_action((0,0)),action,
        T.click_action((63,63)),T.click_action((0,4)),T.click_action((12,6))))]
    domain=T.frozen_click_domain(obs,view,"e1",action,nothing;candidates)
    mapping=T.public_click_grid(view,"e1",action,candidates)
    @test domain.grid_to_screen.seal==T.response_digest(mapping)
    @test domain.grid_to_screen.reader_count==6 && domain.grid_to_screen.multi_unit==3
    @test domain.grid_to_screen.counts==(object=2,background=1,ambiguous=1,unread=1)
    @test T.verify_click_grid_hit(domain,view.regions)
    stale=deepcopy(domain)
    pop!(stale.grid_to_screen.address.mappings)
    @test_throws ErrorException T.verify_click_grid_hit(stale,view.regions)
    @test mapping.version==1 && mapping.direction=="screen_xy" && mapping.before=="e1"
    @test length(mapping.points)==5 && length(mapping.bases)==4
    at(p)=only(filter(r->r.point==p,mapping.points))
    @test at((0,0)).inverse==:background
    @test at((0,4)).inverse==:ambiguous
    @test at((63,63)).inverse==:unread && isempty(at((63,63)).mappings)
    selected=at((4,4))
    @test selected.readers==[1,4] && selected.inverse==:object
    @test getproperty.(selected.mappings,:unit)==[1,2,4]
    @test all(m->m.remainder==(0,0),selected.mappings)
    @test last(selected.mappings)==(;unit=4,offset=(1,2),denominator=4,remainder=(0,0),cell=(0,0))
    @test last(at((12,6)).mappings).offset==(1,2) && last(at((12,6)).mappings).denominator==4
    @test !hasproperty(T.frozen_click_domain(obs,view,"e1",action,nothing),:grid_to_screen)
    @test T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(domain))))==domain
    original=view.regions.groups[view.regions.owner[5,5]]
    target=view.regions.groups[view.regions.owner[7,13]]
    step=Dict("action"=>action,"before_ref"=>"e1",
        "command_role"=>Dict("support"=>original,"before_ref"=>"e1"))
    contract=T.recorded_program_click(step).contract
    @test T.program_click_point(contract,target)==(12,6)
    @test T.program_click_point(contract,original)==(4,4)
    @test Set(h.action["x"] for h in T.program_click_bindings(step,[original,target]))==Set([4,12])
    for patch in (Dict("direction"=>"rotate"),Dict("denominator"=>0),Dict("denominator"=>true),
                  Dict("denominator"=>3),Dict("offset"=>Any[true,2]),Dict("offset"=>[1,4]),
                  Dict("geometry"=>"other"),Dict("appearance"=>"other"))
        @test isnothing(T.program_click_point(merge(contract,patch),target))
    end
    @test isnothing(T.grid_to_screen((3,2),2,(1,2),4))
    @test isnothing(T.grid_to_screen((3,2),2,(2,1),4))
    @test isnothing(T.grid_to_screen((63,0),4,(1,2),4))
    @test isnothing(T.grid_to_screen((3,2),0,(1,2),4))
    @test_throws ErrorException T.frozen_click_grid(view,"e1",action,[(action=Dict("id"=>6,"x"=>0,"y"=>64),)])
    if haskey(ENV,"TDDE_CLICK_GRID")
        prior=(;obs.game_id,obs.guid,obs.levels_completed,obs.available_actions,obs.state,
            frame=[[collect(row) for row in eachrow(frame)]])
        T.atomic_json(ENV["TDDE_CLICK_GRID"],(;prior,action,candidates,domain,contract))
    end
end
