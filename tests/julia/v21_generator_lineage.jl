using Test, TddESCat

@testset "冻结后代生成器，经独立原行回填、真实主调用、继承、重启和递归撤证" begin
    T=TddESCat
    wire(v)=T.parse_json(T.JSON.json(v))
    sources=Dict{String,String}()
    records=Dict{String,Any}()
    load(ref)=records[ref]
    function source(event,kind)
        sources[event]=event
        sources["pre-"*event]="pre-"*event
        rows=kind==:copy ? [[1],[1],[1]] : [[1],[1,2],[2,3]]
        m=(;event,family="numeric_guard",receipt=(;scope="public"),reads=["pre-"*event],
            proof=T.minimal_distinction_cover(rows),pairs=[[(0,Int(i in row)) for i in 1:3] for row in rows])
        return (;definition=T.response_digest(m),material=m)
    end
    epoch(l,invalid=Set())=T.active_lineage(load,l,sources,invalid,"scope")
    function window(l,n,inputs;parent=n==1 ? nothing : "w$(n-1)")
        active=epoch(l)
        scope=(;game="scope",window="w$n",revision=false,cutoff="end$n")
        interventions=wire([(;discovery=(;sources=inputs))])
        proposal=T.propose_cover_revision(T.revision_materials((),interventions),sources,scope;lineage=active)
        transfer=T.compare_live_revision(load,l,active,sources,Set(),"scope",interventions)
        generator=(;version=3,parent=active.generator.definition,active=T.lineage_material(active),
            proposal,probe=(;status=:missing_knowledge),transfer)
        # A program consuming these original, distinct strategies cannot
        # change the returned source-specific requirements.
        needs=[(;action=Dict("id"=>i)) for i in 1:3]
        strategies=[(;event="s$i",menu=m) for (i,m) in enumerate(([2,3],[2,3],[3]))]
        found=T.discover_preservation(nothing,needs,strategies;generator=active.generator,method_pairs=true)
        problems=[(;cohort="main",needs,strategies,found.result...)]
        methods=[(;cohort="main",found.audit)]
        record=wire((;id=scope.window,game=scope.game,phase="settled",frozen=false,source_sequence=n*5,
            raw_cutoff=scope.cutoff,revision=false,cognition=(;open=Dict()),interventions,
            discovery=(;version=5,sources=[],generator,learning="insufficient_sources",methods),
            preservation_problems=problems,previous_record=parent))
        records[scope.window]=record
        return (;active,proposal,transfer,found)
    end
    receipts=NamedTuple[]
    function stage(l,n;invalid=Set(),ref="w$n",sequence=n*5+1,save=true)
        event=wire((;event_id="trigger$sequence",action=(;id=1),sequence,version_refs=(;game="scope")))
        tx=T.stage_cover_revisions(load,l,ref,event,sources,invalid)
        save && push!(receipts,(;before=l,after=tx.next,ref,event,invalid=sort!(String[invalid...]),tx.results))
        return tx.next
    end
    initial=Dict{String,String}()
    a,b=source("a",:copy),source("b",:copy)
    first_run=window(initial,1,[a,b])
    @test first_run.proposal.status==:proposed && first_run.transfer.status==:no_independent_target
    offered=stage(initial,1)
    @test epoch(offered)==T.original_lineage()
    blocked=wire([(;discovery=(;sources=[a]))])
    @test T.compare_live_revision(load,offered,epoch(offered),sources,Set(),"scope",blocked).status==:no_independent_target
    cmp=window(offered,2,[source("c",:copy)])
    @test cmp.transfer.status==:fewer_rows && [r.supplied for r in cmp.transfer.arms]==[3,1,3]
    @test cmp.found.audit.execution.generator==first_run.found.audit.execution.generator
    t=records["w2"]["discovery"]["generator"]["transfer"]
    original=deepcopy(t)
    t["arms"][2]["supplied"]=0
    @test isempty(epoch(stage(offered,2;save=false)).claims)
    merge!(t,deepcopy(original))
    issued=stage(offered,2)
    @test epoch(issued).claims==[first_run.proposal.id]
    id=first_run.proposal.id
    adoption=T.parse_json(issued["adopt/"*id])
    claim=T.parse_json(issued["claim/"*id])
    validate()=T.lineage_permission(issued,T.original_lineage(),claim,records["w1"],records["w2"],
        adoption["record"],adoption["claimed"],adoption["sequence"],id,adoption["definition"])
    @test validate()
    for name in (claim["record"],claim["claimed"],adoption["record"],adoption["claimed"],id)
        push!(claim["reads"],name)
        @test !validate()
        pop!(claim["reads"])
    end
    for name in (adoption["record"],adoption["claimed"])
        push!(t["target"]["reads"],name)
        @test !validate()
        @test isempty(epoch(stage(offered,2;save=false)).claims)
        @test isempty(epoch(issued).claims)
        pop!(t["target"]["reads"])
    end
    mutated=copy(issued)
    mutated["adopt/alias"]=pop!(mutated,"adopt/"*id)
    @test isempty(epoch(mutated).claims)
    for (field,value) in (("claimed",claim["claimed"]),("sequence",true),("sequence",10))
        changed=copy(adoption)
        changed[field]=value
        @test isempty(epoch(merge(issued,Dict("adopt/"*id=>T.JSON.json(changed)))).claims)
    end
    @test validate()
    # A serialized status cannot replace the independent trial on restart.
    t["arms"][2]["supplied"]=0
    @test isempty(epoch(issued).claims)
    merge!(t,deepcopy(original))
    proof=records["w2"]
    proof["frozen"]=true
    @test isempty(epoch(issued).claims)
    proof["frozen"]=false
    inputs=pop!(proof["interventions"])
    @test isempty(epoch(issued).claims)
    push!(proof["interventions"],inputs)
    @test epoch(issued).claims==[first_run.proposal.id]
    @test stage(issued,2;save=false)==issued
    @test isempty(epoch(issued,Set(["c"])).claims)
    inherited=window(issued,3,[source("d",:subset),source("e",:subset)])
    @test inherited.active.generator==first_run.proposal.child
    @test inherited.proposal.status==:proposed && inherited.proposal.parent==inherited.active.generator.definition
    @test inherited.proposal.child.body.rule.version==1 && inherited.active.generator.body.rule.version==2
    @test inherited.found.audit.execution.generator==first_run.proposal.child
    @test inherited.found.result==first_run.found.result
    @test any(r->r.mode==:learned && length(r.minima)==2,inherited.found.audit.execution.calls)
    @test T.propose_cover_revision(wire([source("f",:copy).material,source("g",:copy).material]),sources,
        (;game="scope");lineage=epoch(issued)).status==:no_extension
    pending=stage(issued,3)
    nextcmp=window(pending,4,[source("h",:subset)])
    @test nextcmp.transfer.status==:fewer_rows && [r.supplied for r in nextcmp.transfer.arms]==[3,2,3]
    second=stage(pending,4)
    restored=Dict{String,String}(wire(second))
    child=window(restored,5,NamedTuple[])
    @test child.active.claims==[first_run.proposal.id,inherited.proposal.id]
    # The child cannot use a proposal drafted before its parent's adoption.
    order=records["w3"]["source_sequence"]
    records["w3"]["source_sequence"]=adoption["sequence"]-1
    @test epoch(restored).claims==[first_run.proposal.id]
    records["w3"]["source_sequence"]=order
    @test epoch(restored).claims==child.active.claims
    @test child.found.audit.execution.generator==inherited.proposal.child
    @test child.found.result==first_run.found.result
    @test any(r->r.mode==:learned && length(r.minima)==1,child.found.audit.execution.calls)
    ok=stage(restored,5)
    @test epoch(ok,Set(["pre-h"])).claims==[first_run.proposal.id]
    retired=stage(ok,5;invalid=Set(["pre-a"]),sequence=27)
    @test epoch(retired)==T.original_lineage()
    @test isempty(T.current_cover_revisions(retired,Set()))
    @test length(last(receipts).results)==4
    if haskey(ENV,"TDDE_LINEAGE_CASES")
        T.atomic_json(ENV["TDDE_LINEAGE_CASES"],(;records,groups=sources,receipts))
    end
end
