# The first two states are terminal. Remaining states are opaque labels.
if LoadPackage("FinSetsForCAP",false)<>true then Error("FinSetsForCAP required"); fi;
SetPrintFormattingStatus("*stdout*",false);
ReadRow:=stream->List(SplitString(ReadLine(stream),""," \t\n\r"),Int);
EmitList:=function(label,values)
    local number;
    Print(label);
    for number in values do Print(" ",number); od;
    Print("\n");
end;
Solve:=function(stream)
    local size,commands,domain,labels,transitions,readout,signature,history,refined,
          leaders,edges,quotient,induced,actions,transition,points,leg,failed,
          index,compose,table,group,distances,progress,depth,options,position;
    size:=ReadRow(stream);
    points:=[1..size[1]];
    commands:=[1..size[2]];
    domain:=FinSet1(size[1]);
    transitions:=List(commands,cmd->MapOfFinSets(domain,ReadRow(stream),domain));
    labels:=List(points,p->Minimum(p,3));
    history:=[1];
    while true do
        readout:=MapOfFinSets(domain,labels,FinSet1(Maximum(labels)));
        signature:=TransposedMat(Concatenation([labels],List(transitions,
                     transition->AsList(PreCompose(transition,readout)))));
        refined:=List(signature,line->Position(signature,line));
        if Length(Set(refined))=Last(history)+2 then break; fi;
        labels:=refined;
        Add(history,Length(Set(refined))-2);
    od;
    # A generator relates each state to its class representative.
    leaders:=List(labels,value->Position(labels,value));
    edges:=[IdentityMorphism(domain),MapOfFinSets(domain,leaders,domain)];
    quotient:=ProjectionOntoCoequalizer(edges);
    if Cardinality(Range(quotient))<>Last(history)+2 then Error("class count"); fi;
    EmitList("classes",history);
    EmitList("mapping",AsList(quotient));
    table:=[];
    for transition in transitions do
        compose:=PreCompose(transition,quotient);
        if PreCompose(edges[1],compose)<>PreCompose(edges[2],compose) then Error("incompatible action"); fi;
        induced:=UniversalMorphismFromCoequalizer(edges,compose);
        if PreCompose(quotient,induced)<>compose then Error("action did not descend"); fi;
        Add(table,AsList(induced));
        EmitList("action",Last(table));
    od;
    # Compute distances on the induced operations only.
    distances:=List([1..Cardinality(Range(quotient))],unused->-1);
    distances[AsList(quotient)[2]]:=0;
    depth:=0;
    repeat
        progress:=false;
        for position in [1..Length(distances)] do
            if distances[position]<0 and ForAny(table,move->distances[move[position]]=depth) then
                progress:=true;
                distances[position]:=depth+1;
            fi;
        od;
        depth:=depth+1;
    until not progress;
    EmitList("distance",distances);
    # For every positive distance intersect decreasing choices over its whole fiber.
    for depth in [1..Maximum(distances)] do
        group:=Filtered([1..Length(distances)],index->distances[index]=depth);
        options:=Filtered(commands,index->ForAll(group,position->
                         distances[table[index][position]]=depth-1));
        EmitList("common",Concatenation([depth],options));
    od;
end;
Solve(InputTextUser());
QUIT;
