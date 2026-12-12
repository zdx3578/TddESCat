using Test, TddESCat

@testset "同一起点的省略、正序和反序对照" begin
    T=TddESCat
    a,b,c=(6,1,0),(6,0,1),(6,1,1)
    for inverse in (false,true), n in 1:2
        order=inverse ? [b,a] : [a,b]
        sequence=[b,a,b,order[1:n]...]
        groups=collect(eachindex(sequence))
        accepts(commands,ids)=T.ordered_control_groups(commands,ids,n,inverse)
        @test accepts(sequence,groups)
        @test !accepts(sequence,[groups[1:end-1];1])
        @test_throws ErrorException accepts(sequence,[2;groups[2:end]])
        @test_throws ErrorException accepts(sequence[2:end],groups)
        for k in eachindex(sequence)
            inverse && n==1 && k==2 && continue # A is still unobserved in the reversed order.
            changed=copy(sequence)
            changed[k]=c
            @test_throws ErrorException accepts(changed,groups)
        end
    end
    @test_throws ErrorException T.ordered_control_groups(fill(a,5),1:5,2,true)
    @test T.ordered_control_groups(fill(a,5),1:5,2,false)
    status=T.ordered_control_status
    @test status(1,false,true,false,nothing)==(:pending,:ordered_control_unread)
    @test status(1,true,false,true,nothing)==(:resolved,:ordered_control_training_group)
    @test status(1,true,true,false,nothing)==(:resolved,:ordered_input_changed)
    @test status(1,true,true,true,nothing)==(:resolved,:ordered_input_observed)
    @test status(2,true,true,false,false)==(:resolved,:different_ordered_endpoint)
    @test status(2,true,true,false,true)==(:resolved,:same_ordered_endpoint)
end
