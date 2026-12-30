module FiniteProofRoots
using Test,TddESCat
const T=TddESCat
const N=T.NativeActionCategory
source(name,step,rows)=(;at=step,before="b/"*name,event=name,rows)
ask(k,id,at=4)=T.apply_finite!(k,id,"typed","new",at,"b4",(2,-1,-1),[1],[1])
facts(k,id)=k.constructions.demands[k.constructions.capabilities[id].question].evidence
restore(x)=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(x))))
@testset "重开后逐项核对有限能力的来源时点、原行和证明归属" begin
    N.with_backend(N.contract()) do
        sig=T.finite_signature([2],[1],[1],[[2,1,0,1,1,0]])
        k=T.OnlineKnowledge()
        a=source("A",1,[[0,0]])
        b=source("B",2,[[1,1]])
        id=T.construct_finite!(k,sig,"typed",[a,b]).definition
        cap=k.constructions.capabilities[id]
        @test length(cap.dependencies)==2
        valid=ask(k,id)
        @test valid.status==:read && valid.value==[1]
        @test ask(restore(k),id)==valid
        for change in (:row,:at,:event,:path,:part,:omitted,:unpost_event,:unpost_part,
                       :remove_requirement,:remove_source,:article,:reseal,:rename)
            other=restore(k)
            records=facts(other,id)
            changed=other.constructions.capabilities[id]
            left,right=changed.dependencies
            l=other.dependencies.owners[left]
            r=other.dependencies.owners[right]
            if change==:row
                records["B"].rows[1][end]=0
            elseif change==:at
                records["B"]=merge(records["B"],(;at=1))
            elseif change==:event
                records["B"]=merge(records["B"],(;event="unpaid"))
            elseif change==:path
                l.origin.proof_paths[1]=copy(only(r.origin.proof_paths))
            elseif change==:part
                other.dependencies.owners[left]=r
            elseif change==:unpost_event
                delete!(other.dependencies.readers["A"],left)
            elseif change==:unpost_part
                delete!(other.dependencies.readers[left],changed.support)
            elseif change==:remove_requirement
                empty!(other.dependencies.owners[changed.support].reads)
            elseif change==:remove_source
                empty!(l.reads)
            elseif change==:article
                body=merge(changed.article.body,(;acquired=0))
                article=merge(changed.article,(;body))
                other.constructions.capabilities[id]=merge(changed,(;article))
            elseif change==:reseal
                row=merge(records["B"],(;at=1))
                records["B"]=merge(row,(;stamp=T.finite_receipt_stamp(row)))
            elseif change==:rename
                other.dependencies.owners[changed.article.id]=r
            else
                pop!(changed.dependencies)
            end
            paid=length(other.constructions.capability_uses)
            @test_throws ErrorException ask(other,id,5)
            @test length(other.constructions.capability_uses)==paid
        end
        # No caller owns the installed interface or the payment rows.
        a.rows[1][2]=1
        sig.operations[1][end]=1
        @test ask(k,id)==valid
    end
end
end
