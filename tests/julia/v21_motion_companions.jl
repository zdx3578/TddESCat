using Test,TddESCat

@testset "从平移两端恢复同行变化，排除不相连、冲突、已消费与遮挡" begin
    T=TddESCat
    # The anchor moves right while another colour switches sides.
    function scene(x,right;tick=0)
        out=zeros(UInt8,7,16)
        out[3:4,x].=3
        out[3:4,x+(right ? 1 : -1)].=4
        out[4,x+(right ? 2 : -2)]=4
        out[7,1:tick].=5
        return out
    end
    a,b=scene(3,true),scene(9,false;tick=1)
    c,d=scene(5,true;tick=2),scene(11,false;tick=2)
    main=(;kind="translation",mode="move",box=(4,2,1,2,3),support=["x"],
        writes=T.ResponseWrite[(4,2,3,0),(4,3,3,0),(10,2,0,3),(10,3,0,3)])
    trial(id,first,last)=(;event_id=id,before=first,after=last,left=T.response_index!(IdDict(),first))
    source=trial("x",a,b)
    function apply(rows=[source],frame=c;parts=NamedTuple[main])
        T.motion_companion!(parts,rows,frame)
        return filter(p->p.kind=="companion",parts)
    end
    extra=only(apply())
    @test extra.sources==["x"] && extra.parent==1
    @test sort([main.writes;extra.writes])==T.response_edits(c,d)
    @test isempty(apply([source],c;parts=NamedTuple[main,main]))
    @test isempty(apply([source],c;parts=NamedTuple[main,(;kind="clock",writes=extra.writes[1:1])]))
    @test isempty(apply(NamedTuple[]))
    obstacle=copy(c)
    obstacle[3,10]=8
    @test isempty(apply([source],obstacle))
    missing=copy(b)
    missing[4,7]=0
    @test isempty(apply([trial("x",a,missing)]))
    pair=merge(main,(support=["x","y"],))
    @test only(apply([source,trial("y",c,d)],c;parts=NamedTuple[pair])).writes==extra.writes
    swapped=copy(d)
    swapped[4,9]=0
    swapped[3,9]=4
    @test isempty(apply([source,trial("y",c,swapped)],c;parts=NamedTuple[pair]))
end
