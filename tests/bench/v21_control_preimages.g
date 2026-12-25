# On observed commands only, classify answer atoms and pull back the predicate.
if LoadPackage("FinSetsForCAP",false) <> true then Error("missing FinSetsForCAP"); fi;
SetPrintFormattingStatus("*stdout*",false);

ControlPreimage := function(arrow,metric,desired)
    local subset,predicate,truth,projection;
    subset:=EmbeddingOfEqualizer([metric,desired]);
    predicate:=ClassifyingMorphismOfSubobject(subset);
    truth:=ClassifyingMorphismOfSubobject(IdentityMorphism(FinSet1(1)));
    projection:=ProjectionInFactorOfFiberProduct([PreCompose(arrow,predicate),truth],1);
    return Set(AsList(ImageEmbedding(projection)));
end;

RecoverCommands := function(data)
    local entries,atoms,readings,arrow,achieved,codomain,quantities,zeros,full,miss,exact,combined,i;
    if Length(data)=0 or Length(data) mod 3<>0 or fail in data then Error("invalid table"); fi;
    entries:=List([1..Length(data)/3],i->data{[3*i-2..3*i]});
    if not ForAll(entries,e->e[1]>0 and e[2]>=0 and e[2]<=e[1] and e[3] in [0,1]) then
        Error("invalid observed coverage");
    fi;
    atoms:=Set(entries);
    readings:=FinSet1(Length(atoms));
    arrow:=MapOfFinSets(FinSet1(Length(entries)),List(entries,e->PositionSorted(atoms,e)),readings);
    codomain:=FinSet1(Maximum(List(atoms,First))+1);
    achieved:=MapOfFinSets(readings,List(atoms,e->e[2]+1),codomain);
    quantities:=MapOfFinSets(readings,List(atoms,e->e[1]+1),codomain);
    zeros:=MapOfFinSets(readings,List(atoms,e->1),codomain);
    full:=ControlPreimage(arrow,achieved,quantities);
    miss:=ControlPreimage(arrow,achieved,zeros);
    exact:=ControlPreimage(arrow,MapOfFinSets(readings,List(atoms,e->e[3]+1),FinSet1(2)),
                           MapOfFinSets(readings,List(atoms,e->2),FinSet1(2)));
    combined:=Intersection(full,exact);
    for i in [1..Length(entries)] do
        if i in combined then Print("5");
        elif i in full then Print("1");
        elif i in miss then Print("2");
        else Print("0"); fi;
    od;
    Print("\n");
end;

ControlStream := function(input)
    local line;
    Print("native ",GAPInfo.Version," ",PackageInfo("CAP")[1].Version," ",
          PackageInfo("FinSetsForCAP")[1].Version,"\n");
    while true do
        line:=ReadLine(input);
        if line=fail then Error("missing terminator"); fi;
        if line="end\n" then break; fi;
        RecoverCommands(List(SplitString(line,""," \r\t\n"),Int));
    od;
end;

ControlStream(InputTextUser());
QUIT;
