using Test,TddESCat

@testset "外部知识限权、版本前提及实际读取的可逆依赖" begin
    T=TddESCat
    book=T.KnowledgeAdmissions()
    structure=(;law=:equal_rows,domain=:finite)
    source(kind=:theorem;version=1,acquired=2,parents=(),definition=structure,options...)=
        T.knowledge_source(kind,"registered/example",version,acquired,definition;
            premises=(:bound,:checked),inputs=(:cells,),output=:answer,parents,options...)
    theorem=source()
    count=Ref(0)
    function read(article;purpose=article.body.purpose,verify=_ -> (;bound=true,checked=true),at=3,
                  inputs=(:cells,),reader="consumer",output=:answer,refs=String[],groups=(),definition=structure)
        return T.read_knowledge!(book,article,definition,[1,1];purpose,reader,at,inputs,output,verify,reads=refs,groups) do data
            count[]+=1
            allequal(data)
        end
    end
    for altered in ((;version=true),(;kind=:advice,purpose=:deduction),
                    (;premises=()),(;definition="1"),(;groups=("q",)))
        bad=merge(theorem.body,altered)
        forged=(;body=bad,id="knowledge-source/"*T.response_digest(bad))
        @test_throws ArgumentError T.install_knowledge!(book,forged)
    end
    @test read(theorem).status==:changed_source
    @test T.install_knowledge!(book,theorem)==theorem.id==T.install_knowledge!(book,theorem)
    @test read(theorem;at=1).status==:future_source
    @test read(theorem;at=true).status==:future_source
    for use in (:control,:world,:question,:computation,:prior)
        @test read(theorem;purpose=use).status==:wrong_use
    end
    @test read(theorem;inputs=(:points,)).status==:wrong_use
    @test read(theorem;output=:control).status==:wrong_use
    for witnesses in ((;bound=true),(;bound=true,checked=false),(;bound=true,checked=1),
                      (;bound=true,checked=true,other=true))
        @test read(theorem;verify=_ -> witnesses).status==:missing_premise
    end
    @test read(theorem;definition=merge(structure,(domain=:open,))).status==:changed_source
    @test count[]==0
    used=read(theorem;refs=["condition"])
    @test used.status==:read && used.value
    @test used==read(theorem;refs=["condition"])
    @test used.receipt.id in book.index.readers["condition"]
    program=source(:program)
    advice=source(:advice)
    prior=source(:experience;groups=("a","b"),distance=1)
    for article in (program,advice,prior)
        T.install_knowledge!(book,article)
        @test read(article;purpose=:control).status==:wrong_use
    end
    @test read(program).status==:read && read(advice).status==:read
    @test read(prior).status==read(prior;groups=("a",)).status==:shared_source
    @test read(prior;groups=("",)).status==:missing_group
    @test read(prior;groups=("v","v")).status==:missing_group
    for (ref,cut) in ((advice.id,3),(read(advice).receipt.id,3),(read(program).receipt.id,3),
                      (used.receipt.id,2))
        @test_throws ArgumentError T.install_knowledge!(book,source(version=2,acquired=cut,parents=[ref]))
    end
    before=count[]
    function withdraw(q)
        T.invalidate_dependents!(book.index,["transient"])
        return (;bound=true,checked=true)
    end
    @test read(program;refs=["transient"],verify=withdraw).status==:withdrawn && count[]==before
    trial=read(prior;groups=("unseen",),refs=[used.receipt.id])
    @test trial.status==:read
    @test_throws ArgumentError T.install_knowledge!(book,source(version=2,parents=[used.receipt.id]))
    @test_throws ArgumentError T.install_knowledge!(book,source(acquired=1,version=2))
    @test_throws ArgumentError T.install_knowledge!(book,source(definition=(;law=:new)))
    @test_throws ArgumentError T.install_knowledge!(book,source(version=2,parents=["unknown"]))
    @test read(theorem).status==:read
    next=source(version=2,acquired=5)
    T.install_knowledge!(book,next)
    @test all(k->k in book.index.invalid,[theorem.id,used.receipt.id,trial.receipt.id])
    @test read(theorem).status==:changed_source
    @test read(next).status==:future_source
    @test read(next;at=5).status==:read
    @test read(prior;groups=("unseen",),refs=[used.receipt.id]).status==:withdrawn
    @test read(prior;groups=("unseen",)).status==:read
    @test read(advice).status==:read
    T.invalidate_dependents!(book.index,["a"])
    @test read(prior;groups=("unseen",)).status==:withdrawn
    @test_throws ArgumentError T.install_knowledge!(book,prior)
    @test_throws ArgumentError source(:experience)
    @test_throws ArgumentError source(:program;effect=:write)
    @test_throws ArgumentError source(:experience;groups=["a"],distance=true)
    @test_throws ArgumentError source(:unknown)
    @test_throws ArgumentError source(:program;acquired=false)
    @test_throws ArgumentError source(:theorem;version=0)
end
