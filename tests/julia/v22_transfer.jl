module TransferChecks

using TddESCat, Test
const T=TddESCat
const V=T.V22Transfer

function sample(x;u=5,v=0)
    grid=fill(UInt8(v),12,12)
    grid[[4,8],x+1].=u
    grid
end

function train(ids,positions;u=5,v=0)
    h=V.History()
    for i in eachindex(ids)
        V.advance!(h,sample(positions[i];u,v),sample(positions[i+1];u,v),
                   "e$(i-1)","e$i",(ids[i],-1,-1))
    end
    h
end

function study()
    source=train([1,1,2,2,1],[3,4,5,4,3,4])
    @test length(source.atoms)==3
    @test source.atoms[1].row==(0,1,0,15,1)
    @test source.atoms[3].row==(0,0,2,15,3)
    other=train([4,4],[3,4,4])
    disputed=V.fit([source.atoms[1].row,other.atoms[1].row])
    @test disputed.conflicts==[2,1]
    @test only(disputed.table)[5]==0
    records=Dict("source-491"=>source.atoms,"target-old"=>other.atoms)
    games=["source-491","target-old"]
    sealed=V.seal("target-new",games,records;arm="sealed")
    empty=V.seal("target-new",games,records;arm="cold")
    @test isempty(empty.packet.sources) && isempty(empty.packet.table)
    @test length(sealed.packet.sources)==1 && only(sealed.packet.sources).family==V.family(first(games))
    @test length(sealed.packet.table)==2
    target=train([4],[6,7];u=9,v=2)
    member=only(target.recent)
    context=sample(7;u=9,v=2)
    choice=V.bind(member,member,context;table=sealed.packet.table)
    @test choice.value==1 && choice.status==1 && choice.blank==2 && choice.wrong==6
    @test choice.changes==[(7,3,9,2),(7,7,9,2),(8,3,2,9),(8,7,2,9)]
    @test V.bind(member,member,context;table=empty.packet.table).status==2
    @test V.bind(member,member,context;table=disputed.table).status==3
    @test V.bind(member,member,context;table=sealed.packet.table,live=false).status==9
    @test V.bind(member,only(source.recent),context;table=sealed.packet.table).status==6
    @test V.answer(member,15,sample(8;u=9,v=2))==1
    @test V.answer(member,15,context)==5
    @test isempty(V.observations(target,context,(1,-1,-1)))
    V.advance!(target,context,sample(6;u=9,v=2),"restart","e3",(4,-1,-1))
    @test isempty(target.atoms)
    mktempdir() do folder
        path=joinpath(folder,"prior.json")
        T.atomic_json(path,sealed.packet)
        digest=T.content_hash_file(path)
        @test V.load_prior(path,digest,"target-new").table==sealed.packet.table
        @test_throws ErrorException V.load_prior(path,digest,"other-version")
        @test_throws ErrorException V.load_prior(path,"wrong","target-new")
        for damage in ("source","future","table","move","arm","binding")
            packet=T.read_json(path)
            if damage=="source"
                packet["sources"][1]["family"]=V.family("target-old")
            elseif damage=="future"
                packet["after"]=false
            elseif damage=="table"
                push!(packet["table"],packet["table"][1])
            elseif damage=="move"
                packet["table"][1][4]=1
            elseif damage=="arm"
                packet["arm"]="cold"
            else
                packet["sources"][1]["action_id"]=4
            end
            @test_throws ErrorException V.validate(packet,"target-new")
        end
        open(path,"a") do stream
            println(stream)
        end
        @test_throws ErrorException V.load_prior(path,digest,"target-new")
    end
end

@testset "封存来源、真实目标见证与跨动作编号重绑" begin
    T.NativeActionCategory.with_backend(study,T.NativeActionCategory.contract())
end
end
