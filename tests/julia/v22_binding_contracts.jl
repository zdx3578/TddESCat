module BindingContracts
using Test, TddESCat
const T=TddESCat
const F=T.FactorUses
const N=T.NativeActionCategory
restore(x)=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(x))))

function snap(i;phase=:after)
    (;prefix="e$i",phase,at=i,anchor="e1",permissions=["e$j" for j in 1:i],
        menu=(),build="v",catalog="c",protection=(),generation=1)
end

# The two teachers use distinct program ports. There is no operand from
# the outcomes; the held out result is independent of the taught table.
function school(parent,at,role,rows;extra=false)
    function sample(labels)
        left,right=T.binding_pair_view(labels).inputs
        truth=role==2 ? left : right
        n=length(labels)
        inputs=BitVector[trues(n),left,falses(n),right,falses(n)]
        extra && push!(inputs,truth)
        view=(;phase="before",domain=(n,1),headers=ones(Int,length(inputs)),
            roles=collect(eachindex(inputs)),inputs,complete=true)
        T.relation_example(view,1,truth)
    end
    before=(;at,roots=["e$at"],sample=sample(rows))
    later=(;at=at+2,roots=["e$(at+2)"],sample=sample([0]))
    old=F.initial_mask(before.sample.view)
    replacement=NamedTuple[merge(only(old),(;port=role))]
    (;parent,old,replacement,training=[before],issued=at+1,settled=at+2,holdout=later,predecessor=old)
end

function exercise(left,right;extra=false)
    k=T.OnlineKnowledge()
    book=T.GeneratedRoutes.Memory(anchor="e1")
    x=(;images=[[1],[2],[1],[1]],paths=["a","b","c","d"],sites=[1])
    schema=T.semantic_hash((ones(Int,5),"before",x.paths[2],x.paths[2:end]))
    a=school("p",3,2,left;extra)
    b=school("q",7,4,right;extra)
    @test T.induce_relation_editor(a,b).status==:unbound
    teach(w)=F.evolve!(k,book,w,(;schema,id=w.parent,extension=nothing),nothing,String[])
    @test teach(a).reason=="source"
    request=teach(b)
    @test request.state=="binding"
    @test_throws ErrorException F.binding_step!(k,restore(book),merge(snap(11),(;at=7)))
    tampered=restore(book)
    first(F.binding_jobs(tampered)).a.training[1].sample.truth[1] ⊻= true
    @test_throws ErrorException F.binding_step!(k,tampered,snap(11))
    (;a,b,k,book,x,schema,request)
end

function equal_class()
    (;k,book,schema)=exercise([1,3],[1,2,3])
    p=F.binding_step!(k,book,snap(9);budget=1)
    @test p.state=="pending" && !isnothing(p.proof.continuation)
    book=restore(book)
    q=F.binding_step!(k,book,snap(11);budget=65536)
    @test q.state=="generated"
    cert=q.proof.certificate
    @test length(q.graphs)==3 && cert.classes==[[1,2,3]]
    @test cert.values==fill(0xa5a84ac9,3) && isempty(cert.splits)
    @test cert.owners==[1,2,3] && cert.agreement==0xffffffff
    @test (q.proof.tested,q.proof.classes,q.proof.aliases)==(3902,584,3320)
    @test isempty(F.disputes(book,schema))
    @test only(book.stats[F.EDITS*schema].chain).id==q.link.id
end

function different_classes()
    (;k,book,schema,x)=exercise([1],[2])
    q=F.binding_step!(k,book,snap(11))
    @test q.state=="ambiguous" && isnothing(q.link)
    cert=q.proof.certificate
    @test cert.classes==[[1],[2,3]] && only(cert.splits).rows==[3]
    @test !haskey(book.stats,F.EDITS*schema)
    book=restore(book)
    s=snap(6;phase=:before)
    r=(;id="fresh",definition=x,binding="new",origins=String[])
    preview(r)=F.preview_edit(book,r,2,s,12,k.dependencies.invalid;work=T.joint_workspace(k),prefix=nothing)
    @test isempty(preview(merge(r,(;origins=["e7"]))).distinctions)
    neutral=merge(x,(;images=[[1],[2],[2],[1]]))
    @test only(preview(merge(r,(;definition=neutral))).distinctions).guaranteed==0
    step=preview(r)
    ask=only(step.distinctions)
    @test ask.guaranteed==1 && ask.cases==[1] && ask.masks==[[true],[false]]
    trial=only(F.chosen_distinctions([r],[(;edits=[step,step])]))
    @test F.settle_distinction!(k,book,snap(13),trial,[2],"e3").state=="overlap"
    @test_throws ErrorException F.settle_distinction!(k,book,snap(15),trial,[2],"g15")
    altered=deepcopy(trial)
    altered.q.masks[1][1]=false
    @test_throws ErrorException F.settle_distinction!(k,book,snap(13),altered,[2],"g13")
    for colour in (1,2)
        saved=deepcopy(k)
        source=restore(book)
        final=F.settle_distinction!(saved,source,snap(13),trial,[colour],"g13")
        @test final.state=="generated" && final.kept==[3-colour]
        @test final.link.through==13 && step.id in final.link.parents && "g13" in final.link.roots
        @test isempty(F.disputes(source,schema))
        chain=source.stats[F.EDITS*schema].chain
        view=F.mask_view(x,2)
        replay(at)=T.reconstruct_editors(chain,view,F.initial_mask(view);at,parent="fresh4",
            roots=["later"],invalid=saved.dependencies.invalid)
        @test replay(13).status==:chronology && replay(14).value==[colour==2]
        T.invalidate_dependents!(saved.dependencies,("g13",))
        @test final.link.id in saved.dependencies.invalid && replay(14).status==:withdrawn
    end
end

function conflicting()
    for added in (false,true)
        (;k,book,schema)=exercise([1,2],[1,2];extra=added)
        q=F.binding_step!(k,book,snap(11))
        @test q.state=="reading" && q.core==[(1,1),(2,1)]
        @test length(q.proof.before.conflicts)==2 && q.proof.before.checked==2
        if added
            @test q.proof.role==6 && q.proof.after.checked==4 && isempty(q.proof.after.conflicts)
            @test only(F.binding_jobs(book)).ports==[6]
            altered=restore(book)
            empty!(only(F.binding_jobs(altered)).ports)
            @test_throws ErrorException F.binding_step!(k,altered,snap(13))
            result=F.binding_step!(k,restore(book),snap(13))
            @test result.state=="generated"
            cert=result.proof.certificate
            @test cert.ports==[6] && isnothing(cert.language) && isnothing(cert.target) &&
                isempty(cert.values) && isempty(cert.splits) && isnothing(cert.agreement)
        else
            @test isnothing(q.proof.role) && q.proof.before==q.proof.after
            @test isempty(F.binding_jobs(book)) && !haskey(book.stats,F.EDITS*schema)
        end
    end
end

@testset "程序同义、可达异答和缺失读数的独立结算" begin
    N.with_backend(N.contract()) do
        equal_class()
        different_classes()
        conflicting()
    end
end
end
