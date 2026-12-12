using Test, TddESCat

@testset "角色基数按角色去重，计数键保留独立的颜色来源" begin
    T=TddESCat
    profile(n)=(;roles=n)
    profiles=[profile(2),profile(2),profile(0),profile(3),nothing]
    @test T.separating_role_count(profiles,[1,2],[3,4])==2
    @test T.separating_role_count(profiles,[3],[1])==0
    for (p,n) in ((Int[],[3]),([1],Int[]),([1,3],[4]),([1],[2]),([5],[1]),([1],[5]))
        @test isnothing(T.separating_role_count(profiles,p,n))
    end
    for (membership,count_subject) in ((false,false),(false,true),(true,true))
        scope=T.RelationScope("algebra","rows","relations","roles","before")
        context=T.RelationEvaluation(scope,Dict{String,Int}(),1)
        role,color=T.BEFORE_ROLE_COLUMN,T.BEFORE_COLOR_COLUMN
        proof(detail)=T.relation_witness!(context,"literal",();detail)
        function atom(name,cols,rows)
            sources=Dict{Tuple,String}(r=>proof((name,r)) for r in rows)
            table=T.RelationTable(cols,scope,sources,true,true,true,proof((name,rows)))
            T.install_relation_atom!(context,name,table)
        end
        atom(membership ? "member-4" : "adjacent-4",[role,role],[("s","a"),("s","b")])
        atom("color-4",[role,color],[("s",0),("a",1),("a",2),("b",1)])
        count_subject && atom("count-domain-4",[role],[("s",)])
        observed=(;context,subjects=Dict(4=>"s"))
        input=T.observed_neighbor_profile(observed,4;membership)
        @test input.roles==2 && sum(input.counts)==3
        for n in 1:3
            sig=Dict{String,Any}("schema_version"=>3,"signature_id"=>"observed-guard-v1",
                "operators"=>Dict{String,Any}[],"sorts"=>Dict{String,Any}[])
            query=T.relation_condition!(sig,4,nothing;neighbor_count=n,membership,count_subject)
            compiled=T.prepare_relation_query(query.term,sig;slots=["SceneBefore"])
            @test T.relation_truth(compiled,observed,4).verdict==(n==2 ? T.proven : T.disproven)
        end
    end
    # Varying colour columns are recoverable through a selected role, with
    # a real collision if this distinction is deleted.
    rows=[("s","a",1),("s","b",2),("s","c",1)]
    keys=T.derive_ordered_count_keys(rows,3,[0],[1],(2,))
    @test keys.status==:lossless && keys.layout.determinant==(1,)
    @test only(keys.decoder.deletion).source==(1,2)
end
