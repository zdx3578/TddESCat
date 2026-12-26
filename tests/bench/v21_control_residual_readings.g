# Each row is one candidate assignment and all its bound readers.  The
# application to concrete sites, commands and roles is expanded separately.
if LoadPackage("FinSetsForCAP",false) <> true then Error("missing FinSetsForCAP"); fi;
SetPrintFormattingStatus("*stdout*",false);

ResidualCost := rec(pairs:=0,total:=0,largest:=0,empty:=0);
ResidualIntersection := function(inclusions)
    local active,ordered,i,pair,size;
    # Each intermediate is a subobject of the same source. A single n-ary
    # call may materialise the product of all supports before checking equality.
    ordered:=ShallowCopy(inclusions);
    SortBy(ordered,inc->Length(AsList(inc)));
    active:=ordered[1];
    for i in [2..Length(ordered)] do
        if IsEmpty(AsList(active)) then
            ResidualCost.empty:=ResidualCost.empty+Length(ordered)-i+1;
            break;
        fi;
        pair:=[active,ordered[i]];
        size:=Length(AsList(active))*Length(AsList(ordered[i]));
        ResidualCost.pairs:=ResidualCost.pairs+1;
        ResidualCost.total:=ResidualCost.total+size;
        ResidualCost.largest:=Maximum(ResidualCost.largest,size);
        active:=PreCompose(ProjectionInFactorOfFiberProduct(pair,1),active);
    od;
    return active;
end;

ResidualComplement := function(domain,inclusion)
    local left,right;
    left:=ClassifyingMorphismOfSubobject(inclusion);
    right:=ClassifyingMorphismOfSubobject(MapOfFinSets(FinSet1(0),[],domain));
    return EmbeddingOfEqualizer([left,right]);
end;

ResidualAnswers := function(width,flat)
    local domain,colours,rows,read,target,missing,positive,allowed,omit,parts,record,
          shared,compatible,prior,direct;
    if width<3 or Length(flat)=0 or Length(flat) mod width<>0 or fail in flat then Error("shape"); fi;
    rows:=List([1..Length(flat)/width],i->flat{[width*i-width+1..width*i]});
    if not ForAll(rows,t->t[1]>=0 and ForAll(t,x->x>=-1 and x<256)) then Error("value"); fi;
    domain:=FinSet1(Length(rows));
    colours:=FinSet1(Maximum(flat)+2);
    read:=k->MapOfFinSets(domain,List(rows,t->t[k]+2),colours);
    target:=read(1);
    missing:=MapOfFinSets(domain,List(rows,t->1),colours);
    positive:=k->EmbeddingOfEqualizer([target,read(k)]);
    omit:=inc->ResidualComplement(domain,inc);
    # Unknown readers have no veto and also give no positive support.
    allowed:=k->omit(ResidualIntersection([omit(positive(k)),omit(EmbeddingOfEqualizer([missing,read(k)]))]));
    prior:=allowed(2);
    direct:=allowed(3);
    compatible:=ResidualIntersection([prior,direct]);
    shared:=MapOfFinSets(FinSet1(0),[],domain);
    if width>=5 then
        shared:=ResidualIntersection(List([4..width],positive));
    fi;
    parts:=List(rows,t->0);
    record:=function(inc,bit)
        local i;
        for i in AsList(inc) do parts[i]:=parts[i]+bit; od;
    end;
    record(prior,1);
    record(direct,2);
    record(positive(3),4);
    record(shared,8);
    record(positive(2),16);
    record(ResidualIntersection([compatible,shared]),32);
    record(ResidualIntersection([compatible,positive(3)]),64);
    Print(JoinStringsWithSeparator(List(parts,String)," "),"\n");
end;

ResidualRequests := function(stream)
    local line,values;
    Print("native ",GAPInfo.Version," ",PackageInfo("CAP")[1].Version," ",
        PackageInfo("FinSetsForCAP")[1].Version,"\n");
    while true do
        line:=ReadLine(stream);
        if line=fail then Error("incomplete stream"); fi;
        if line="end\n" then break; fi;
        values:=List(SplitString(line,""," \r\t\n"),Int);
        ResidualAnswers(values[1],values{[2..Length(values)]});
    od;
end;

ResidualRequests(InputTextUser());
Print("cost ",ResidualCost.pairs," ",ResidualCost.total," ",ResidualCost.largest,
    " ",ResidualCost.empty,"\n");
QUIT;
