using Test,TddESCat

@testset "在线及恢复检查点保留同一诊断、方法和发布合同" begin
    T=TddESCat
    for amount in (nothing,0,true,-1,32), frozen in (true,false)
        options=isnothing(amount) ? Dict() : Dict("max_ordinary_actions"=>amount)
        @test T.observation_version((;execution=options),frozen)==(frozen ? 0 : amount===32 ? 9 : 6)
        @test T.receipt_guard_version((;execution=options),frozen)==Int(!frozen && amount===32)
    end
    for frozen in (false,true)
        session=Dict{String,Any}("frozen"=>frozen,"unified_cognition_version"=>1,
            "scoped_use_version"=>T.SCOPED_USE_VERSION,"dispatch_inventory_version"=>1,
            "metered_motion_version"=>1,"motion_experiment_version"=>2,
            "goal_probability_version"=>1,"self_diagnosis_version"=>3,"preservation_feedback_version"=>1,
            "method_pair_version"=>T.METHOD_PAIR_VERSION,"generator_lineage_version"=>T.GENERATOR_LINEAGE_VERSION,
            "cover_modifier_version"=>T.COVER_MODIFIER_VERSION,"recursive_discovery_version"=>7,
            "window_effect_reference_version"=>1)
        projected=merge(session,Dict("quotient_path_version"=>1))
        @test T.cognitive_run_protocol(projected,frozen).quotient_path_version===1
        for change in (Dict("scoped_use_version"=>4),Dict("quotient_path_version"=>true),
                       Dict("quotient_path_version"=>2))
            @test_throws ErrorException T.cognitive_run_protocol(merge(projected,change),frozen)
        end
        member=merge(session,Dict("member_observer_version"=>1,"confirmation_source_version"=>T.CONFIRMATION_SOURCE_VERSION))
        if frozen
            @test_throws ErrorException T.cognitive_run_protocol(member,frozen)
        else
            phase=merge(session,Dict("source_route_version"=>1,"phase_route_version"=>1,
                "action_effect_task_version"=>1,"effect_invention_version"=>1))
            plan=T.cognitive_run_protocol(phase,false)
            ticket=T.cognitive_run_record(plan,(;generator=1),nothing,nothing,nothing)
            @test T.checked_recovery_protocol(phase,ticket,false)==plan
            carried=merge(phase,Dict("window_carry_version"=>1,"request_order_version"=>1))
            ordered=T.cognitive_run_protocol(carried,false)
            @test ordered.window_carry_version==1
            retry=merge(carried,Dict("window_carry_version"=>2))
            plan2=T.cognitive_run_protocol(retry,false)
            saved2=T.cognitive_run_record(plan2,(;generator=1),nothing,nothing,nothing)
            @test T.checked_recovery_protocol(retry,saved2,false)==plan2
            @test_throws ErrorException T.checked_recovery_protocol(carried,saved2,false)
            guarded=merge(retry,Dict("window_carry_version"=>3))
            plan3=T.cognitive_run_protocol(guarded,false)
            saved3=T.cognitive_run_record(plan3,(;generator=1),nothing,nothing,nothing)
            @test T.checked_recovery_protocol(guarded,saved3,false)==plan3
            @test_throws ErrorException T.checked_recovery_protocol(retry,saved3,false)
            @test_throws ErrorException T.checked_recovery_protocol(guarded,saved2,false)
            @test_throws ErrorException T.cognitive_run_protocol(merge(retry,Dict("window_carry_version"=>4)),false)
            delivered=T.cognitive_run_record(ordered,(;generator=1),nothing,nothing,nothing)
            @test T.checked_recovery_protocol(carried,delivered,false)==ordered
            @test_throws ErrorException T.checked_recovery_protocol(phase,delivered,false)
            @test_throws ErrorException T.checked_recovery_protocol(carried,ticket,false)
            for change in (Dict("request_order_version"=>0),Dict("window_carry_version"=>true),
                           Dict("self_diagnosis_version"=>2),Dict("recursive_discovery_version"=>5))
                @test_throws ErrorException T.cognitive_run_protocol(merge(carried,change),false)
            end
            indexed=merge(phase,Dict("join_pair_version"=>3))
            indexed_plan=T.cognitive_run_protocol(indexed,false)
            indexed_proof=T.cognitive_run_record(indexed_plan,(;generator=1),nothing,nothing,nothing)
            @test T.checked_recovery_protocol(indexed,indexed_proof,false)==indexed_plan
            @test_throws ErrorException T.checked_recovery_protocol(phase,indexed_proof,false)
            @test_throws ErrorException T.checked_recovery_protocol(indexed,ticket,false)
            edit=merge(phase,Dict("read_generation_version"=>1,"confirmation_source_version"=>T.CONFIRMATION_SOURCE_VERSION))
            version=T.cognitive_run_protocol(edit,false)
            state=(;generator=1,read_generation=T.read_generation_journal(),confirmations=(;seen=Dict()))
            grant=T.cognitive_run_record(version,state,nothing,nothing,nothing)
            measured=merge(edit,Dict("read_factor_version"=>1))
            priced_reads=T.cognitive_run_protocol(measured,false)
            bill=T.cognitive_run_record(priced_reads,state,nothing,nothing,nothing)
            @test T.checked_recovery_protocol(measured,bill,false)==priced_reads
            aware=merge(measured,Dict("read_opportunity_version"=>1))
            screened=T.cognitive_run_protocol(aware,false)
            accepted=merge(state,(;read_generation=T.bind_read_generation(aware,nothing)))
            receipt=T.cognitive_run_record(screened,accepted,nothing,nothing,nothing)
            @test T.checked_recovery_protocol(aware,receipt,false)==screened
            @test_throws ErrorException T.checked_recovery_protocol(aware,bill,false)
            @test_throws ErrorException T.checked_recovery_protocol(measured,receipt,false)
            @test_throws ErrorException T.checked_recovery_protocol(aware,merge(receipt,(;state)),false)
            @test_throws ErrorException T.bind_read_generation(measured,receipt)
            @test_throws ErrorException T.cognitive_run_protocol(merge(edit,Dict("read_opportunity_version"=>1)),false)
            for bad in (true,-1,2)
                @test_throws ErrorException T.cognitive_run_protocol(merge(measured,Dict("read_opportunity_version"=>bad)),false)
            end
            @test_throws ErrorException T.checked_recovery_protocol(measured,grant,false)
            @test_throws ErrorException T.checked_recovery_protocol(edit,bill,false)
            @test_throws ErrorException T.cognitive_run_protocol(merge(phase,Dict("read_factor_version"=>1)),false)
            for bad in (true,-1,2)
                @test_throws ErrorException T.cognitive_run_protocol(merge(edit,Dict("read_factor_version"=>bad)),false)
            end
            @test T.checked_recovery_protocol(edit,grant,false)==version
            motion=merge(edit,Dict("effect_transport_version"=>1))
            live=T.cognitive_run_protocol(motion,false)
            proof=T.cognitive_run_record(live,state,nothing,nothing,nothing)
            @test live.effect_transport_version===1
            @test T.checked_recovery_protocol(motion,proof,false)==live
            branches=merge(motion,Dict("phase_branch_version"=>1))
            branch_protocol=T.cognitive_run_protocol(branches,false)
            @test branch_protocol.phase_branch_version===1
            cert=T.cognitive_run_record(branch_protocol,state,nothing,nothing,nothing)
            @test T.checked_recovery_protocol(branches,cert,false)==branch_protocol
            @test_throws ErrorException T.checked_recovery_protocol(motion,cert,false)
            @test_throws ErrorException T.checked_recovery_protocol(branches,proof,false)
            for version in (true,2)
                @test_throws ErrorException T.cognitive_run_protocol(merge(branches,Dict("phase_branch_version"=>version)),false)
            end
            @test_throws ErrorException T.checked_recovery_protocol(edit,proof,false)
            @test_throws ErrorException T.checked_recovery_protocol(motion,grant,false)
            changed=merge(motion,Dict("effect_transport_version"=>2))
            @test T.cognitive_run_protocol(changed,false).effect_transport_version===2
            @test_throws ErrorException T.checked_recovery_protocol(changed,proof,false)
            moved=merge(motion,Dict("effect_transport_version"=>3))
            shift=T.cognitive_run_protocol(moved,false)
            @test shift.effect_transport_version===3
            receipt=T.cognitive_run_record(shift,state,nothing,nothing,nothing)
            @test T.checked_recovery_protocol(moved,receipt,false)==shift
            @test_throws ErrorException T.checked_recovery_protocol(changed,receipt,false)
            selected=merge(motion,Dict("effect_transport_version"=>4))
            current=T.cognitive_run_protocol(selected,false)
            @test current.effect_transport_version===4
            @test_throws ErrorException T.checked_recovery_protocol(selected,receipt,false)
            record=T.cognitive_run_record(current,state,nothing,nothing,nothing)
            @test T.checked_recovery_protocol(selected,record,false)==current
            @test_throws ErrorException T.checked_recovery_protocol(moved,record,false)
            projected=merge(motion,Dict("effect_transport_version"=>5))
            v5=T.cognitive_run_protocol(projected,false)
            @test v5.effect_transport_version===5
            @test_throws ErrorException T.checked_recovery_protocol(projected,record,false)
            projected_record=T.cognitive_run_record(v5,state,nothing,nothing,nothing)
            @test T.checked_recovery_protocol(projected,projected_record,false)==v5
            @test_throws ErrorException T.checked_recovery_protocol(selected,projected_record,false)
            temporal=merge(motion,Dict("effect_transport_version"=>6))
            v6=T.cognitive_run_protocol(temporal,false)
            @test v6.effect_transport_version===6
            temporal_record=T.cognitive_run_record(v6,state,nothing,nothing,nothing)
            @test T.checked_recovery_protocol(temporal,temporal_record,false)==v6
            repair=merge(temporal,Dict("phase_branch_version"=>2))
            recovered=T.cognitive_run_protocol(repair,false)
            @test recovered.phase_branch_version===2
            journal=T.cognitive_run_record(recovered,state,nothing,nothing,nothing)
            @test T.checked_recovery_protocol(repair,journal,false)==recovered
            @test_throws ErrorException T.cognitive_run_protocol(repair,true)
            @test_throws ErrorException T.checked_recovery_protocol(repair,temporal_record,false)
            @test_throws ErrorException T.checked_recovery_protocol(merge(temporal,Dict("phase_branch_version"=>1)),journal,false)
            @test_throws ErrorException T.checked_recovery_protocol(projected,temporal_record,false)
            @test_throws ErrorException T.checked_recovery_protocol(temporal,projected_record,false)
            for (k,v) in (("confirmation_source_version",0),("effect_transport_version",true),
                    ("effect_transport_version",7),("effect_invention_version",0))
                @test_throws ErrorException T.cognitive_run_protocol(merge(motion,Dict(k=>v)),false)
            end
            @test_throws ErrorException T.checked_recovery_protocol(phase,grant,false)
            @test_throws ErrorException T.checked_recovery_protocol(edit,ticket,false)
            @test_throws ErrorException T.cognitive_run_protocol(merge(phase,Dict("read_generation_version"=>1)),false)
            @test_throws ErrorException T.cognitive_run_protocol(merge(edit,Dict("read_generation_version"=>true)),false)
            old_phase=merge(phase,Dict("phase_route_version"=>0))
            @test_throws ErrorException T.checked_recovery_protocol(old_phase,ticket,false)
            @test_throws ErrorException T.cognitive_run_protocol(phase,true)
            for (k,v) in (("source_route_version",0),("phase_route_version",true),("effect_invention_version",0))
                @test_throws ErrorException T.cognitive_run_protocol(merge(phase,Dict(k=>v)),false)
            end
            price=merge(member,Dict("member_pair_version"=>1))
            priced=T.cognitive_run_protocol(price,false)
            priced_run=T.cognitive_run_record(priced,(;generator=1,membership=T.member_journal()),nothing,nothing,nothing)
            @test T.checked_recovery_protocol(price,priced_run,false)==priced
            @test_throws ErrorException T.checked_recovery_protocol(member,priced_run,false)
            @test_throws ErrorException T.cognitive_run_protocol(merge(member,Dict("member_pair_version"=>true)),false)
            @test_throws ErrorException T.cognitive_run_protocol(merge(session,Dict("member_pair_version"=>1)),false)
            paid=merge(member,Dict("member_checkpoint_version"=>1))
            protocol=T.cognitive_run_protocol(paid,false)
            pv=T.cognitive_run_record(protocol,(;generator=1,membership=T.member_journal()),nothing,nothing,nothing)
            @test T.checked_recovery_protocol(paid,pv,false)==protocol
            @test_throws ErrorException T.checked_recovery_protocol(member,pv,false)
            for base in (session,member)
                @test_throws ErrorException T.cognitive_run_protocol(merge(base,Dict("member_checkpoint_version"=>true)),false)
            end
            @test_throws ErrorException T.cognitive_run_protocol(merge(session,Dict("member_checkpoint_version"=>1)),false)
            reviewed=merge(member,Dict("member_review_version"=>1))
            revision=merge(reviewed,Dict("member_revision_version"=>1,"member_checkpoint_version"=>1,
                "member_pair_version"=>1))
            upgraded=T.cognitive_run_protocol(revision,false)
            fresh=T.cognitive_run_record(upgraded,(;generator=1,membership=T.member_journal(;review=1,revision=1)),
                nothing,nothing,nothing)
            @test T.checked_recovery_protocol(revision,fresh,false)==upgraded
            @test_throws ErrorException T.checked_recovery_protocol(reviewed,fresh,false)
            scalar=merge(revision,Dict("cardinality_request_version"=>1))
            ext=T.cognitive_run_protocol(scalar,false)
            live=T.cognitive_run_record(ext,(;generator=1,
                membership=T.member_journal(;review=1,revision=1,cardinality=1)),nothing,nothing,nothing)
            @test T.checked_recovery_protocol(scalar,live,false)==ext
            gated=merge(scalar,Dict("cardinality_gate_version"=>1))
            gc=T.cognitive_run_protocol(gated,false)
            owners=T.member_journal(;review=1,revision=1,cardinality=1,gates=1)
            guarded=T.cognitive_run_record(gc,(;generator=1,membership=owners),nothing,nothing,nothing)
            @test T.checked_recovery_protocol(gated,guarded,false)==gc
            @test_throws ErrorException T.checked_recovery_protocol(gated,live,false)
            @test_throws ErrorException T.checked_recovery_protocol(scalar,guarded,false)
            @test_throws ErrorException T.cognitive_run_protocol(merge(revision,Dict("cardinality_gate_version"=>1)),false)
            @test_throws ErrorException T.cognitive_run_protocol(merge(scalar,Dict("cardinality_gate_version"=>true)),false)
            @test_throws ErrorException T.cognitive_run_protocol(gated,true)
            @test_throws ErrorException T.with_member_router(()->nothing,gated,false,live)
            covered=merge(scalar,Dict("component_key_version"=>1))
            contract=T.cognitive_run_protocol(covered,false)
            bound=T.cognitive_run_record(contract,(;generator=1,
                membership=T.member_journal(;review=1,revision=1,cardinality=1)),nothing,nothing,nothing)
            @test T.checked_recovery_protocol(covered,bound,false)==contract
            @test_throws ErrorException T.checked_recovery_protocol(covered,live,false)
            @test_throws ErrorException T.checked_recovery_protocol(scalar,bound,false)
            @test_throws ErrorException T.component_key_protocol(covered,true)
            @test_throws ErrorException T.component_key_protocol(merge(covered,Dict("member_revision_version"=>0)),false)
            for wrong in (true,false,nothing,2,-1,1.0)
                @test_throws ErrorException T.component_key_protocol(merge(covered,Dict("component_key_version"=>wrong)),false)
            end
            @test_throws ErrorException T.checked_recovery_protocol(revision,live,false)
            @test_throws ErrorException T.checked_recovery_protocol(scalar,fresh,false)
            @test_throws ErrorException T.cognitive_run_protocol(merge(scalar,Dict("member_revision_version"=>0)),false)
            @test_throws ErrorException T.cognitive_run_protocol(merge(scalar,Dict("cardinality_request_version"=>true)),false)
            for field in ("member_checkpoint_version","member_pair_version","member_review_version")
                @test_throws ErrorException T.cognitive_run_protocol(merge(revision,Dict(field=>0)),false)
            end
            @test_throws ErrorException T.cognitive_run_protocol(merge(revision,Dict("member_revision_version"=>true)),false)
            active=T.cognitive_run_protocol(reviewed,false)
            packet=T.cognitive_run_record(active,(;generator=1,membership=T.member_journal(;review=1)),nothing,nothing,nothing)
            @test T.checked_recovery_protocol(reviewed,packet,false)==active
            @test_throws ErrorException T.checked_recovery_protocol(member,packet,false)
            @test_throws ErrorException T.cognitive_run_protocol(merge(session,Dict("member_review_version"=>1)),false)
            @test_throws ErrorException T.cognitive_run_protocol(merge(member,Dict("member_review_version"=>true)),false)
            route=T.cognitive_run_protocol(member,frozen)
            sample=T.cognitive_run_record(route,(;generator=1,membership=T.member_journal()),nothing,nothing,nothing)
            @test T.checked_recovery_protocol(member,sample,false)==route
            @test_throws ErrorException T.checked_recovery_protocol(member,merge(sample,(;state=(;generator=1,))),false)
            @test_throws ErrorException T.checked_recovery_protocol(session,sample,false)
            @test_throws ErrorException T.cognitive_run_protocol(merge(member,Dict("confirmation_source_version"=>0)),false)
        end
        @test_throws ErrorException T.cognitive_run_protocol(merge(member,Dict("member_observer_version"=>true)),frozen)
        p=T.cognitive_run_protocol(session,frozen)
        @test p.goal_probability_version===1
        paid=merge(session,Dict("paid_check_version"=>1,"source_capability_version"=>1))
        @test T.cognitive_run_protocol(paid,frozen).paid_check_version===1
        for (field,bad) in (("paid_check_version",true),("paid_check_version",2),
                ("source_capability_version",0),("scoped_use_version",1))
            @test_throws ErrorException T.cognitive_run_protocol(merge(paid,Dict(field=>bad)),frozen)
        end
        timing=merge(session,Dict("response_operator_version"=>T.RESPONSE_OPERATOR_VERSION,
            "timing_effect_version"=>T.TIMING_EFFECT_VERSION))
        @test T.cognitive_run_protocol(timing,frozen).timing_effect_version===1
        for (field,bad) in (("response_operator_version",49),("timing_effect_version",true),
                ("timing_effect_version",2))
            @test_throws ErrorException T.cognitive_run_protocol(merge(timing,Dict(field=>bad)),frozen)
        end
        tasks=merge(timing,Dict("action_effect_task_version"=>1))
        @test T.cognitive_run_protocol(tasks,frozen).action_effect_task_version===1
        invention=merge(tasks,Dict("effect_invention_version"=>1))
        @test T.cognitive_run_protocol(invention,frozen).effect_invention_version===1
        @test_throws ErrorException T.cognitive_run_protocol(merge(timing,Dict("effect_invention_version"=>1)),frozen)
        @test_throws ErrorException T.cognitive_run_protocol(merge(tasks,Dict("effect_invention_version"=>true)),frozen)
        @test_throws ErrorException T.cognitive_run_protocol(merge(tasks,Dict("action_effect_task_version"=>true)),frozen)
        origin=merge(timing,Dict("timing_origin_version"=>1))
        @test T.cognitive_run_protocol(origin,frozen).timing_origin_version===1
        for (field,wrong) in (("timing_effect_version",0),("timing_origin_version",true),
                ("timing_origin_version",0),("timing_origin_version",2))
            @test_throws ErrorException T.cognitive_run_protocol(merge(origin,Dict(field=>wrong)),frozen)
        end
        probe=merge(timing,Dict("primitive_probe_version"=>1,"timing_probe_version"=>1))
        if frozen
            @test_throws ErrorException T.cognitive_run_protocol(probe,true)
        else
            @test T.cognitive_run_protocol(probe,false).timing_probe_version===1
        end
        for (field,wrong) in (("primitive_probe_version",0),("timing_effect_version",0),
                ("timing_probe_version",true),("timing_probe_version",0))
            @test_throws ErrorException T.cognitive_run_protocol(merge(probe,Dict(field=>wrong)),frozen)
        end
        application=merge(session,Dict("motion_application_version"=>1))
        if frozen
            @test_throws ErrorException T.cognitive_run_protocol(application,true)
        else
            @test T.cognitive_run_protocol(application,false).motion_application_version===1
            alternatives=merge(application,Dict("motion_application_version"=>2,"source_route_version"=>1,
                "motion_priority_version"=>1))
            @test T.cognitive_run_protocol(alternatives,false).motion_application_version===2
            cut="8/motion-selected"
            edit=merge(alternatives,Dict("withdraw_scoped_use"=>cut))
            sealed=T.cognitive_run_protocol(edit,false)
            @test sealed.withdraw_scoped_use==cut
            @test sealed.scoped_use_version==T.SCOPED_USE_VERSION
            @test T.cognitive_run_protocol(merge(edit,Dict("scoped_use_version"=>5)),false).scoped_use_version==5
            @test T.cognitive_run_protocol(merge(edit,Dict("scoped_use_version"=>4)),false).withdraw_scoped_use==cut
            @test_throws ErrorException T.cognitive_run_protocol(merge(edit,Dict("scoped_use_version"=>3)),false)
            cursor=T.cognitive_run_record(sealed,(generator=1,),nothing,nothing,nothing)
            @test T.checked_recovery_protocol(edit,cursor,false)==sealed
            @test_throws ErrorException T.checked_recovery_protocol(alternatives,cursor,false)
            @test_throws ErrorException T.checked_recovery_protocol(merge(edit,Dict("withdraw_scoped_use"=>"8/motion-both")),cursor,false)
            @test_throws ErrorException T.cognitive_run_protocol(merge(edit,Dict("motion_application_version"=>1)),false)
            @test_throws ErrorException T.cognitive_run_protocol(merge(edit,Dict("withdraw_click_sequence"=>5)),false)
            @test_throws ErrorException T.cognitive_run_protocol(merge(alternatives,Dict("motion_priority_version"=>0)),false)
            strategy=merge(session,Dict("policy_evidence_version"=>1,"source_route_version"=>1))
            @test T.cognitive_run_protocol(strategy,false).policy_evidence_version===1
            for (key,value) in (("policy_evidence_version",true),("policy_evidence_version",2),("source_route_version",0))
                @test_throws ErrorException T.cognitive_run_protocol(merge(strategy,Dict(key=>value)),false)
            end
        end
        priority=merge(application,Dict("motion_priority_version"=>1,"source_route_version"=>1,
            "withhold_motion_priority_sequence"=>8))
        if frozen
            @test_throws ErrorException T.cognitive_run_protocol(priority,true)
        else
            actual=T.cognitive_run_protocol(priority,false)
            @test actual.motion_priority_version===1 && actual.withhold_motion_priority_sequence===8
            for (key,value) in (("motion_priority_version",true),("source_route_version",0),
                    ("motion_application_version",0),("withhold_motion_priority_sequence",true),
                    ("withhold_motion_priority_sequence",0),("withhold_motion_grant_sequence",6),
                    ("withhold_regulation_sequence",3),("withdraw_click_sequence",4))
                @test_throws ErrorException T.cognitive_run_protocol(merge(priority,Dict(key=>value)),false)
            end
        end
        for (key,bad) in (("motion_application_version",true),("motion_application_version",2),
                          ("motion_experiment_version",1))
            @test_throws ErrorException T.cognitive_run_protocol(merge(application,Dict(key=>bad)),frozen)
        end
        select=merge(session,Dict("count_capability_version"=>1,"count_pair_version"=>T.COUNT_PAIR_VERSION,
                                  "source_route_version"=>1,"unclaimed_version"=>T.UNCLAIMED_VERSION))
        if frozen
            @test_throws ErrorException T.cognitive_run_protocol(select,true)
        else
            proof=T.cognitive_run_protocol(select,false)
            @test proof.count_capability_version===proof.source_route_version===1
            @test proof.unclaimed_version===9
            @test T.cognitive_run_protocol(merge(select,Dict("unclaimed_version"=>8)),false).unclaimed_version===8
            @test T.cognitive_run_protocol(merge(select,Dict("unclaimed_version"=>7)),false).unclaimed_version===7
            @test T.cognitive_run_protocol(merge(select,Dict("unclaimed_version"=>6)),false).unclaimed_version===6
            @test T.cognitive_run_protocol(merge(select,Dict("unclaimed_version"=>5)),false).unclaimed_version===5
            @test T.cognitive_run_protocol(merge(select,Dict("unclaimed_version"=>4)),false).unclaimed_version===4
            @test T.cognitive_run_protocol(merge(select,Dict("unclaimed_version"=>3)),false).unclaimed_version===3
            active=merge(select,Dict("regulation_experiment_version"=>1,"operator_monitor_version"=>1))
            @test T.cognitive_run_protocol(active,false).regulation_experiment_version===1
            for (key,value) in (("unclaimed_version",2),("operator_monitor_version",0),("regulation_experiment_version",true))
                @test_throws ErrorException T.cognitive_run_protocol(merge(active,Dict(key=>value)),false)
            end
            @test !hasproperty(T.cognitive_run_protocol(merge(select,Dict("unclaimed_version"=>2)),false),:unclaimed_version)
            for (k,bad) in (("unclaimed_version",true),("unclaimed_version",10),("source_route_version",0),
                            ("source_route_version",true),("count_capability_version",true),
                            ("count_pair_version",0),("motion_experiment_version",1))
                @test_throws ErrorException T.cognitive_run_protocol(merge(select,Dict(k=>bad)),false)
            end
        end
        @test_throws ErrorException T.cognitive_run_protocol(merge(session,Dict("goal_probability_version"=>2)),frozen)
        reader=merge(session,Dict("cover_reader_version"=>T.COVER_READER_VERSION))
        @test T.cognitive_run_protocol(reader,frozen).cover_reader_version===1
        receipt=merge(reader,Dict("receipt_guard_version"=>1))
        if frozen
            @test_throws ErrorException T.cognitive_run_protocol(receipt,frozen)
        else
            @test T.cognitive_run_protocol(receipt,false).receipt_guard_version===1
            derived=merge(receipt,Dict("reader_derivation_version"=>1))
            @test T.cognitive_run_protocol(derived,false).reader_derivation_version===1
            for bad in (true,0,2)
                @test_throws ErrorException T.cognitive_run_protocol(merge(derived,Dict("reader_derivation_version"=>bad)),false)
            end
        end
        @test_throws ErrorException T.cognitive_run_protocol(merge(receipt,Dict("receipt_guard_version"=>true)),frozen)
        @test_throws ErrorException T.cognitive_run_protocol(merge(receipt,Dict("cover_reader_version"=>0)),frozen)
        for (k,v) in (("cover_reader_version",true),("cover_reader_version",2),
                      ("generator_lineage_version",0),("recursive_discovery_version",6))
            @test_throws ErrorException T.cognitive_run_protocol(merge(reader,Dict(k=>v)),frozen)
        end
        newer=merge(session,Dict("method_factor_version"=>T.METHOD_FACTOR_VERSION))
        @test T.cognitive_run_protocol(newer,frozen).method_factor_version==2
        @test T.cognitive_run_protocol(merge(session,Dict("method_factor_version"=>1)),frozen).method_factor_version==1
        @test_throws ErrorException T.cognitive_run_protocol(merge(session,Dict("method_factor_version"=>3)),frozen)
        state=(;unified_cognition_version=1,generator=Dict{String,String}(),pending=["q"])
        jobs=(;inflight="source")
        original=T.cognitive_run_record(p,state,jobs,nothing,nothing;diagnosis_final=true)
        @test p.enforce_ordinary_closure===!frozen
        @test T.checked_recovery_protocol(session,original,frozen)===p
        @test_throws ErrorException T.checked_recovery_protocol(newer,original,frozen)
        @test_throws ErrorException T.checked_recovery_protocol(session,original,!frozen)
        for key in keys(session)
            @test_throws ErrorException T.checked_recovery_protocol(delete!(copy(session),key),original,frozen)
        end
        for key in (keys(p)...,:diagnosis_final,:intervention)
            partial=Base.structdiff(original,NamedTuple{(key,)}((nothing,)))
            @test_throws ErrorException T.checked_recovery_protocol(session,partial,frozen)
        end
        for task in ("intervention","settlement","maintenance","reset")
            work=task=="intervention" ? (;stage=:event_fit) : nothing
            run=T.cognitive_run_record(p,state,jobs,nothing,work;recovery=task)
            @test T.checked_recovery_protocol(session,run,frozen)===p
            @test run.state===original.state && run.jobs===original.jobs && run.intervention===work
            @test !run.diagnosis_final && run.recovery==task
        end
        mktempdir() do root
            T.with_run(joinpath(root,"restore")) do store
                blob(previous)=T.write_blob(store,codeunits(T.JSON.json((previous_record=previous,))))
                cursor=blob(nothing)
                state.generator["cursor"]=cursor
                head=blob(cursor)
                manifest=Dict("self_diagnosis"=>Dict("record"=>head))
                @test isnothing(T.verify_recovery_cursor(store,manifest,original))
                @test_throws ErrorException T.verify_recovery_cursor(store,Dict(),original)
                state.generator["cursor"]=repeat("a",64)
                @test_throws ErrorException T.verify_recovery_cursor(store,manifest,original)
            end
        end
    end
end

@testset "用原会话重建数值搜索的读者、工作和缓存边界" begin
    T=TddESCat
    session=Dict{String,Any}("numeric_guard_cover_version"=>1,"count_expression_reads_version"=>1,
        "numeric_relevance_version"=>1,"numeric_role_demand_version"=>1,"count_branch_demand_version"=>1,
        "meter_activation_version"=>3,"count_guard_plan_version"=>1,"count_partition_version"=>1,
        "count_plan_version"=>1,"count_pair_version"=>T.COUNT_PAIR_VERSION,"typed_output_revalidation_version"=>2,
        "joint_count_reads_version"=>1,"count_dependency_version"=>2,"session_execution_version"=>1,
        "guard_attribution_version"=>1,"guard_repair_cover_version"=>1)
    function sample()
        f=T.ScalarFrontier()
        T.observe_numeric!(f,"e",7,6,(;slots=Dict("r"=>0),features=Dict("width"=>1,"length"=>59,"value"=>-18)))
        return f
    end
    @test length(sample().literals)==3
    function use_context()
        @test isnothing(T.OPERATION_RECEIPTS[])
        @test T.NUMERIC_RELEVANCE[] && T.COUNT_EXPRESSION_READS[] && T.NUMERIC_ROLE_DEMAND[]
        @test T.COUNT_BRANCH_DEMAND[] && T.COUNT_GUARD_PLAN[] && T.COUNT_PARTITION[]
        @test T.NUMERIC_GUARD_COVER[] && T.GUARD_ATTRIBUTION[] && T.GUARD_REPAIR_COVER[]
        @test T.JOINT_COUNT_READS_VERSION[]==1 && T.REVALIDATE_TYPED_OUTPUT_HEAD[]
        @test isempty(T.NUMERIC_TRIAL_PROJECTIONS[])
        T.NUMERIC_TRIAL_PROJECTIONS[]["sample"]=1
        return sample(),T.EFFECT_DEFINITION_MEMO[]
    end
    a,m=T.with_session_learning(use_context,session,false)
    b,n=T.with_session_learning(use_context,session,false)
    @test isempty(a.literals) && isempty(b.literals)
    @test T.numeric_meaning(T.advanced_numeric_frontier(a,40))==T.numeric_meaning(T.advanced_numeric_frontier(b,40))
    @test m!==n
    @test !T.NUMERIC_RELEVANCE[] && isnothing(T.NUMERIC_TRIAL_PROJECTIONS[])
    @test_throws ErrorException T.with_session_learning(()->error("halt"),session,false)
    @test !T.NUMERIC_GUARD_COVER[] && isnothing(T.EFFECT_DEFINITION_MEMO[])
    @test_throws ErrorException T.with_session_learning(sample,merge(session,Dict("numeric_relevance_version"=>0)),false)
    p=T.cognitive_run_protocol(session,false)
    state=(;generator=Dict{String,String}())
    run=T.cognitive_run_record(p,state,nothing,nothing,nothing)
    @test T.checked_recovery_protocol(session,run,false)==p
    @test_throws ErrorException T.checked_recovery_protocol(merge(session,Dict("guard_attribution_version"=>0)),run,false)
end

@testset "普通派发与穿插取证沿用同一会话协议，未读计算没有产物" begin
    T=TddESCat
    session=Dict{String,Any}(k=>1 for k in (T.DISPATCH_SELECTORS...,T.LEARNING_SELECTORS...))
    merge!(session,Dict("action_object_contract_version"=>6,"control_components_version"=>2,
        "recursive_discovery_version"=>7,"role_binding_version"=>4,"history_input_carrier_version"=>2,
        "history_projection_version"=>2,"frozen"=>false))
    function register(s=session;frozen=false,unfinished=Dict("c"=>true,"a"=>true))
        T.register_dispatch!(Dict{String,Any}("before_ref"=>"b"),s,frozen;unfinished)
    end
    ordinary=register(;unfinished=nothing)
    isolated=register()
    @test !haskey(ordinary,"isolated_probe")
    @test isolated["isolated_probe"].unfinished==["a","c"]
    @test isolated["isolated_probe"].before=="b"
    @test all(k->isolated[k]==ordinary[k]==session[k],(T.DISPATCH_SELECTORS...,T.LEARNING_SELECTORS...))
    @test all(k->!haskey(isolated,k),T.ISOLATED_READER_OUTPUTS)
    @test isempty(isolated["family_searches"]) && isempty(isolated["role_readout_scopes"])
    choice=(;action=Dict("id"=>2),source=:experiment,question="q",control=false)
    record=merge(isolated,Dict("command_id"=>"c1","action"=>choice.action,"adopted_proofs"=>[]))
    ticket=T.receipt_dispatch_inputs(record,"digest","b",nothing,choice)
    @test all(k->ticket.decision_record[k]==ordinary[k],(T.DISPATCH_SELECTORS...,T.LEARNING_SELECTORS...))
    @test_throws "Different dispatch mode" register(;frozen=true)
    @test_throws "no open work" register(;unfinished=Dict())
    @test_throws "Invalid dispatch selector" register(merge(session,Dict("count_pair_version"=>true)))
    @test_throws "Unsupported dispatch contract" register(merge(session,Dict("temporal_input_version"=>-1)))
    frozen=register(merge(session,Dict("frozen"=>true));frozen=true)
    @test all(k->!haskey(frozen,k),T.LEARNING_SELECTORS)
    @test !haskey(frozen,"role_readout_scopes")
    haskey(ENV,"TDDE_ISOLATED_PROBE") && T.atomic_json(ENV["TDDE_ISOLATED_PROBE"],(;session,ordinary,isolated))
end
