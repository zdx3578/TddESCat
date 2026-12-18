using Test, TddESCat, SHA

# Replay only the tracked, checksum-pinned public archive. Keep its original
# v2 domain and command bindings. No results are appended to live evidence.
@testset "原生公开归档逐次冻结进展预言" begin
    T=TddESCat
    evidence=joinpath(@__DIR__,"..","..","docs","changelog","2026-11-25-自主学习通关","evidence")
    domain="visible-site-obligations-v2"
    mktemp() do path,io
        for line in eachline(joinpath(evidence,"ls20-measurement-r04.sha256"))
            digest,name=split(line)
            part=read(joinpath(evidence,name))
            bytes2hex(sha256(part))==digest || error("Public archive fragment digest mismatch")
            write(io,part)
        end
        close(io)
        member(key)=read(`bsdtar -xOf $path public/$key`)
        record(key)=T.response_json(member(key))
        function receipt(ref)
            event=record("events/$ref.json")
            @test event["event_id"]==ref && event["completion"]=="confirmed"
            digest=event["response_blob"]
            bytes=member("blobs/$digest")
            @test bytes2hex(sha256(bytes))==digest
            obs=T.validate_response(bytes,event["version_refs"]["game"],event["intervention_group"],event["action"])
            return (;event,observation=obs)
        end
        field(f)=T.VisualField(T.Window([f["box"][k] for k in ("x","y","width","height")]...),f["background"],f["scale"])
        value(v)=T.VisualValue(v["width"],v["height"],v["mask"],v["pigment"])
        site(s)=T.VisualSite(field(s["field"]),value(s["value"]),s["event"])
        facts(f)=T.ContactFacts([(Tuple(p),site(s)) for (p,s) in f["remaining"]],f["previous_action"],
            f["domain_version"],f["domain_reads"])
        entries=T.ContactSample[]
        results=NamedTuple[]
        for index in (26,128,231,317,384,429,498,753)
            command="c"*lpad(index,9,'0')
            decision=record("decisions/$command.json")
            expt=decision["spatial_experiment"]
            @test expt["executes_contact"]
            contact=expt["contact"]
            previous=receipt(decision["before_ref"])
            # Freeze from previous receipts and this decision's pre-command measurements.
            inputs=contact["progress"]
            fit=T.fit_progress_relations(entries;domain)
            p=T.progress_conditions(fit,facts(inputs["facts"]),decision["action"]["id"])
            @test p.facts.domain_version==domain
            @test p.sample_events==inputs["sample_events"]
            @test string(p.judgment)==inputs["judgment"] && p.model==inputs["model"]
            plan=(point=Tuple(contact["point"]),site=site(contact["site"]),field=field(contact["field"]),
                context=value(contact["context"]),selected_at=contact["selected_at"],progress=p)
            check=record("checks/$command.json")
            next=receipt(check["event_ref"])
            raw=check["contact_feedback"]
            @test previous.event["event_id"]==next.event["before_ref"]
            @test next.event["command_ref"]==command && next.event["action"]==decision["action"]
            sample=T.ContactSample(raw["level"],Tuple(raw["point"]),value(raw["context"]),site(raw["site"]),
                field(raw["field"]),Tuple(raw["origin"]),raw["action"],Symbol(raw["outcome"]),
                raw["before"],raw["event"],Tuple.(raw["role"]),raw["motion_event"],facts(raw["facts"]),
                raw["public_state"],T.contact_session(previous.observation))
            score=T.settle_progress_prediction(plan,previous,next,sample;domain)
            @test score.comparable && !score.independent_intervention
            @test score.event ∉ p.reads && score.event ∉ p.sample_events
            @test score.advanced==(sample.outcome==:progress)
            @test T.settle_progress_prediction(plan,previous,next,sample).status==:changed_prediction
            push!(results,score)
            push!(entries,sample)
        end
        @test all(r->r.status==:unresolved,results[1:6])
        @test results[6].observed==:enter_only
        @test all(r->r.status==:supported && r.prediction==:progress,results[7:8])
        @test !results[7].won && results[8].won
        @test isempty(T.fit_progress_relations(entries).rules)
        fit=T.fit_progress_relations(entries;domain)
        @test only(fit.rules).variable==:remaining_sites
        witness=only(only(fit.induction.explanations).deletions)
        @test witness.same_action && witness.negative==entries[6].event && witness.positive==entries[2].event
        # Exercise the occurrence-preserving public join at full width, even
        # though this particular archive has a strictly smaller sufficient key.
        values=T.joint_progress_values(T.PROGRESS_VARIABLES,entries,T.progress_witnesses.(entries))
        @test values==[T.progress_value(T.PROGRESS_VARIABLES,s.facts,s.action) for s in entries]
    end
end
