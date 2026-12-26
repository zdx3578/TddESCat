# Each element indexes a public requested value and the two readings at
# the very same site. The undecided atom has a separate colour outside
# the measurement domain. An undecided reader cannot deny a target.
if LoadPackage("FinSetsForCAP",false) <> true then Error("missing FinSetsForCAP"); fi;
SetPrintFormattingStatus("*stdout*",false);

MemberConjunction := function(first,second)
    local projection;
    projection:=ProjectionInFactorOfFiberProduct([first,second],1);
    return PreCompose(projection,first);
end;

MemberComplement := function(domain,subobject)
    local predicate,negative;
    predicate:=ClassifyingMorphismOfSubobject(subobject);
    negative:=ClassifyingMorphismOfSubobject(MapOfFinSets(FinSet1(0),[],domain));
    return EmbeddingOfEqualizer([predicate,negative]);
end;

MemberAnswer := function(domain,desired,observed,silent)
    local hit,missing,reject;
    hit:=EmbeddingOfEqualizer([desired,observed]);
    missing:=EmbeddingOfEqualizer([silent,observed]);
    reject:=MemberConjunction(MemberComplement(domain,hit),MemberComplement(domain,missing));
    return rec(hit:=hit,missing:=missing,reject:=reject);
end;

MemberPreimages := function(data)
    local rows,domain,values,lift,target,silent,trial,control,strict,common,classes,assign,i;
    if Length(data)=0 or Length(data) mod 3<>0 or fail in data then Error("member shape"); fi;
    rows:=List([1..Length(data)/3],i->data{[3*i-2..3*i]});
    if not ForAll(rows,t->t[1]>=0 and ForAll(t,v->v>=-1 and v<256)) then Error("colour outside domain"); fi;
    values:=FinSet1(Maximum(data)+2);
    domain:=FinSet1(Length(rows));
    lift:=k->MapOfFinSets(domain,List(rows,t->t[k]+2),values);
    target:=lift(1);
    silent:=MapOfFinSets(domain,List(rows,t->1),values);
    trial:=MemberAnswer(domain,target,lift(2),silent);
    control:=MemberAnswer(domain,target,lift(3),silent);
    strict:=AsList(MemberConjunction(trial.hit,control.reject));
    common:=AsList(MemberConjunction(trial.hit,control.hit));
    classes:=List(rows,x->0);
    assign:=function(group,code)
        local i;
        for i in AsList(group) do classes[i]:=classes[i]+code; od;
    end;
    assign(trial.hit,3); assign(trial.reject,6);
    assign(control.hit,1); assign(control.reject,2);
    if Set(strict)<>Filtered([1..Length(rows)],i->classes[i]=5) or
       Set(common)<>Filtered([1..Length(rows)],i->classes[i]=4) then
        Error("control pullback changed the common binding");
    fi;
    for i in [1..Length(rows)] do Print(classes[i]); od;
    Print("\n");
end;

MemberStream := function(input)
    local line;
    Print("native ",GAPInfo.Version," ",PackageInfo("CAP")[1].Version," ",
          PackageInfo("FinSetsForCAP")[1].Version,"\n");
    while true do
        line:=ReadLine(input);
        if line=fail then Error("missing terminator"); fi;
        if line="end\n" then break; fi;
        MemberPreimages(List(SplitString(line,""," \r\t\n"),Int));
    od;
end;

MemberStream(InputTextUser());
QUIT;
