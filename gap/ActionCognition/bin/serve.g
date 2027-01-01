# Only fixed-width integer rows enter the service. Never evaluate client text.
SetPackagePath("ActionCognition", INPUT_FILENAME(){[1..Length(INPUT_FILENAME())-Length("bin/serve.g")]});
if LoadPackage("ActionCognition",false)<>true then Error("ActionCognition required"); fi;
SetPrintFormattingStatus("*stdout*",false);

# Read available chunks from the ordinary input pipe. The GAP text
# stream may stop anywhere in a line, or return several requests at once.
# Keep the unused suffix on this connection, never across sessions.
ACIntegerLine := function(input)
    local line,last;
    line:="";
    while true do
        last:=Position(input.buffer,'\n',input.offset);
        if last<>fail then
            Append(line,input.buffer{[input.offset+1..last]});
            input.offset:=last;
            return line;
        fi;
        if input.offset<Length(input.buffer) then
            Append(line,input.buffer{[input.offset+1..Length(input.buffer)]});
        fi;
        input.buffer:=ReadAll(input.source,65536);
        input.offset:=0;
        if input.buffer=fail or IsEmpty(input.buffer) then Error("truncated action question"); fi;
    od;
end;

ACRead := function(stream,n)
    local line,row;
    line:=ACIntegerLine(stream);
    row := List(SplitString(line,""," \t\n\r"),Int);
    if Length(row)<>n or fail in row then
        Error("invalid action question expected ",n," received ",Length(row),
              " bytes ",Length(line)," prefix ",line{[1..Minimum(48,Length(line))]});
    fi;
    return row;
end;

ACReadGroup := function(stream,width,header...)
    local n,a;
    if IsEmpty(header) then header:=[1]; fi;
    n:=ACRead(stream,header[1])[1];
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

# All factor rows and checkpoint occurrences are request-local. The
# caller sends unselected inputs, including nulls and skipped guards.
ACReadJointBindings:=function(stream,n)
    local params,leg,distinct,readrow,pieces,f,i,info,query,frontier,partial,required;
    params:=ACRead(stream,8);
    if Minimum(params)<0 or Minimum(params{[2..4]})<1 or params[2]>n then
        Error("invalid joint binding position");
    fi;
    distinct:=[];
    if params[5]>0 then
        leg:=ACRead(stream,2*params[5]);
        if Minimum(leg)<1 then Error("invalid distinct ports"); fi;
        distinct:=List([1..params[5]],i->[leg[2*i-1],leg[2*i]]);
    fi;
    readrow:=function()
        local m,row,raw,cols;
        m:=ACRead(stream,1)[1];
        if m<0 then Error("invalid binding width"); fi;
        if m=0 then return []; fi;
        raw:=ACRead(stream,3*m);
        row:=List([1..m],i->raw{[3*i-2..3*i]});
        cols:=List(row,e->e[1]);
        if not IsSet(cols) or ForAny(row,e->e[1]<1 or e[2]<0 or e[3]<1) then
            Error("invalid binding column");
        fi;
        return row;
    end;
    required:=[];
    if params[8]>0 then
        required:=ACRead(stream,params[8]);
        if Minimum(required)<1 then Error("invalid required role"); fi;
    fi;
    pieces:=[];
    for i in [1..n] do
        info:=ACRead(stream,5);
        if not info[1] in [-1,0,1] or not info[2] in [1,2] or not info[3] in [0,1]
           or info[4]<0 or not info[5] in [0,1] then Error("invalid binding factor"); fi;
        query:=[];
        if info[5]=1 then query:=readrow(); fi;
        f:=rec(guard:=info[1],kind:=info[2],closed:=info[3],query:=query,
               rows:=List([1..info[4]],j->readrow()));
        Add(pieces,f);
    od;
    frontier:=List([1..params[6]],j->readrow());
    partial:=List([1..params[7]],j->readrow());
    return ACJointBindings(pieces,distinct,params,frontier,partial,required);
end;

ACReadPorts := function(stream,n)
    local ports,info,values,i;
    if n<0 then Error("invalid port count"); fi;
    ports:=[];
    for i in [1..n] do
        info:=ACRead(stream,2);
        if info[1]<1 or info[2]<0 then Error("invalid program port"); fi;
        values:=[];
        if info[2]>0 then
            values:=ACRead(stream,info[2]);
            if Minimum(values)<1 then Error("invalid program member"); fi;
        fi;
        Add(ports,[info[1],values]);
    od;
    return ports;
end;

ACReadWires := function(stream,n)
    local k,info,links,a,b,result;
    result:=[];
    for k in [1..n] do
        info:=ACRead(stream,3);
        if Minimum(info)<0 then Error("invalid program arity"); fi;
        links:=List([1..info[3]],j->ACRead(stream,2));
        a:=ACReadPorts(stream,info[1]);
        b:=ACReadPorts(stream,info[2]);
        Add(result,ACWireReason(ACWireComponents(info[1],info[2],links),a,b));
    od;
    return result;
end;

ACReadClicks := function(stream,n,parameters)
    local shapes,programs,i,info,port,xy,edges,a;
    if parameters[2]<0 or not parameters[3] in [0,1] then Error("invalid click domain"); fi;
    shapes:=[]; programs:=[];
    for i in [1..parameters[2]] do
        info:=ACRead(stream,5); port:=ACReadPorts(stream,1)[1];
        xy:=ACReadGroup(stream,2);
        Add(shapes,[info,port,xy]);
    od;
    for i in [1..n] do
        info:=ACRead(stream,10);
        if Minimum(info{[1,8]})<1 or Minimum(info{[2,7,9,10]})<0 then Error("invalid click clause"); fi;
        a:=ACReadPorts(stream,info[9]);
        edges:=List([1..info[10]],j->ACRead(stream,2));
        Add(programs,[info,a,edges]);
    od;
    return ACProgramClicks(shapes,programs,parameters[3]=1);
end;

# A projected member can have several raw preimages. Carry its finite
# maps once per question, then bind all origins on a single public image.
ACReadBindingPreimages := function(stream,n,height,width)
    local image,header,mask,domain,i,columns,parent,point,patterns;
    if n<1 or height<1 or width<1 then Error("invalid binding image"); fi;
    image:=ACRead(stream,height*width);
    header:=ACRead(stream,3);
    if Minimum(header)<0 or not header[2] in [0,1] or header[3]>height*width then
        Error("invalid binding domain");
    fi;
    mask:=List([1..height*width],i->header[2]=0);
    if header[3]>0 then
        domain:=ACRead(stream,header[3]);
        if not IsSet(domain) or Minimum(domain)<1 or Maximum(domain)>height*width then
            Error("invalid binding positions");
        fi;
        for point in domain do mask[point]:=header[2]=1; od;
    fi;
    columns:=[];
    for i in [1..header[1]] do
        parent:=ACRead(stream,1)[1];
        Add(columns,[parent,ACReadGroup(stream,2)]);
    od;
    patterns:=List([1..n],i->ACReadGroup(stream,4));
    return ACRebind(height,width,image,ACBindingPreimages(columns,patterns),fail,mask);
end;

# List only the active graph of the already loaded category. Operation IDs
# are local to this single answer. Filters and category getters are evidence,
# never permission to execute a derivation on a different category.
ACSearchInventory := function()
    local c,graph,ops,wire,write,flag,op,weight,incoming,method,inputs,row,packages,p;
    c:=CapCategory(FinSet1(1));
    graph:=DerivationGraph(c!.derivations_weight_list);
    ops:=Set(Operations(graph));
    wire:=[1,1]; # format, actual FinSet1 category
    write:=function(s)
        Add(wire,Length(s));
        Append(wire,List(s,IntChar));
    end;
    flag:=function(b) if b then return 1; fi; return 0; end;
    packages:=Set(RecNames(GAPInfo.PackagesLoaded));
    Add(wire,Length(packages));
    for p in packages do
        write(p);
        write(GAPInfo.PackagesLoaded.(p)[2]);
    od;
    Add(wire,Length(ops));
    for op in ops do
        write(op);
        weight:=-1;
        if CanCompute(c,op) then weight:=OperationWeight(c,op); fi;
        incoming:=DerivationsOfOperation(graph,op);
        Append(wire,[weight,Length(DerivationsUsingOperation(graph,op)),Length(incoming)]);
        for method in incoming do
            inputs:=UsedOperationsWithMultiplesAndCategoryGetters(method);
            Append(wire,[flag(CategoryFilter(method)(c)),Length(inputs)]);
            for row in inputs do
                Append(wire,[PositionSorted(ops,row[1]),row[2],flag(row[3]<>fail)]);
            od;
        od;
    od;
    return wire;
end;

# Each row is a finite alphabet, not an implicit path. The order of
# generating pairs binds the returned forest to the caller's evidence.
ACReadMemberQuotients:=function(stream,n,head)
    local result,i,j,width,count,omit,pairs,excluded,raw,q;
    result:=[n];
    for i in [1..n] do
        if i>1 then head:=ACRead(stream,3); fi;
        width:=head[1]; count:=head[2]; omit:=head[3];
        if width<1 or count<0 or omit<0 then Error("invalid member dimensions"); fi;
        pairs:=[]; excluded:=[];
        if count>0 then
            raw:=ACRead(stream,2*count);
            pairs:=List([1..count],j->[raw[2*j-1],raw[2*j]]);
        fi;
        if omit>0 then excluded:=ACRead(stream,omit); fi;
        q:=ACMemberQuotient(width,pairs,excluded);
        Append(result,[width,Length(q.forest),Length(q.allowed),Length(q.blocked)]);
        Append(result,q.projection);
        Append(result,q.forest);
        Append(result,q.allowed);
        Append(result,Concatenation(q.blocked));
    od;
    return result;
end;

ACRequest := function(stream,op,n,state,initial)
    local a,m,legs,answers,rows,revision,parameters,width,i;
    if op="search_inventory" then
        return ACSearchInventory();
    elif op="predicate_regions" then
        answers:=[n];
        for i in [1..n] do
            width:=ACRead(stream,initial)[1];
            if width<0 or width>9 then Error("invalid predicate image width"); fi;
            rows:=[];
            if width>0 then rows:=ACRead(stream,width); fi;
            Append(answers,ACPredicateRegions(rows));
        od;
        return answers;
    elif op="member_quotients" then
        return ACReadMemberQuotients(stream,n,ACRead(stream,initial));
    elif op="matches" then
        rows:=List([1..n],i->ACRead(stream,initial));
        return ActionMatch(List(rows,First),List(rows,Last));
    elif op="cover" then return ActionCover(List([1..n],i->ACRead(stream,initial)));
    elif op="binding" then
        legs:=List([1..3],i->ACRead(stream,initial));
        return CallFuncList(ControlBinding,legs);
    elif op="visible" then
        m:=ACRead(stream,initial)[1];
        legs:=List([1..3],i->ACRead(stream,n));
        return CallFuncList(VisibleDiagram,Concatenation([m],legs));
    elif op="preimage" then
        m:=ACRead(stream,initial)[1];
        if m=0 or (m>0 and n>32) then Error("invalid goal block"); fi;
        a:=ACRead(stream,n);
        if m<0 then return ACJointGoalStatus(ACPublishedGoalFold,n,a,List([1..-m],i->ACRead(stream,n))).answer; fi;
        return JointGoalFiber(n,a,List([1..m],i->ACRead(stream,n)));
    elif op="projection" then
        return CallFuncList(ActionProjection,List([1..3],i->ACRead(stream,initial)));
    elif op="factor" then
        return CallFuncList(ACFactor,List([1..2],i->ACRead(stream,initial)));
    elif op="finite" then
        return CallFuncList(ACFiniteAction,List([1..4],i->ACRead(stream,initial)));
    elif op in ["minima","partitions"] then
        m:=ACRead(stream,initial)[1];
        if op="partitions" and m in [-1,-2,-3] then
            parameters:=ACRead(stream,3);
            if Minimum(parameters)<0 then Error("negative quotient dimensions"); fi;
            answers:=ACRead(stream,n);
            legs:=List([1..parameters[1]],i->ACRead(stream,n));
            rows:=List([1..parameters[2]],i->ACRead(stream,ACRead(stream,1)[1]));
            a:=List([1..parameters[3]],i->ACRead(stream,ACRead(stream,1)[1]));
            if m in [-2,-3] then return ACQuotientFrontier(legs,answers,rows,a,-m); fi;
            return ACQuotientFrontier(legs,answers,rows,a);
        fi;
        if m<0 then Error("negative column count"); fi;
        if op="minima" then revision:=ACRead(stream,3); answers:=ACRead(stream,n); fi;
        legs:=List([1..m],i->ACRead(stream,n));
        if op="minima" then return ACSearchDelta(state.partitions,revision[1],revision[2],revision[3],legs,answers); fi;
        return ACPartitions(n,legs);
    elif op="incidence" then
        parameters:=ACRead(stream,initial); m:=parameters[1];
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
    elif op="rebuild" then
        return ACRebuild(ACRead(stream,initial),ACRead(stream,n));
    elif op="offsets" then
        m:=ACRead(stream,initial)[1];
        if m<1 then Error("missing geometry"); fi;
        legs:=List([1..m],i->ACReadGroup(stream,2));
        a:=ACRead(stream,4*n);
        return ACRoleReadings(legs,List([1..n],i->a{[4*i-3..4*i]}));
    elif op="inverse" then
        a:=ACReadGroup(stream,2,initial);
        return ACInverseOffsets(a,List([1..n],i->ACReadGroup(stream,2)));
    elif op="rebind" then
        parameters:=ACRead(stream,initial);
        if parameters[1]<0 then return ACReadBindingPreimages(stream,n,-parameters[1],parameters[2]); fi;
        if Minimum(parameters)<1 then Error("empty visibility"); fi;
        a:=ACRead(stream,Product(parameters));
        return ACRebind(parameters[1],parameters[2],a,List([1..n],i->ACReadGroup(stream,3)),fail);
    elif op="restrict" then
        parameters:=ACRead(stream,initial);
        if Minimum(parameters)<1 then Error("empty visibility"); fi;
        a:=ACRead(stream,Product(parameters));
        legs:=List([1..n],i->ACReadGroup(stream,3));
        return ACRebind(parameters[1],parameters[2],a,legs,List([1..n],i->ACReadGroup(stream,2)));
    elif op="finite_terms" then
        parameters:=ACRead(stream,initial);
        # Disjoint from positive finite-term sizes. The last entry of
        # each column is a query, never an extra answer. Keep this reader
        # local to finite_terms, outside the shared protocol parser.
        if parameters=[-1,0,0,0,0,0] then
            a:=[];
            for i in [1..n] do
                width:=ACRead(stream,2);
                if Minimum(width)<0 then Error("negative structure shape"); fi;
                answers:=[];
                if width[1]>0 then answers:=ACRead(stream,width[1]); fi;
                rows:=List([1..width[2]],j->ACRead(stream,width[1]+1));
                legs:=List(rows,r->r{[1..width[1]]});
                Append(a,ACStructureReply(ACStructureFactor(legs,answers,List(rows,Last))));
            od;
            return a;
        fi;
        if Minimum(parameters{[1,2,3,6]})<1 or Minimum(parameters{[4,5]})<0 then
            Error("empty typed synthesis task");
        fi;
        width:=ACRead(stream,parameters[1]);
        a:=ACRead(stream,parameters[2]);
        answers:=ACRead(stream,parameters[3]);
        legs:=List([1..parameters[4]],i->Flat(ACReadGroup(stream,1)));
        rows:=List([1..n],i->ACRead(stream,parameters[2]+parameters[3]));
        return ACFiniteTerms(state,width,a,answers,legs,rows,parameters[5],parameters[6]);
    elif op="public_domain" then
        parameters:=ACRead(stream,initial);
        a:=ACRead(stream,n);
        if parameters[1]=-6 then
            if Minimum(parameters{[2..5]})<0 then Error("invalid adjacent shape"); fi;
            m:=ACRead(stream,1)[1];
            if m<1 or Length(Set(a))<>n then Error("invalid effect menu"); fi;
            revision:=ACRead(stream,3);
            legs:=List([1..parameters[2]],i->ACRead(stream,4));
            answers:=List([1..parameters[3]],i->ACRead(stream,4));
            rows:=[];
            for i in [1..m] do
                width:=ACRead(stream,8);
                if Minimum(width{[5..8]})<0 then Error("negative effect count"); fi;
                Add(rows,[width{[1..3]},width[4],ACRead(stream,width[5]),
                          ACRead(stream,width[6]),ACRead(stream,width[7]),ACRead(stream,width[8])]);
            od;
            if Set(a)<>Set(List(rows,r->r[1][1])) then Error("unbound effect menu"); fi;
            return ACAdjacentDecision(rows,legs,answers,List([1..parameters[4]],i->ACRead(stream,4)),
                revision,parameters[6],parameters[7],List([1..parameters[5]],i->ACRead(stream,2)));
        fi;
        if parameters[1]=-5 then
            if parameters{[2..7]}<>[16,0,0,0,0,0] then Error("invalid public task header"); fi;
            return ACPublicTasks(a,ACRead(stream,16));
        fi;
        if parameters[1]=-4 then
            if parameters[4]=1 then
                if n<>1 or not a[1] in [1..7] or parameters[2]<1 or parameters[3]<>0
                   or parameters[5]<0 or parameters{[6,7]}<>[0,0] then Error("bad proof coverage"); fi;
                return ACProofPorts(parameters[2],List([1..parameters[5]],i->ACRead(stream,3)));
            fi;
            if n<>1 or not a[1] in [0..7] or parameters[2]<1 or
                not parameters[3] in [0,1] or parameters{[4..7]}<>[0,0,0,0] then
                Error("invalid public source request");
            fi;
            if a[1]=0 then width:=3; else width:=8; fi;
            return ACPublicSources(a[1],List([1..parameters[2]],i->ACRead(stream,width)),parameters[3]);
        fi;
        if parameters[1]=-3 then
            if n<>1 or not a[1] in [1..7] or parameters[2]<1 or Minimum(parameters{[3..6]})<0 then
                Error("invalid public effect header");
            fi;
            rows:=List([1..parameters[2]],i->ACRead(stream,ACRead(stream,1)[1]));
            legs:=List([1..parameters[5]],i->ACRead(stream,3));
            return ACPublicSupport(rows,parameters[3],parameters[4],legs,
                List([1..parameters[6]],i->ACRead(stream,5)),parameters[7]);
        fi;
        if parameters[1] in [-1,-2] then
            if parameters[2]<1 then Error("empty public ranking"); fi;
            if parameters[1]=-2 and parameters[6]=2 then
                if parameters[5]<0 or parameters[7]<>0 or not parameters[3] in [0..127] then
                    Error("invalid process domain");
                fi;
                width:=0;
                if parameters[3]<>0 then width:=7; fi;
                revision:=ACRead(stream,width);
                legs:=ACRead(stream,parameters[5]);
                rows:=List([1..parameters[2]],i->ACRead(stream,width+2));
                return ACObservedRestriction(parameters,rows,revision,legs);
            fi;
            if parameters[1]=-2 and parameters[6]=1 then
                if parameters[7]<1 then Error("empty public rank"); fi;
                return ACRankedAlternatives(a,parameters,List([1..parameters[2]],
                    i->ACRead(stream,5+parameters[7])));
            fi;
            if parameters[1]=-1 then width:=7; else width:=3; fi;
            return ACPublicRanking(a,parameters,List([1..parameters[2]],i->ACRead(stream,width)));
        fi;
        if Minimum(parameters{[1,2]})<1 or Minimum(parameters{[5..7]})<0 then
            Error("invalid public domain widths");
        fi;
        rows:=[];
        if 6 in a then rows:=ACRead(stream,parameters[1]*parameters[2]); fi;
        legs:=[];
        for width in parameters{[5..7]} do
            if width=0 then Add(legs,[]); else Add(legs,ACRead(stream,width)); fi;
        od;
        return ACPublicDomain(a,parameters,rows,legs[1],legs[2],legs[3]);
    elif op="trial_order" then
        return ACOfferOrder(List([1..n],i->ACRead(stream,initial)));
    elif op="obligations" then
        m:=ACRead(stream,initial)[1];
        if m<0 then Error("negative outcome size"); fi;
        rows:=[];
        if m>0 then
            a:=ACRead(stream,4*m);
            rows:=List([1..m],i->a{[4*i-3..4*i]});
        fi;
        return ACObligations(rows,List([1..n],i->ACReadGroup(stream,5)));
    elif op="synthesize" or op="interpret" then
        parameters:=ACRead(stream,initial);
        if parameters[1]<1 or (op="synthesize")<>(parameters[2]=0) then
            Error("invalid role program header");
        fi;
        legs:=List([1..parameters[1]],i->ACReadGroup(stream,2));
        rows:=List([1..n],i->ACRead(stream,3));
        if op="synthesize" then
            answers:=ACRead(stream,n);
            return ACSynthesize(legs,rows,answers);
        fi;
        if parameters[2]<0 then
            answers:=ACReadGroup(stream,4);
            return ACInterpretSections(List([1..-parameters[2]],i->ACReadGroup(stream,3)),legs,answers,rows);
        fi;
        return ACProgramWire(List([1..parameters[2]],i->ACRead(stream,3)),legs,rows);
    elif op="derive" then
        rows:=List([1..n],i->ACReadGroup(stream,3,initial));
        legs:=List([1..n],i->Flat(ACReadGroup(stream,1)));
        return ACDerive(state,rows,legs);
    elif op="consume" then
        parameters:=ACRead(stream,initial);
        if Minimum(parameters)<1 then Error("empty binding or reader"); fi;
        a:=ACRead(stream,parameters[3]);
        legs:=List([1..parameters[2]],i->ACReadGroup(stream,2));
        rows:=List([1..n],i->ACRead(stream,3));
        return ACUseReaders(state,parameters[1],a,legs,rows);
    elif op="retire" then
        return ACRemoveRoots(state,ACRead(stream,initial)[1],ACRead(stream,n));
    elif op="constructions" then
        return ACExtraConstructions(state,n=2);
    elif op="squares" then
        a:=ACRead(stream,initial)[1];
        if a=4 then
            parameters:=ACRead(stream,2);
            if Minimum(parameters)<1 then Error("empty finite relation"); fi;
            return ACDecisionRelation(parameters[2],ACRead(stream,n),ACRead(stream,n),
                ACRead(stream,parameters[1]),ACRead(stream,parameters[1]));
        fi;
        rows:=[];
        for m in [1..n] do
            parameters:=ACRead(stream,4);
            if Minimum(parameters)<1 then Error("empty square"); fi;
            Add(rows,[parameters,ACRead(stream,parameters[1]),ACRead(stream,parameters[1]),
                      ACRead(stream,parameters[2]),ACRead(stream,parameters[3])]);
        od;
        if a=3 then return ACDecisionSquares(rows); fi;
        return ValueGlobal("ACSquareBatch")(state.constructions,rows,a);
    elif op="glue" then
        if not IsBound(state.constructions) then Error("undeclared gluing"); fi;
        a:=ACRead(stream,initial); legs:=ACRead(stream,n);
        return ValueGlobal("ACGlue")(a,legs);
    elif op="scope_train" or op="scope_apply" then
        parameters:=ACRead(stream,initial);
        if Minimum(parameters)<1 then Error("empty scope input"); fi;
        if op="scope_train" then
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
        if op="scope_train" then
            return ACScopeTrain(state,parameters[1],a,legs,rows,revision,answers,ACRead(stream,n));
        fi;
        return ACScopeApply(state,parameters[1],parameters[2],rows,revision,answers);
    elif op="leaders" then
        parameters:=ACRead(stream,initial);
        a:=ACRead(stream,9*n);
        return ACLeadCommands(List([1..n],i->a{[9*i-8..9*i]}),parameters[1],parameters[2]);
    elif op="service_plan" then
        a:=ACRead(stream,initial)[1];
        answers:=[];
        for m in [1..n] do
            revision:=ACRead(stream,1)[1];
            rows:=ACReadGroup(stream,13);
            Append(answers,ACServicePlan(rows,revision,a));
        od;
        return answers;
    elif op="service_order" then
        a:=ACRead(stream,initial);
        return ACServiceOrder(List([1..n],i->a{[6*i-5..6*i]}));
    elif op="service_front" then
        parameters:=ACRead(stream,initial);
        a:=ACRead(stream,8*n);
        return ACServiceFront(List([1..n],i->a{[8*i-7..8*i]}),parameters);
    elif op="deadline" then
        parameters:=ACRead(stream,initial);
        a:=ACRead(stream,6*n);
        return ACDeadline(List([1..n],i->a{[6*i-5..6*i]}),parameters[1],parameters[2],parameters[3]);
    elif op="round" then
        a:=ACRead(stream,initial);
        return ACRound(List([1..n],i->a{[3*i-2..3*i]}));
    elif op="duties" then
        parameters:=ACRead(stream,initial);
        if parameters[2]<1 then Error("empty obligations"); fi;
        legs:=ACRead(stream,parameters[2]);
        rows:=[];
        for m in [1..n] do
            width:=ACRead(stream,1)[1];
            if width<0 then Error("invalid duty count"); fi;
            if width=0 then Add(rows,[]); else Add(rows,ACRead(stream,width)); fi;
        od;
        return ACDuties(legs,rows,parameters[1]);
    elif op="comparison" then
        parameters:=ACRead(stream,initial);
        a:=ACRead(stream,8*n);
        return ACComparison(List([1..n],i->a{[8*i-7..8*i]}),parameters);
    elif op="preserve_scope" then
        parameters:=ACRead(stream,initial);
        a:=ACRead(stream,7*n);
        return ACPreservationScope(List([1..n],i->a{[7*i-6..7*i]}),parameters[1],parameters[2]);
    elif op="preserve" then
        parameters:=ACRead(stream,initial);
        if parameters[2]<1 then Error("missing preservation requests"); fi;
        rows:=List([1..n],i->Flat(ACReadGroup(stream,1)));
        legs:=[];
        for m in [1..parameters[2]] do
            width:=ACRead(stream,1)[1];
            if width<0 then Error("invalid request width"); fi;
            if width=0 then Add(legs,[]); else Add(legs,ACRead(stream,width)); fi;
        od;
        return ACPreservation(rows,legs,parameters[1]);
    elif op="tied_probes" then
        parameters:=ACRead(stream,initial);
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
    elif op="transfer" then
        m:=ACRead(stream,initial)[1];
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
    elif op="gain_program" then
        parameters:=ACRead(stream,initial); m:=parameters[1];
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
    elif op="modify_generator" then
        rows:=ACReadGroup(stream,3,initial);
        a:=ACRead(stream,5*n);
        return ACModifierWire(rows,List([1..n],i->a{[5*i-4..5*i]}));
    elif op="authority" then
        m:=ACRead(stream,initial)[1];
        if not m in [1..Length(ACTransactionWidths)] then Error("unknown authority question"); fi;
        width:=ACTransactionWidths[m];
        a:=ACRead(stream,n*width);
        return ACTransaction(state,m,List([1..n],i->a{[width*(i-1)+1..width*i]}));
    elif op="gain_select" then
        m:=ACRead(stream,initial)[1];
        if m=0 then
            # Retain the old short and pair ledgers. Extended requests
            # also count column reuse and physically built term nodes.
            m:=ACRead(stream,1)[1];
            if m<0 then
                # An extended negative definition count denotes a new
                # source revision of a pure gain table.
                parameters:=ACRead(stream,5);
                width:=parameters[4];
                if width<1 or parameters[3]<0 or parameters[3]>n or not parameters[5] in [0,1,2,3,4,5,6,7,12,13,14,15] then
                    Error("bad gain prefix");
                fi;
                # A missing identity link or alias table denotes exact
                # reuse at one checked revision, never an inferred order.
                if parameters[5] mod 2=1 then legs:=[1..width]; else legs:=ACRead(stream,width); fi;
                i:=n-parameters[3];
                revision:=n*width-parameters[3]*Number(legs,x->x<>0);
                if parameters[5] mod 4<2 then
                    rows:=ACRead(stream,i*2+revision-m);
                    answers:=rows{[i*2+revision+1..Length(rows)]};
                else
                    rows:=ACRead(stream,i*2+revision);
                    if parameters[3]=0 or not IsBound(state.gains[parameters[1]]) then
                        Error("absent alias predecessor");
                    fi;
                    answers:=state.gains[parameters[1]].aliases;
                    if Length(answers)<>-m then Error("different alias width"); fi;
                fi;
                # Withdrawal of the parent deactivates all of its
                # derivatives. A cold request can retry the full method.
                if ACGainDifferences=fail then return [0]; fi;
                return ACGainWindow(state.gains,n,parameters,legs,rows{[1..i]},rows{[i+1..2*i]},
                    rows{[2*i+1..2*i+revision]},answers);
            fi;
            if m<1 then Error("missing ordered definitions"); fi;
            revision:=2;
        else revision:=m<0; fi;
        a:=ACRead(stream,n); answers:=ACRead(stream,n);
        legs:=ACReadGroup(stream,n);
        return ACGainSelect(a,legs,ACRead(stream,AbsInt(m)),answers,revision);
    elif op="reader_policy" then
        a:=ACReadGroup(stream,2,initial);
        rows:=List([1..n],i->Concatenation([1],ACRead(stream,2)));
        answers:=ACRead(stream,n);
        return ACReaderPolicy([a],rows,answers);
    elif op="information_orders" then
        a:=ACRead(stream,initial);
        return ACInformationOrders(List([1..n],i->a{[6*i-5..6*i]}));
    elif op="role_review" then
        parameters:=ACRead(stream,initial);
        if parameters[1]=1 then
            a:=ACRead(stream,4*n);
            legs:=ACRead(stream,parameters[2]);
            return ACRoleReview(List([1..n],i->a{[4*i-3..4*i]}),legs);
        elif parameters[1]=2 then
            a:=ACRead(stream,3*n);
            return ACRoleReadout(List([1..n],i->a{[3*i-2..3*i]}),parameters[2]);
        fi;
        Error("unknown role question");
    elif op="history_paths" then
        parameters:=ACRead(stream,initial);
        if Minimum(parameters)<0 then Error("invalid history graph"); fi;
        a:=ACRead(stream,4*parameters[2]);
        rows:=List([1..parameters[2]],i->a{[4*i-3..4*i]});
        a:=ACRead(stream,3*parameters[3]);
        legs:=List([1..parameters[3]],i->a{[3*i-2..3*i]});
        return ACHistoryPaths(parameters[1],rows,legs,ACRead(stream,n));
    elif op="history_feedback" then
        m:=ACRead(stream,initial)[1];
        a:=ACRead(stream,5*n);
        return ACHistoryFeedback(m,List([1..n],i->a{[5*i-4..5*i]}));
    elif op="projection_review" then
        parameters:=ACRead(stream,initial);
        if Minimum(parameters)<0 then Error("invalid projection counts"); fi;
        legs:=ACRead(stream,n);
        a:=ACRead(stream,3*parameters[2]);
        return ACProjectionReview(legs,parameters[1],List([1..parameters[2]],i->a{[3*i-2..3*i]}));
    elif op="role_witnesses" then
        parameters:=ACRead(stream,initial);
        a:=ACRead(stream,5*n);
        return ACRoleWitnesses(parameters[1],parameters[2],List([1..n],i->a{[5*i-4..5*i]}));
    elif op="revision_roots" then
        rows:=[];
        for m in [1..n] do
            parameters:=ACRead(stream,initial);
            if parameters[1]<1 or not parameters[2] in [1..64] then Error("invalid root"); fi;
            legs:=ACRead(stream,parameters[1]);
            a:=List([1..parameters[2]],i->ACRead(stream,ACRead(stream,1)[1]));
            Add(rows,[legs,a]);
        od;
        return ACRevisionPair(rows);
    elif op="revision_trial" then
        a:=ACRead(stream,initial);
        return ACRevisionTrial(List([1..n],i->a{[2*i-1..2*i]}));
    elif op="concepts" then
        parameters:=ACRead(stream,initial);
        if ForAny(parameters,x->x<0) then Error("invalid concept dimensions"); fi;
        rows:=List([1..parameters[3]],i->ACRead(stream,3));
        legs:=[];
        for m in [1..n] do
            width:=ACRead(stream,1)[1];
            if width<0 then Error("invalid seed size"); fi;
            Add(legs,ACRead(stream,width));
        od;
        return ACConcepts(parameters[1],parameters[2],rows,legs);
    elif op="rational_rank" then
        width:=ACRead(stream,initial)[1];
        if width<=0 then Error("empty rank cut"); fi;
        rows:=List([1..n],i->ACRead(stream,2*width));
        return ACRationalRank(rows,width);
    elif op="joint_search" then
        parameters:=ACRead(stream,initial);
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
    elif op="join_support" then
        width:=ACRead(stream,initial)[1];
        if width=-1 then return ACReadJointBindings(stream,n); fi;
        if width<1 then Error("empty join support"); fi;
        return ACJoinSupport(n,ACRead(stream,width));
    elif op="integer_expressions" then
        return ACIntegerExpressions(ACRead(stream,initial));
    elif op="wire_schedule" then
        parameters:=ACRead(stream,initial);
        if parameters=[-1,0,0] then return ACReadWires(stream,n); fi;
        if parameters[1]=-2 then return ACReadClicks(stream,n,parameters); fi;
        if Minimum(parameters)<0 or not parameters[3] in [0,n-1] then Error("invalid wire sizes"); fi;
        rows:=List([1..parameters[1]+n-1],i->ACRead(stream,4));
        legs:=List([1..parameters[2]],i->ACRead(stream,4));
        return ACWireSchedule(n-1,rows,legs,ACRead(stream,parameters[3]));
    elif op="producer_nodes" then
        parameters:=ACRead(stream,initial);
        if Minimum(parameters)<1 then Error("missing producer edges"); fi;
        return Concatenation(List(parameters,i->ACProducerNodes(ACRead(stream,i))));
    elif op="window_order" then
        rows:=[];
        for i in [1..n] do
            parameters:=ACRead(stream,initial);
            if Minimum(parameters)<0 then Error("negative window size"); fi;
            Add(rows,[parameters,ACRead(stream,parameters[5]),ACRead(stream,parameters[6])]);
        od;
        return ACWindowOrder(rows);
    elif op="window_demand" then
        width:=ACRead(stream,initial)[1];
        if not width in [2,4,6] then Error("invalid window demand width"); fi;
        return ACWindowDemand(List([1..n],i->ACRead(stream,width)));
    elif op="unclaimed" then
        return ACUnclaimed(List([1..n],i->ACRead(stream,initial)));
    elif op="observation_agenda" then
        return ACObservationAgenda(List([1..n],i->ACRead(stream,initial)));
    elif op="anti_unify" then
        parameters:=ACRead(stream,initial); rows:=[];
        for i in [1..n] do
            a:=ACRead(stream,4);
            if a[4]<0 then Error("invalid term arity"); fi;
            Add(rows,Concatenation(a{[1..3]},ACRead(stream,a[4])));
        od;
        return ACAntiUnify(rows,parameters);
    elif op="order_bounds" then
        parameters:=ACRead(stream,initial); rows:=[];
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
    elif op="order_covers" then
        parameters:=ACRead(stream,initial);
        if n=1 and parameters[2]>=0 then
            if parameters[1]=-2 then return Concatenation([0],Flat(ACOrderedCovers(parameters[2]))); fi;
            if parameters[1]=-1 then
                m:=ACRead(stream,1)[1];
                if m<0 then Error("negative relation size"); fi;
                rows:=[];
                if m>0 then
                    a:=ACRead(stream,2*m);
                    rows:=List([1..m],i->[a[2*i-1],a[2*i]]);
                fi;
                revision:=ACRelationCovers(parameters[2],rows);
                return Concatenation([Length(revision.composite)],Flat(revision.composite),Flat(revision.direct));
            fi;
        fi;
        if Minimum(parameters)<0 then Error("invalid order lengths"); fi;
        return ACOrderCovers(parameters[1],List([2..n+1],i->ACRead(stream,parameters[i])));
    elif op="measure_intervals" then
        return ACMeasureIntervals(List([1..n],i->ACRead(stream,initial)));
    elif op="occupied_gap" then
        rows:=[];
        for i in [1..n] do
            a:=ACRead(stream,initial);
            if Minimum(a)<1 then Error("unbound common line"); fi;
            Add(rows,[ACRead(stream,a[1]),ACRead(stream,a[2])]);
        od;
        return ACOccupiedGap(rows);
    elif op="numeric_roles" then
        return ACNumericRoles(ACRead(stream,initial));
    elif op="role_pushout" then
        rows:=[];
        for i in [1..n] do
            a:=ACRead(stream,initial);
            if a[1]<>2 or a[2]<0 or a[3]<0 then Error("invalid role span version or widths"); fi;
            Add(rows,[ACRead(stream,a[2]),ACRead(stream,a[2]),
                      ACRead(stream,a[3]),ACRead(stream,a[3]),
                      ACRead(stream,a[3]),ACRead(stream,a[3])]);
        od;
        return ACRolePushout(rows);
    elif op="window_review" then
        return ACWindowReview(ACRead(stream,initial));
    elif op="construction_slice" then
        return ACConstructionSlice(n,ACRead(stream,initial));
    elif op="fit_role" then
        parameters:=ACRead(stream,initial); m:=parameters[1];
        if parameters in [[-1,1],[-1,2]] then
            width:=parameters[2];
            revision:=ACRead(stream,9);
            answers:=[];
            for i in [1..n] do
                parameters:=ACRead(stream,3);
                legs:=ACReadRole(stream,parameters[1],parameters[2]);
                rows:=ACBoundRole(legs[1],legs[2],legs[3],revision,ACReadGroup(stream,3),parameters[3],width);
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
    local stream, request, session, seq, ops, op, answer, n, state, shape, version, shapes;
    stream:=rec(source:=InputTextUser(),buffer:="",offset:=0); state:=rec(partitions:=[],gains:=[],readers:=fail,generation:=0);
# BEGIN generated from gap/ActionCognition/protocol.tsv
    version:=27;
    ops:=["matches","cover","binding","visible","preimage","projection","factor","finite","minima","partitions","incidence","rebuild","offsets","inverse","rebind","restrict","trial_order","obligations","synthesize","interpret","derive","consume","retire","constructions","squares","glue","scope_train","scope_apply","leaders","service_plan","service_order","service_front","deadline","round","duties","comparison","preserve_scope","preserve","tied_probes","transfer","gain_program","modify_generator","authority","gain_select","reader_policy","information_orders","role_review","history_paths","history_feedback","projection_review","role_witnesses","revision_roots","revision_trial","concepts","rational_rank","joint_search","join_support","integer_expressions","wire_schedule","producer_nodes","window_order","window_demand","unclaimed","observation_agenda","anti_unify","order_bounds","order_covers","measure_intervals","occupied_gap","numeric_roles","role_pushout","window_review","construction_slice","fit_role","public_domain","finite_terms","search_inventory","member_quotients","predicate_regions"];
    shapes:=[[1,0,0,2],[1,0,0,8],[1,0,1,0],[1,64,0,1],[1,0,0,1],[1,0,1,0],[1,0,1,0],[0,0,1,0],[1,0,0,1],[1,0,0,1],[1,0,0,4],[1,0,1,0],[1,0,0,1],[1,0,0,1],[1,0,0,2],[1,0,0,2],[1,0,0,10],[1,0,0,1],[1,0,0,2],[1,0,0,2],[1,0,0,1],[1,0,0,3],[1,0,0,1],[1,2,0,-1],[1,0,0,1],[1,0,1,0],[1,0,0,4],[1,0,0,4],[1,0,0,2],[1,0,0,1],[1,0,6,0],[1,0,0,7],[1,0,0,3],[1,0,3,0],[1,0,0,2],[1,0,0,2],[1,0,0,2],[1,0,0,2],[1,0,0,1],[1,0,0,1],[1,0,0,2],[1,0,0,1],[1,0,0,1],[1,0,0,1],[1,0,0,1],[1,0,6,0],[1,0,0,2],[1,0,0,3],[1,0,0,1],[1,0,0,2],[1,0,0,2],[1,0,0,2],[1,0,2,0],[1,0,0,3],[1,0,0,1],[1,0,0,6],[1,0,0,1],[1,0,1,0],[1,0,0,3],[1,0,1,0],[1,0,0,6],[1,0,0,1],[1,0,0,9],[1,0,0,5],[1,0,0,2],[1,0,0,2],[1,0,1,1],[1,0,0,10],[1,0,0,2],[1,0,1,0],[1,0,0,3],[1,1,0,8],[1,0,0,2],[1,0,0,2],[1,7,0,7],[1,0,0,6],[1,1,0,-1],[1,0,0,3],[1,0,0,1]];
# END generated protocol
    request:=ACRead(stream,5);
    session:=request[2];
    if request<>[version,session,0,0,0] or session<=0 then Error("invalid action handshake"); fi;
    Print("ready ",version," ",session," 0 ",GAPInfo.Version," ",GAPInfo.PackagesLoaded.cap[2]," ",
          GAPInfo.PackagesLoaded.finsetsforcap[2]," ",JoinStringsWithSeparator(ops,","),"\n");
    seq:=0;
    while true do
        request:=ACRead(stream,5);
        seq:=seq+1;
        if request{[1..3]}<>[version,session,seq] then Error("stale action request"); fi;
        op:=request[4]; n:=request[5];
        if op=0 and n=0 then break; fi;
        if not op in [1..Length(ops)] then Error("undeclared action question"); fi;
        shape:=shapes[op];
        if n<shape[1] or (shape[2]<>0 and n>shape[2]) then Error("invalid operation size"); fi;
        answer:=ACRequest(stream,ops[op],n,state,shape[3]*n+shape[4]);
        Print(ops[op]," ",version," ",session," ",seq," ",Length(answer)," ",
              JoinStringsWithSeparator(List(answer,String)," "),"\n");
    od;
    Print("finished ",version," ",session," ",seq," ",ActionMetrics.blocks," ",
          Number([1..Length(ActionShapes)],k->IsBound(ActionShapes[k])),"\n");
    CloseStream(stream.source);
end;
ACRequireFiniteOperations(CanCompute);
ACRequireMemberQuotient();
ACServe();
QUIT_GAP(0);
