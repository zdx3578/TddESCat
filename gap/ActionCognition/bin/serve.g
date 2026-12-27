# Only fixed-width integer rows enter the service. Never evaluate client text.
SetPackagePath("ActionCognition", INPUT_FILENAME(){[1..Length(INPUT_FILENAME())-Length("bin/serve.g")]});
if LoadPackage("ActionCognition",false)<>true then Error("ActionCognition required"); fi;
SetPrintFormattingStatus("*stdout*",false);

ACRead := function(stream,n)
    local line, row, part;
    # InputTextUser may return the available part of a pipe write
    # before the newline. Require the terminator even at exact width.
    line:="";
    repeat
        part:=ReadLine(stream);
        if part=fail or Length(part)=0 then Error("truncated action question"); fi;
        Append(line,part);
    until Last(line)='\n';
    row := List(SplitString(line,""," \t\n\r"),Int);
    if Length(row)<>n or fail in row then
        Error("invalid action question expected ",n," received ",Length(row),
              " bytes ",Length(line)," prefix ",line{[1..Minimum(48,Length(line))]});
    fi;
    return row;
end;

ACReadGroup := function(stream,width)
    local n,a;
    n:=ACRead(stream,1)[1];
    if n<1 then Error("missing group"); fi;
    a:=ACRead(stream,width*n);
    return List([1..n],i->a{[width*(i-1)+1..width*i]});
end;

ACReadRole := function(stream,n,m)
    local sites,raw,questions,rows,i;
    if m<1 or m>n then Error("invalid role question count"); fi;
    sites:=ACReadGroup(stream,2);
    raw:=ACRead(stream,3*m);
    questions:=List([1..m],i->Concatenation([1],raw{[3*i-2..3*i]}));
    raw:=ACRead(stream,4*n);
    rows:=List([1..n],i->raw{[4*i-3..4*i]});
    return [sites,questions,rows];
end;

ACRequest := function(stream,op,n,state)
    local a,m,legs,answers,rows,revision,parameters,width,i;
    if n<0 or (n=0 and op<>8) then Error("empty action diagram"); fi;
    if op=1 then
        rows:=List([1..n],i->ACRead(stream,2));
        return ActionMatch(List(rows,First),List(rows,Last));
    elif op=2 then return ActionCover(List([1..n],i->ACRead(stream,8)));
    elif op=3 then
        legs:=List([1..3],i->ACRead(stream,n));
        return CallFuncList(ControlBinding,legs);
    elif op=4 then
        if n>64 then Error("oversized visibility block"); fi;
        m:=ACRead(stream,1)[1];
        legs:=List([1..3],i->ACRead(stream,n));
        return CallFuncList(VisibleDiagram,Concatenation([m],legs));
    elif op=5 then
        if n>32 then Error("oversized command block"); fi;
        m:=ACRead(stream,1)[1];
        if m<1 then Error("empty goal"); fi;
        a:=ACRead(stream,n);
        return JointGoalFiber(n,a,List([1..m],i->ACRead(stream,n)));
    elif op=6 then
        return CallFuncList(ActionProjection,List([1..3],i->ACRead(stream,n)));
    elif op=7 then
        return CallFuncList(ACFactor,List([1..2],i->ACRead(stream,n)));
    elif op=8 then
        return CallFuncList(ACFiniteAction,List([1..4],i->ACRead(stream,n)));
    elif op in [9,10] then
        m:=ACRead(stream,1)[1];
        if m<0 then Error("negative column count"); fi;
        if op=9 then revision:=ACRead(stream,3); answers:=ACRead(stream,n); fi;
        legs:=List([1..m],i->ACRead(stream,n));
        if op=9 then return ACSearchDelta(state.partitions,revision[1],revision[2],revision[3],legs,answers); fi;
        return ACPartitions(n,legs);
    elif op=11 then
        parameters:=ACRead(stream,4); m:=parameters[1];
        if m<1 or Minimum(parameters{[3,4]})<0 then Error("invalid incidence header"); fi;
        legs:=[ACRead(stream,n),ACRead(stream,m),ACRead(stream,m),parameters[2]];
        for width in parameters{[3,4]} do
            if width=0 then Add(legs,[]);
            else
                a:=ACRead(stream,3*width);
                Add(legs,List([1..width],i->a{[3*i-2..3*i]}));
            fi;
        od;
        return CallFuncList(ACIncidence,legs);
    elif op=12 then
        return ACRebuild(ACRead(stream,n),ACRead(stream,n));
    elif op=13 then
        m:=ACRead(stream,1)[1];
        if m<1 then Error("missing geometry"); fi;
        legs:=List([1..m],i->ACReadGroup(stream,2));
        a:=ACRead(stream,4*n);
        return ACRoleReadings(legs,List([1..n],i->a{[4*i-3..4*i]}));
    elif op=14 then
        a:=ACReadGroup(stream,2);
        return ACInverseOffsets(a,List([1..n],i->ACReadGroup(stream,2)));
    elif op=15 then
        parameters:=ACRead(stream,2);
        if Minimum(parameters)<1 then Error("empty visibility"); fi;
        a:=ACRead(stream,Product(parameters));
        return ACRebind(parameters[1],parameters[2],a,List([1..n],i->ACReadGroup(stream,3)),fail);
    elif op=16 then
        parameters:=ACRead(stream,2);
        if Minimum(parameters)<1 then Error("empty visibility"); fi;
        a:=ACRead(stream,Product(parameters));
        legs:=List([1..n],i->ACReadGroup(stream,3));
        return ACRebind(parameters[1],parameters[2],a,legs,List([1..n],i->ACReadGroup(stream,2)));
    elif op=17 then
        return ACOfferOrder(List([1..n],i->ACRead(stream,10)));
    elif op=18 then
        m:=ACRead(stream,1)[1];
        if m<0 then Error("negative outcome size"); fi;
        rows:=[];
        if m>0 then
            a:=ACRead(stream,4*m);
            rows:=List([1..m],i->a{[4*i-3..4*i]});
        fi;
        return ACObligations(rows,List([1..n],i->ACReadGroup(stream,5)));
    elif op=19 or op=20 then
        parameters:=ACRead(stream,2);
        if parameters[1]<1 or (op=19)<>(parameters[2]=0) then
            Error("invalid role program header");
        fi;
        legs:=List([1..parameters[1]],i->ACReadGroup(stream,2));
        rows:=List([1..n],i->ACRead(stream,3));
        if op=19 then
            answers:=ACRead(stream,n);
            return ACSynthesize(legs,rows,answers);
        fi;
        if parameters[2]<0 then
            answers:=ACReadGroup(stream,4);
            return ACInterpretSections(List([1..-parameters[2]],i->ACReadGroup(stream,3)),legs,answers,rows);
        fi;
        return ACProgramWire(List([1..parameters[2]],i->ACRead(stream,3)),legs,rows);
    elif op=21 then
        rows:=List([1..n],i->ACReadGroup(stream,3));
        legs:=List([1..n],i->Flat(ACReadGroup(stream,1)));
        return ACDerive(state,rows,legs);
    elif op=22 then
        parameters:=ACRead(stream,3);
        if Minimum(parameters)<1 then Error("empty binding or reader"); fi;
        a:=ACRead(stream,parameters[3]);
        legs:=List([1..parameters[2]],i->ACReadGroup(stream,2));
        rows:=List([1..n],i->ACRead(stream,3));
        return ACUseReaders(state,parameters[1],a,legs,rows);
    elif op=23 then
        return ACRemoveRoots(state,ACRead(stream,1)[1],ACRead(stream,n));
    elif op=24 then
        if not n in [1,2] then Error("bad construction purpose"); fi;
        return ACExtraConstructions(state,n=2);
    elif op=25 then
        a:=ACRead(stream,1)[1];
        rows:=[];
        for m in [1..n] do
            parameters:=ACRead(stream,4);
            if Minimum(parameters)<1 then Error("empty square"); fi;
            Add(rows,[parameters,ACRead(stream,parameters[1]),ACRead(stream,parameters[1]),
                      ACRead(stream,parameters[2]),ACRead(stream,parameters[3])]);
        od;
        return ValueGlobal("ACSquareBatch")(state.constructions,rows,a);
    elif op=26 then
        if not IsBound(state.constructions) then Error("undeclared gluing"); fi;
        a:=ACRead(stream,n); legs:=ACRead(stream,n);
        return ValueGlobal("ACGlue")(a,legs);
    elif op=27 or op=28 then
        parameters:=ACRead(stream,4);
        if Minimum(parameters)<1 then Error("empty scope input"); fi;
        if op=27 then
            a:=ACRead(stream,parameters[2]);
            legs:=ACReadGroup(stream,3);
        fi;
        rows:=[];
        for m in [1..parameters[3]] do
            width:=ACRead(stream,2);
            if Minimum(width)<1 then Error("no frame"); fi;
            Add(rows,[width[1],width[2],ACRead(stream,Product(width))]);
        od;
        revision:=List([1..parameters[4]],i->ACRead(stream,3));
        answers:=List([1..n],i->ACRead(stream,3));
        if op=27 then
            return ACScopeTrain(state,parameters[1],a,legs,rows,revision,answers,ACRead(stream,n));
        fi;
        return ACScopeApply(state,parameters[1],parameters[2],rows,revision,answers);
    elif op=29 then
        parameters:=ACRead(stream,2);
        a:=ACRead(stream,9*n);
        return ACLeadCommands(List([1..n],i->a{[9*i-8..9*i]}),parameters[1],parameters[2]);
    elif op=30 then
        a:=ACRead(stream,1)[1];
        answers:=[];
        for m in [1..n] do
            revision:=ACRead(stream,1)[1];
            rows:=ACReadGroup(stream,13);
            Append(answers,ACServicePlan(rows,revision,a));
        od;
        return answers;
    elif op=31 then
        a:=ACRead(stream,6*n);
        return ACServiceOrder(List([1..n],i->a{[6*i-5..6*i]}));
    elif op=32 then
        parameters:=ACRead(stream,7);
        a:=ACRead(stream,8*n);
        return ACServiceFront(List([1..n],i->a{[8*i-7..8*i]}),parameters);
    elif op=33 then
        parameters:=ACRead(stream,3);
        a:=ACRead(stream,6*n);
        return ACDeadline(List([1..n],i->a{[6*i-5..6*i]}),parameters[1],parameters[2],parameters[3]);
    elif op=34 then
        a:=ACRead(stream,3*n);
        return ACRound(List([1..n],i->a{[3*i-2..3*i]}));
    elif op=35 then
        parameters:=ACRead(stream,2);
        if parameters[2]<1 then Error("empty obligations"); fi;
        legs:=ACRead(stream,parameters[2]);
        rows:=[];
        for m in [1..n] do
            width:=ACRead(stream,1)[1];
            if width<0 then Error("invalid duty count"); fi;
            if width=0 then Add(rows,[]); else Add(rows,ACRead(stream,width)); fi;
        od;
        return ACDuties(legs,rows,parameters[1]);
    elif op=36 then
        parameters:=ACRead(stream,2);
        a:=ACRead(stream,8*n);
        return ACComparison(List([1..n],i->a{[8*i-7..8*i]}),parameters);
    elif op=37 then
        parameters:=ACRead(stream,2);
        a:=ACRead(stream,7*n);
        return ACPreservationScope(List([1..n],i->a{[7*i-6..7*i]}),parameters[1],parameters[2]);
    elif op=38 then
        parameters:=ACRead(stream,2);
        if parameters[2]<1 then Error("missing preservation requests"); fi;
        rows:=List([1..n],i->Flat(ACReadGroup(stream,1)));
        legs:=[];
        for m in [1..parameters[2]] do
            width:=ACRead(stream,1)[1];
            if width<0 then Error("invalid request width"); fi;
            if width=0 then Add(legs,[]); else Add(legs,ACRead(stream,width)); fi;
        od;
        return ACPreservation(rows,legs,parameters[1]);
    elif op=39 then
        parameters:=ACRead(stream,1);
        a:=ACRead(stream,6*n);
        legs:=[];
        for m in [1..n] do
            width:=ACRead(stream,1)[1];
            if width<0 then Error("invalid number of landings"); fi;
            if width=0 then Add(legs,[]);
            else
                rows:=ACRead(stream,2*width);
                Add(legs,List([1..width],i->rows{[2*i-1..2*i]}));
            fi;
        od;
        return ACTiedProbes(List([1..n],i->a{[6*i-5..6*i]}),legs,parameters[1]);
    elif op=40 then
        m:=ACRead(stream,1)[1];
        if m=1 then
            a:=ACRead(stream,5*n);
            return ACTransferFit(List([1..n],i->a{[5*i-4..5*i]}));
        elif m=2 then
            parameters:=ACRead(stream,12);
            width:=parameters[12];
            if width<0 or width>240 then Error("invalid prior table length"); fi;
            legs:=[];
            if width>0 then
                a:=ACRead(stream,5*width);
                legs:=List([1..width],i->a{[5*i-4..5*i]});
            fi;
            a:=ACRead(stream,9*n);
            return ACTransferApply(List([1..n],i->a{[9*i-8..9*i]}),parameters,legs);
        elif m=3 then
            parameters:=ACRead(stream,3);
            a:=ACRead(stream,5*n);
            return ACTransferAnswer(List([1..n],i->a{[5*i-4..5*i]}),parameters);
        elif m=4 then
            a:=ACRead(stream,6*n);
            return ACTransferRoles(List([1..n],i->a{[6*i-5..6*i]}));
        elif m=5 then
            parameters:=ACRead(stream,4);
            a:=ACRead(stream,7*n);
            return ACTransferAdmission(List([1..n],i->a{[7*i-6..7*i]}),parameters);
        elif m=6 then
            parameters:=ACRead(stream,4);
            a:=ACRead(stream,4*n);
            return ACTransferExplore(List([1..n],i->a{[4*i-3..4*i]}),parameters);
        elif m=7 then
            parameters:=ACRead(stream,2);
            a:=ACRead(stream,11*n);
            return ACTransferResolve(List([1..n],i->a{[11*i-10..11*i]}),parameters);
        elif m=8 then
            parameters:=ACRead(stream,4);
            width:=4;
            if parameters[1]=2 then width:=6; fi;
            a:=ACRead(stream,width*n);
            return ACTransferSequence(List([1..n],i->a{[width*(i-1)+1..width*i]}),parameters);
        fi;
    elif op=41 then
        parameters:=ACRead(stream,2); m:=parameters[1];
        if m<1 then Error("missing reading origins"); fi;
        if parameters[2] in [2,3] then
            rows:=ACRead(stream,1)[1];
            parameters[2]:=parameters[2]-2;
        else
            rows:=ACReadGroup(stream,3);
        fi;
        a:=ACRead(stream,n); answers:=ACRead(stream,n);
        legs:=ACReadGroup(stream,n);
        return ACPackedGain(state,rows,a,legs,ACRead(stream,m),answers,parameters[2]);
    elif op=42 then
        rows:=ACReadGroup(stream,3);
        a:=ACRead(stream,5*n);
        return ACModifierWire(rows,List([1..n],i->a{[5*i-4..5*i]}));
    elif op=43 then
        m:=ACRead(stream,1)[1];
        if not m in [1..Length(ACTransactionWidths)] then Error("unknown authority question"); fi;
        width:=ACTransactionWidths[m];
        a:=ACRead(stream,n*width);
        return ACTransaction(state,m,List([1..n],i->a{[width*(i-1)+1..width*i]}));
    elif op=44 then
        m:=ACRead(stream,1)[1];
        if m<1 then Error("missing ordered definitions"); fi;
        a:=ACRead(stream,n); answers:=ACRead(stream,n);
        legs:=ACReadGroup(stream,n);
        return ACGainSelect(a,legs,ACRead(stream,m),answers);
    elif op=45 then
        a:=ACReadGroup(stream,2);
        rows:=List([1..n],i->Concatenation([1],ACRead(stream,2)));
        answers:=ACRead(stream,n);
        return ACReaderPolicy([a],rows,answers);
    elif op=46 then
        a:=ACRead(stream,6*n);
        return ACInformationOrders(List([1..n],i->a{[6*i-5..6*i]}));
    elif op=47 then
        parameters:=ACRead(stream,2);
        if parameters[1]=1 then
            a:=ACRead(stream,4*n);
            legs:=ACRead(stream,parameters[2]);
            return ACRoleReview(List([1..n],i->a{[4*i-3..4*i]}),legs);
        elif parameters[1]=2 then
            a:=ACRead(stream,3*n);
            return ACRoleReadout(List([1..n],i->a{[3*i-2..3*i]}),parameters[2]);
        fi;
        Error("unknown role question");
    elif op=48 then
        parameters:=ACRead(stream,3);
        if Minimum(parameters)<0 then Error("invalid history graph"); fi;
        a:=ACRead(stream,4*parameters[2]);
        rows:=List([1..parameters[2]],i->a{[4*i-3..4*i]});
        a:=ACRead(stream,3*parameters[3]);
        legs:=List([1..parameters[3]],i->a{[3*i-2..3*i]});
        return ACHistoryPaths(parameters[1],rows,legs,ACRead(stream,n));
    elif op=49 then
        m:=ACRead(stream,1)[1];
        a:=ACRead(stream,5*n);
        return ACHistoryFeedback(m,List([1..n],i->a{[5*i-4..5*i]}));
    elif op=50 then
        parameters:=ACRead(stream,2);
        if Minimum(parameters)<0 then Error("invalid projection counts"); fi;
        legs:=ACRead(stream,n);
        a:=ACRead(stream,3*parameters[2]);
        return ACProjectionReview(legs,parameters[1],List([1..parameters[2]],i->a{[3*i-2..3*i]}));
    elif op=51 then
        parameters:=ACRead(stream,2);
        a:=ACRead(stream,5*n);
        return ACRoleWitnesses(parameters[1],parameters[2],List([1..n],i->a{[5*i-4..5*i]}));
    elif op=52 then
        rows:=[];
        for m in [1..n] do
            parameters:=ACRead(stream,2);
            if parameters[1]<1 or not parameters[2] in [1..64] then Error("invalid root"); fi;
            legs:=ACRead(stream,parameters[1]);
            a:=List([1..parameters[2]],i->ACRead(stream,ACRead(stream,1)[1]));
            Add(rows,[legs,a]);
        od;
        return ACRevisionPair(rows);
    elif op=53 then
        a:=ACRead(stream,2*n);
        return ACRevisionTrial(List([1..n],i->a{[2*i-1..2*i]}));
    elif op=54 then
        parameters:=ACRead(stream,3);
        if ForAny(parameters,x->x<0) then Error("invalid concept dimensions"); fi;
        rows:=List([1..parameters[3]],i->ACRead(stream,3));
        legs:=[];
        for m in [1..n] do
            width:=ACRead(stream,1)[1];
            if width<0 then Error("invalid seed size"); fi;
            Add(legs,ACRead(stream,width));
        od;
        return ACConcepts(parameters[1],parameters[2],rows,legs);
    elif op=55 then
        width:=ACRead(stream,1)[1];
        if width<=0 then Error("empty rank cut"); fi;
        rows:=List([1..n],i->ACRead(stream,2*width));
        return ACRationalRank(rows,width);
    elif op=56 then
        parameters:=ACRead(stream,6);
        if ForAny(parameters,x->x<0) then Error("invalid refinement size"); fi;
        legs:=List([1..parameters[1]],i->ACRead(stream,n));
        answers:=[];
        for m in [1..n] do
            width:=ACRead(stream,1)[1];
            if width<1 then Error("empty joint choices"); fi;
            Add(answers,Set(ACRead(stream,width)));
        od;
        rows:=[];
        for m in [1..parameters[5]+parameters[6]] do
            width:=ACRead(stream,1)[1];
            if width<0 or width>parameters[1] then Error("invalid joint key"); fi;
            Add(rows,ACRead(stream,width));
        od;
        return ACJointSearch(legs,answers,parameters[2],rows{[1..parameters[5]]},
            rows{[parameters[5]+1..Length(rows)]},parameters[3],parameters[4]);
    elif op=57 then
        width:=ACRead(stream,1)[1];
        if width<1 then Error("empty join support"); fi;
        return ACJoinSupport(n,ACRead(stream,width));
    elif op=58 then
        return ACIntegerExpressions(ACRead(stream,n));
    elif op=59 then
        parameters:=ACRead(stream,3);
        if Minimum(parameters)<0 or not parameters[3] in [0,n-1] then Error("invalid wire sizes"); fi;
        rows:=List([1..parameters[1]+n-1],i->ACRead(stream,4));
        legs:=List([1..parameters[2]],i->ACRead(stream,4));
        return ACWireSchedule(n-1,rows,legs,ACRead(stream,parameters[3]));
    elif op=60 then
        parameters:=ACRead(stream,n);
        if Minimum(parameters)<1 then Error("missing producer edges"); fi;
        return Concatenation(List(parameters,i->ACProducerNodes(ACRead(stream,i))));
    elif op=61 then
        rows:=[];
        for i in [1..n] do
            parameters:=ACRead(stream,6);
            if Minimum(parameters)<0 then Error("negative window size"); fi;
            Add(rows,[parameters,ACRead(stream,parameters[5]),ACRead(stream,parameters[6])]);
        od;
        return ACWindowOrder(rows);
    elif op=62 then
        width:=ACRead(stream,1)[1];
        if not width in [2,4,6] then Error("invalid window demand width"); fi;
        return ACWindowDemand(List([1..n],i->ACRead(stream,width)));
    elif op=63 then
        return ACUnclaimed(List([1..n],i->ACRead(stream,9)));
    elif op=64 then
        return ACObservationAgenda(List([1..n],i->ACRead(stream,5)));
    elif op=65 then
        parameters:=ACRead(stream,2); rows:=[];
        for i in [1..n] do
            a:=ACRead(stream,4);
            if a[4]<0 then Error("invalid term arity"); fi;
            Add(rows,Concatenation(a{[1..3]},ACRead(stream,a[4])));
        od;
        return ACAntiUnify(rows,parameters);
    elif op=66 then
        parameters:=ACRead(stream,2); rows:=[];
        for i in [1..n+1] do
            a:=ACRead(stream,3);
            if a[1]<0 or a[2]<-2 or not a[3] in [0..2] then Error("invalid order bounds"); fi;
            m:=ACRead(stream,a[1]);
            if a[2]=-2 then legs:=m;
            elif a[2]=-1 then legs:=fail;
            else legs:=ACRead(stream,a[2]); fi;
            Add(rows,[m,legs,a[3]]);
        od;
        return ACOrderBounds(parameters[1],parameters[2],rows);
    elif op=67 then
        parameters:=ACRead(stream,n+1);
        if Minimum(parameters)<0 then Error("invalid order lengths"); fi;
        return ACOrderCovers(parameters[1],List([2..n+1],i->ACRead(stream,parameters[i])));
    elif op=68 then
        return ACMeasureIntervals(List([1..n],i->ACRead(stream,10)));
    elif op=69 then
        rows:=[];
        for i in [1..n] do
            a:=ACRead(stream,2);
            if Minimum(a)<1 then Error("unbound common line"); fi;
            Add(rows,[ACRead(stream,a[1]),ACRead(stream,a[2])]);
        od;
        return ACOccupiedGap(rows);
    elif op=70 then
        return ACNumericRoles(ACRead(stream,n));
    elif op=71 then
        rows:=[];
        for i in [1..n] do
            a:=ACRead(stream,2);
            if a[1]<1 or a[2]<0 then Error("invalid interface widths"); fi;
            Add(rows,[ACRead(stream,a[1]),ACRead(stream,a[1]),
                      ACRead(stream,a[2]),ACRead(stream,a[2])]);
        od;
        return ACRolePushout(rows);
    elif op=72 then
        if n<>1 then Error("more than one history disposition"); fi;
        return ACWindowReview(ACRead(stream,8));
    elif op=73 then
        return ACConstructionSlice(n,ACRead(stream,2));
    elif op=74 then
        parameters:=ACRead(stream,2); m:=parameters[1];
        if parameters=[-1,1] then
            revision:=ACRead(stream,9);
            answers:=[];
            for i in [1..n] do
                parameters:=ACRead(stream,3);
                legs:=ACReadRole(stream,parameters[1],parameters[2]);
                rows:=ACBoundRole(legs[1],legs[2],legs[3],revision,ACReadGroup(stream,3),parameters[3]);
                Add(answers,Length(rows)); Append(answers,rows);
            od;
            return answers;
        fi;
        legs:=ACReadRole(stream,n,m);
        return ACFitRole(legs[1],legs[2],legs[3],parameters[2]).wire;
    fi;
    Error("unknown action operation");
end;

ACServe := function()
    local stream, request, session, seq, ops, op, answer, n, state;
    stream:=InputTextUser(); state:=rec(partitions:=[],readers:=fail,generation:=0);
    ops:=["matches","cover","binding","visible","preimage","projection","factor","finite","minima","partitions","incidence","rebuild","offsets","inverse","rebind","restrict","trial_order","obligations","synthesize","interpret","derive","consume","retire","constructions","squares","glue","scope_train","scope_apply","leaders","service_plan","service_order","service_front","deadline","round","duties","comparison","preserve_scope","preserve","tied_probes","transfer","gain_program","modify_generator","authority","gain_select","reader_policy","information_orders","role_review","history_paths","history_feedback","projection_review","role_witnesses","revision_roots","revision_trial","concepts","rational_rank","joint_search","join_support","integer_expressions","wire_schedule","producer_nodes","window_order","window_demand","unclaimed","observation_agenda","anti_unify","order_bounds","order_covers","measure_intervals","occupied_gap","numeric_roles","role_pushout","window_review","construction_slice","fit_role"];
    request:=ACRead(stream,5);
    session:=request[2];
    if request<>[22,session,0,0,0] or session<=0 then Error("invalid action handshake"); fi;
    Print("ready 22 ",session," 0 ",GAPInfo.Version," ",GAPInfo.PackagesLoaded.cap[2]," ",
          GAPInfo.PackagesLoaded.finsetsforcap[2]," ",JoinStringsWithSeparator(ops,","),"\n");
    seq:=0;
    while true do
        request:=ACRead(stream,5);
        seq:=seq+1;
        if request{[1..3]}<>[22,session,seq] then Error("stale action request"); fi;
        op:=request[4]; n:=request[5];
        if op=0 and n=0 then break; fi;
        if not op in [1..Length(ops)] then Error("undeclared action question"); fi;
        answer:=ACRequest(stream,op,n,state);
        Print(ops[op]," 22 ",session," ",seq," ",Length(answer)," ",
              JoinStringsWithSeparator(List(answer,String)," "),"\n");
    od;
    Print("finished 22 ",session," ",seq," ",ActionMetrics.blocks," ",
          Number([1..Length(ActionShapes)],k->IsBound(ActionShapes[k])),"\n");
    CloseStream(stream);
end;
ACRequireFiniteOperations(CanCompute);
ACServe();
QUIT_GAP(0);
