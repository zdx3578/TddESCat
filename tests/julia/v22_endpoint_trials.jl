using Test, Random

# Independent reference: enumerate only small products, including
# interleaved origins and equal answers in different coordinate systems.
function endpoint_reference(E,book,input,history)
    scan=E.QuotientBindingScan(input)
    candidates=NamedTuple[]
    for rule in E.bound_quotients(book,scan,:endpoint)
        item=E.instantiate_quotient(rule,scan)
        isnothing(item) || push!(candidates,item)
    end
    confirmed=filter(candidates) do item
        yes,no=get(history,item.identity,(0,0))
        yes>0 && no==0
    end
    conflict=!allequal(item.result for item in candidates)
    (;candidates,confirmed,conflict)
end

@testset "整幅商按独立程序结算，签发的每条证明和逐一展开相同" begin
    E=Effects
    rng=MersenneTwister(733)
    db=E.QuotientTrials()
    history=Dict{Any,Tuple{Int,Int}}()
    f=alias_case(E,3,4)
    # Distinct aliases of the same first coordinate have separate credit.
    col=f.choices[1][1][3].column
    push!(f.choices[1],(1,2,E.QuotientAxis((:previous_kind,:identity,0),Any[col...],col)))
    for i in 1:28
        frame=i%3==0 ? rand(rng,UInt8[1,1,2,3],1,12) : ones(UInt8,1,12)
        input=E.QuotientInput((1,-1,-1),(1,-1,-1),(1,0),1,1,frame)
        book=E.QuotientCatalog()
        E.keep_quotient_block!(book,:screen,f.choices,f.proof,f.args...)
        # Relative -1 maps to screen 0. A different untested edit still
        # blocks commitment, without consuming earlier positive judgments.
        b=i%4==0 ? 9 : 7
        answers=[E.Edit[(-1,0,1,b)],E.Edit[(-1,0,1,8)]]
        E.keep_quotient_block!(book,:member,f.choices,f.proof,answers,f.args[2:end]...)
        ctx=(;trials=db,counts=Dict{Symbol,Int}())
        ref=endpoint_reference(E,book,input,history)
        old=(length(db),length(db.alphabet))
        compact=E.predict_endpoints(db,book,E.QuotientBindingScan(input))
        @test old==(length(db),length(db.alphabet))
        @test length(compact.candidates)==length(ref.candidates)
        @test length(compact.confirmed)==length(ref.confirmed)
        @test compact.conflict==ref.conflict
        @test compact.admitted==(!isempty(ref.confirmed) && !ref.conflict)
        @test compact.edits==(compact.admitted ? first(ref.confirmed).result : E.Edit[])
        @test E.endpoint_command_read(compact.confirmed)==E.endpoint_command_read(ref.confirmed)
        @test E.endpoint_invented(compact.confirmed)==E.endpoint_invented(ref.confirmed)
        actual=E.Edit[(0,0,1,i%5==0 ? 9 : 7)]
        E.settle_endpoint_trials!(ctx,compact.candidates,actual)
        for item in ref.candidates
            yes,no=get(history,item.identity,(0,0))
            valid=item.result==actual
            history[item.identity]=(yes+valid,no+!valid)
        end
        # Settlement must not retroactively alter the pre-action audience.
        signature(x)=(x.identity,x.result,x.support,x.rule.dependencies)
        @test map(signature,E.endpoint_witnesses(compact.confirmed))==map(signature,ref.confirmed)
        @test length(db)==length(history)
        @test all(get(db,id,nothing)==counts for (id,counts) in history)
        @test get(ctx.counts,:confirmations,0)==count(x->x.result==actual,ref.candidates)
        @test get(ctx.counts,:refutations,0)==count(x->x.result!=actual,ref.candidates)
        @test ctx.counts[:invented_candidates]==count(x->any(E.is_invented_read,x.rule.axes),ref.candidates)
    end
end

@testset "空坐标、按键许可、撤证和未发生竞争分别保留" begin
    E=Effects
    db=E.QuotientTrials()
    input=E.QuotientInput((1,-1,-1),(1,-1,-1),(0,0),1,1,ones(UInt8,1,3))
    book=E.QuotientCatalog()
    proof=(;classes=[1,1],table=[1],witness=(0,0))
    args=([E.Edit[]],BitSet(),["p","q"],[1,1])
    E.keep_quotient_block!(book,:screen,E.QuotientChoices(),proof,args...)
    rule=only(E.bound_quotients(book,E.QuotientBindingScan(input)))
    id=E.instantiate_quotient(rule,input).identity
    db[id]=(1,0)
    prior=E.predict_endpoints(db,book,E.QuotientBindingScan(input))
    @test prior.admitted && isempty(prior.edits) && !E.endpoint_command_read(prior.confirmed)
    @test only(E.endpoint_witnesses(prior.confirmed)).identity==id
    @test_throws ErrorException (db[id]=(0,0))
    alt=alias_case(E,1,3)
    col=alt.choices[1][1][3].column
    alt.choices[1][1]=(1,1,E.QuotientAxis((:current_kind,:identity,0),Any[col...],col))
    E.keep_quotient_block!(book,:screen,alt.choices,alt.proof,alt.args...)
    rival=E.predict_endpoints(db,book,E.QuotientBindingScan(input))
    @test rival.conflict && !rival.admitted && length(rival.confirmed)==1
    db[id]=(1,1)
    r=E.bound_quotients(book,E.QuotientBindingScan(input),:endpoint)
    db[E.instantiate_quotient(r[2],input).identity]=(1,0)
    applied=E.predict_endpoints(db,book,E.QuotientBindingScan(input))
    @test length(applied.confirmed)==1 && E.endpoint_command_read(applied.confirmed)
    @test !E.endpoint_invented(applied.confirmed)
    @test only(E.endpoint_witnesses(prior.confirmed)).identity==id
end

@testset "十亿条整幅读法不展开，改变一个读数仅反驳命中行" begin
    E=Effects
    ctx=(;trials=E.QuotientTrials(),counts=Dict{Symbol,Int}())
    f=alias_case(E,5,64)
    book=E.QuotientCatalog()
    E.keep_quotient_block!(book,:screen,f.choices,f.proof,f.args...)
    frame=ones(UInt8,1,320)
    input=E.QuotientInput((1,-1,-1),(2,-1,-1),(0,0),1,1,frame)
    predict()=E.predict_endpoints(ctx.trials,book,E.QuotientBindingScan(input))
    a=predict()
    @test length(a.candidates)==64^5 && length(a.candidates.products)==1
    @test isempty(a.confirmed) && isempty(ctx.trials.alphabet)
    E.settle_endpoint_trials!(ctx,a.candidates,E.Edit[(0,0,1,7)])
    b=predict()
    @test length(ctx.trials)==length(b.confirmed)==64^5 && b.admitted
    @test ctx.counts[:confirmations]==64^5
    frame[1,2]=99
    c=predict()
    @test length(c.confirmed)==63*64^4
    E.settle_endpoint_trials!(ctx,c.candidates,E.Edit[])
    frame[1,2]=1
    d=predict()
    @test length(d.confirmed)==64^4 && d.admitted
    @test ctx.counts[:refutations]==63*64^4
    @test length(ctx.trials)==64^5 && isempty(ctx.trials.flat)
end
