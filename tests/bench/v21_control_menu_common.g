# Intersect target fibres over the same quotient of actual commands.
# Pulling back along the singleton truth value bounds each product by the live class count.
if LoadPackage("FinSetsForCAP",false) <> true then Error("missing FinSetsForCAP"); fi;
SetPrintFormattingStatus("*stdout*",false);

CommonActions := function(data)
    local n,base,live,truth,one,cursor,values,desired,hit,member,table,result,projection;
    n:=data[1];
    if n<1 or Length(data)=1 or (Length(data)-1) mod n<>0 then Error("bad action table"); fi;
    base:=FinSet1(n);
    live:=IdentityMorphism(base);
    one:=FinSet1(1);
    truth:=ClassifyingMorphismOfSubobject(IdentityMorphism(one));
    desired:=MapOfFinSets(base,List([1..n],i->2),FinSet1(2));
    cursor:=2;
    result:=[];
    while cursor<=Length(data) do
        values:=data{[cursor..cursor+n-1]};
        table:=MapOfFinSets(base,values,FinSet1(2));
        hit:=EmbeddingOfEqualizer([table,desired]);
        member:=ClassifyingMorphismOfSubobject(hit);
        projection:=ProjectionInFactorOfFiberProduct([PreCompose(live,member),truth],1);
        live:=PreCompose(projection,live);
        Add(result,Length(AsList(live)));
        if Last(result)=0 then break; fi;
        cursor:=cursor+n;
    od;
    Print(JoinStringsWithSeparator(List(result,String)," "),":",
          JoinStringsWithSeparator(List(Set(AsList(live)),String)," "),"\n");
end;

CommonStream := function(source)
    local line;
    Print("native ",GAPInfo.Version," ",PackageInfo("CAP")[1].Version," ",
          PackageInfo("FinSetsForCAP")[1].Version,"\n");
    while true do
        line:=ReadLine(source);
        if line=fail then Error("incomplete queries"); fi;
        if line="end\n" then break; fi;
        CommonActions(List(SplitString(line,""," \r\t\n"),Int));
    od;
end;

CommonStream(InputTextUser());
QUIT;
