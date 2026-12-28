module V22ReaderRuntime
using TddESCat, Test
const T=TddESCat
const A=T.AdjacentEffects
const N=T.NativeActionCategory
include(joinpath(@__DIR__,"../bench/v22_response_fixture.jl"))

N.with_backend(N.contract()) do
    @testset "同一绑定的点击读数只限制有保持见证的竞争变化" begin
        function trial(color;split=false)
            k=T.OnlineKnowledge()
            m=A.Memory(solve=N.solve)
            initial=fill(UInt8(9),6,7)
            initial[2:3,3].=1
            initial[2,4]=7
            split && (initial[2,2]=7)
            after=copy(initial); after[2:3,3].=0
            for (i,(x,image)) in enumerate(((3,after),(1,initial)))
                root=observation("s$i",nothing,initial,Dict("id"=>0),2i-1)
                step=observation("e$i","s$i",image,Dict("id"=>6,"x"=>x,"y"=>1),2i)
                record!(k,root,step)
            end
            frame=circshift(initial,(1,1))
            frame[3,5]=color
            entry=observation("u",nothing,frame,Dict("id"=>0),5)
            prefix=T.prepare_response_prefix!(m,k,entry,Dict();locked=false)
            decision=T.ranked_public_actions(k,entry.observation,[0],Dict{T.PublicActionKey,Int}(),1;
                role_points=prefix.points)
            assigned=T.admit_response_roles(prefix,m,k,entry,decision,1)
            report=T.freeze_response_domain(assigned,decision.ranked)
            pack(t)=(;before=t.sample.before_id,event=t.sample.event_id,command=T.action_key(t.action),
                prior=collect.(eachrow(t.sample.before)),after=collect.(eachrow(t.sample.after)))
            (;report,history=pack.(k.trials),frame=collect.(eachrow(frame)),
                candidates=[(;row.action) for row in decision.ranked])
        end
        samples=[trial(7),trial(9),trial(0),trial(7;split=true)]
        for (sample,status,witness) in zip(samples,(:change,:hold,:unknown,:split),((1,0),(2,0),(0,0),(1,2)))
            joint=sample.report.joint
            @test joint.version==2 && sample.report.counts["contact_uses"]==1
            @test only(joint.contacts)==(;slot=1,color=Int(sample.frame[3][5]),status,witness)
            @test length(sample.report.offers)==Int(status!==:hold)
            @test length(joint.rejected)==Int(status===:hold)
            @test isempty(only(joint.proofs).core)==(status!==:hold)
        end
        # Relearn the same public program after a duplicate, then an
        # opposing receipt. Retraction must re-enable the narrower image.
        site=(0,0)
        index=(;records=[(;prior=fill(UInt8(v),1,1),change=(;command=(6,0,0))) for v in (9,9,7,9)])
        examples=[A.RoleExample(i,site,(6,0,0),0,[v,1]) for (i,v) in enumerate((1,1,0,0))]
        function fit(examples)
            role=(;examples,pattern=[(0,0,1),(0,1,1)])
            A.contact_image(A.ACTIVE_QUOTIENT[],index,role)
        end
        split=fit(examples)
        @test split.ids==[1,3,4]
        @test split.ids[collect(split.proof.witness)]==[1,4]
        restored=fit(examples[1:3])
        @test restored.proof.witness==(0,0) && restored.ids==[1,3]
        @test restored.labels[restored.proof.table]==[false,true]
        isempty(ARGS) || T.atomic_json(only(ARGS)*".contact",samples)
    end
    @testset "真实签发前的同距反例、生成程序、冻结与竞争贡献" begin
        k=T.OnlineKnowledge()
        m=A.Memory(solve=N.solve)
        initial=fill(UInt8(9),6,7)
        initial[2:3,3].=1
        after=copy(initial); after[2:3,3].=0
        for (i,(x,image)) in enumerate(((3,after),(1,initial)))
            root=observation("s$i",nothing,initial,Dict("id"=>0),2i-1)
            step=observation("e$i","s$i",image,Dict("id"=>6,"x"=>x,"y"=>1),2i)
            record!(k,root,step)
        end
        shifted=observation("u",nothing,circshift(initial,(1,1)),Dict("id"=>0),5)
        prefix=T.prepare_response_prefix!(m,k,shifted,Dict();locked=false)
        @test prefix.stamp.settled==2 && (4,2) in prefix.points
        @test prefix.plan.counts[:reader_uses]==1
        decision=T.ranked_public_actions(k,shifted.observation,[0],Dict{T.PublicActionKey,Int}(),1;
            role_points=prefix.points)
        assigned=T.admit_response_roles(prefix,m,k,shifted,decision,1)
        report=T.freeze_response_domain(assigned,decision.ranked)
        @test hasproperty(prefix.plan.projection,:translations) && report.translation_review===1
        # The two changed members agree on one positive command and
        # reject the same hold. Keep both members when sharing the column.
        @test report.joint.order==[1] && isempty(report.joint.rejected)
        @test only(report.joint.proofs)==(;anchor=1,selected=[1],unknown=Int[],core=Int[])
        @test [report.counts[s] for s in ("joint_members","joint_commands","joint_columns",
            "joint_computations","joint_uses")]==[2,2,1,1,1]
        @test report.reading_review.version===1
        @test only(report.reading_review.rows).extra==[(1,2)]
        @test_throws ErrorException A.competing_cuts(only(prefix.plan.offers).role,Int[],1)
        @test_throws ErrorException A.competing_cuts(only(prefix.plan.offers).role,[1,1],1)
        p=only(report.programs)
        @test p.axes==["generated"] && ["offsets"] in p.alternatives
        @test p.obstruction==(1,2) && p.reader.definitions==29
        @test !isempty(p.reader.policies)
        contract=only(assigned.allowed)
        frame=last(shifted.observation.frames)
        claim=T.operational_claim(m.quotient.responses,contract,frame,shifted.observation.available_actions,0)
        @test claim.command==(6,4,2) && claim.opponent==(6,2,2)
        @test claim.targets==[(3,2,1,0),(3,3,1,0)]
        if !isempty(ARGS)
            pack(t)=(;before=t.sample.before_id,event=t.sample.event_id,command=T.action_key(t.action),
                 prior=collect.(eachrow(t.sample.before)),after=collect.(eachrow(t.sample.after)))
            T.atomic_json(only(ARGS),(;report,history=pack.(k.trials),
                frame=collect.(eachrow(frame)),candidates=[(;row.action) for row in decision.ranked]))
        end
        # The winning service keeps the offered command and all of the
        # legal opposing rows, in original order and without duplicates.
        for mutation in ((;command=claim.opponent),(;admitted=false),(;positive=0),(;negative=99),
                         (;origin=(0,0)),(;group=contract.row.group+1),(;basis=:unbound),
                         (;priority=ntuple(_->-1,7)),(;experiment=:verified))
            bad=merge(contract,(;row=merge(contract.row,mutation)))
            @test_throws ErrorException T.operational_claim(m.quotient.responses,bad,frame,
                                                            shifted.observation.available_actions,0)
        end
        push!(contract.offer.negative,first(contract.offer.negative))
        duplicate=merge(contract,(;row=merge(contract.row,(;negative=length(contract.offer.negative)))))
        @test_throws ErrorException T.operational_claim(m.quotient.responses,duplicate,frame,
                                                        shifted.observation.available_actions,0)
        pop!(contract.offer.negative)
        # Multiple admissible opponents cannot be silently reduced
        # to the first one, even if its command remains legal.
        initial_again=observation("s3",nothing,initial,Dict("id"=>0),7)
        other=observation("e3","s3",initial,Dict("id"=>6,"x"=>1,"y"=>1),8)
        record!(k,initial_again,other)
        next_entry=observation("u2",nothing,circshift(initial,(1,1)),Dict("id"=>0),9)
        fresh=A.Memory(solve=N.solve)
        active=T.prepare_response_prefix!(fresh,k,next_entry,Dict();locked=false)
        approved=T.admit_response_roles(active,fresh,k,next_entry,decision,1)
        both=only(approved.allowed)
        @test length(both.offer.negative)==2
        function commit(offer)
            T.operational_claim(fresh.quotient.responses,offer,frame,next_entry.observation.available_actions,0)
        end
        @test commit(both).negative==both.offer.negative
        pop!(both.offer.negative)
        shortened=merge(both,(;row=merge(both.row,(;negative=1))))
        @test_throws ErrorException commit(shortened)
        # The first policy has a plausible answer off the observed row.
        # A second explanation has no support there. No mandatory click.
        role=contract.offer.role
        disputed=(-1,-3)
        family=A.read_role_points(A.ACTIVE_QUOTIENT[],role.pattern,role.reader,[(1,0),(-1,0),disputed])
        @test family[(1,0)].code!=family[(-1,0)].code
        @test family[disputed].refs[1]!=0 && !isempty(family[disputed].missing)
        @test isempty(family[disputed].word) && family[disputed].code==0
        @test family[disputed].unshared>family[disputed].shared
        higher=circshift(initial,(2,1))
        @test isnothing(A.apply_role(A.ACTIVE_QUOTIENT[],role,higher,(3,3),(6,2,0)))
        # Withdrawing a future binding must fail before issuing a command.
        e=contract.offer
        delete!(e.role.reader.observed,(e.command[2]-e.origin[1],e.command[3]-e.origin[2]))
        @test_throws ErrorException T.operational_claim(m.quotient.responses,contract,frame,shifted.observation.available_actions,0)
    end
end
end
