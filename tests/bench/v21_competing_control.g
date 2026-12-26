# Rows are (occupation, measured command) in that order. Two compatible
# extremal images suffice to test an entire row for a common successor.
if LoadPackage("FinSetsForCAP",false) <> true then Error("FinSetsForCAP"); fi;
SetPrintFormattingStatus("*stdout*",false);

CompetingRead := function(stream)
    local line, values;
    line := ReadLine(stream);
    if line = fail then Error("incomplete diagram"); fi;
    values := List(SplitString(line,""," \r\n\t"),Int);
    if fail in values or IsEmpty(values) then Error("invalid diagram"); fi;
    return values;
end;

CompetingWrite := function(key, values)
    Print(key," ",JoinStringsWithSeparator(List(values,String)," "),"\n");
end;

CompetingJoint := function(space, targets)
    local shared, next, legs, left, right, result;
    shared := targets[1];
    for next in targets{[2..Length(targets)]} do
        legs := List([shared,next],xs->MapOfFinSets(FinSet1(Length(xs)),xs,space));
        left := ProjectionInFactorOfFiberProduct(legs,1);
        right := ProjectionInFactorOfFiberProduct(legs,2);
        result := PreCompose(left,legs[1]);
        if result <> PreCompose(right,legs[2]) then Error("goal mismatch"); fi;
        CompetingWrite("left",AsList(left));
        CompetingWrite("right",AsList(right));
        shared := Set(AsList(result));
    od;
    return shared;
end;

CompetingLayers := function(n, space, source, target, scope, goals)
    local yes, distances, remaining, frontier, depth, flags, active, vertex, edge, layer;
    yes := MapOfFinSets(Source(target),List(AsList(target),x->2),FinSet1(2));
    distances := List([1..n],x->-1);
    remaining := ShallowCopy(scope);
    frontier := Intersection(scope,goals);
    depth := 0;
    while Length(frontier)>0 do
        SubtractSet(remaining,frontier);
        flags := List([1..n],x->1);
        for vertex in frontier do
            flags[vertex] := 2;
            distances[vertex] := depth;
        od;
        active := MapOfFinSets(space,flags,FinSet1(2));
        edge := EmbeddingOfEqualizer([PreCompose(target,active),yes]);
        layer := Set(AsList(PreCompose(edge,source)));
        CompetingWrite("preimage",layer);
        frontier := Intersection(remaining,layer);
        depth := depth+1;
    od;
    CompetingWrite("distances",distances);
end;

CompetingSolve := function(stream, head)
    local n, arity, goals, states, rows, space, labels, left, right, source, target, agreement, joint, sub;
    n := head[1];
    arity := head[2];
    if Length(head)<>3 or Minimum(head)<=0 then Error("empty control diagram"); fi;
    space := FinSet1(n);
    states := [1..n];
    rows := FinSet1(n*arity);
    labels := List([1..n*arity],i->QuoInt(i-1,arity)+1);
    left := MapOfFinSets(rows,CompetingRead(stream),space);
    right := MapOfFinSets(rows,CompetingRead(stream),space);
    agreement := EmbeddingOfEqualizer([left,right]);
    source := PreCompose(agreement,MapOfFinSets(rows,labels,space));
    target := PreCompose(agreement,left);
    if target <> PreCompose(agreement,right) then Error("nonuniform step"); fi;
    goals := List([1..head[3]],i->CompetingRead(stream));
    CompetingWrite("agreement",AsList(agreement));
    joint := CompetingJoint(space,goals);
    CompetingWrite("joint",joint);
    CompetingLayers(n,space,source,target,states,joint);
    if Length(goals)>1 then
        for sub in goals do
            CompetingLayers(n,space,source,target,sub,joint);
        od;
    fi;
    Print("complete\n");
end;

CompetingServe := function()
    local stream, head;
    stream := InputTextUser();
    Print("versions ",GAPInfo.Version," ",PackageInfo("CAP")[1].Version," ",
          PackageInfo("FinSetsForCAP")[1].Version,"\n");
    while true do
        head := CompetingRead(stream);
        if head=[0] then break; fi;
        CompetingSolve(stream,head);
    od;
    Print("done\n");
end;
CompetingServe();
QUIT;
