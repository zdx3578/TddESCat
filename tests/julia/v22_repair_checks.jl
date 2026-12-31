# Recompile from the original syntax for the reference. The fast path must
# still test every occurrence and every previous answer for each challenge.
function original_counterexample(t)
    f=t.failure
    j=length(t.rows)
    f.row==j>1 && t.events[j]==f.event && f.issued<f.settled<=t.at || return false
    term=T.revision_term(T.Slot(0),f.ports)
    f.program==T.term_shape(term) && f.expected!=t.target[j] &&
        T.revision_prediction(term,t.rows[1:j-1],t.target[1:j-1],t.rows[j])==f.expected
end

@testset "one compilation per input width and ordered projection, no shared observations" begin
    table=T.repair_programs()
    specs=Set{Tuple}()
    for width in (3,5), ports in ([1],[2],[1,2],[2,1],[1,1])
        f=(;event="e3",row=3,ports,issued=4,settled=5,expected=2,
            program=T.term_shape(T.revision_term(T.Slot(0),ports)))
        a=zeros(Int,width)
        b=ones(Int,width)
        b[1]=0
        t=(;rows=[a,b,copy(b)],target=[1,2,3],at=6,events=["e1","e2","e3"],
            groups=["g1","g2","g3"],failure=f)
        @test original_counterexample(t)
        @test T.valid_repair(t,table)
        push!(specs,(width,Tuple(ports)))
        @test length(table)==length(specs)
        for c in (merge(t,(;target=[3,1,2])),merge(t,(;target=[1,2,2])),
                  merge(t,(;rows=[a,b,a])),merge(t,(;rows=[b,b,b])),
                  merge(t,(;events=["e1","e2","different"])),merge(t,(;at=4)),
                  merge(t,(;failure=merge(f,(;program=T.term_shape(T.Slot(0)))))),
                  merge(t,(;failure=merge(f,(;expected=9)))),
                  merge(t,(;failure=merge(f,(;issued=6)))))
            @test !original_counterexample(c)
            @test !T.valid_repair(c,table)
        end
        @test_throws DimensionMismatch T.valid_repair(merge(t,(;rows=[a,[b;0],b])),table)
        for i in 0:7
            rows=[[mod(i,3);fill((i>>j)&1,width-1)] for j in 0:2]
            u=merge(t,(;rows))
            @test T.valid_repair(u,table)==original_counterexample(u)
            @test T.fibre_candidate(u,table)==T.fibre_candidate(u)
            @test T.method_fibre_candidate(u,table)==T.method_fibre_candidate(u)
        end
        @test length(table)==length(specs)
    end
    @test isempty(T.repair_programs())
end
