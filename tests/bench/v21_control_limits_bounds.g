# One atom represents openings with the same five truth values.  The
# application to each opening (including multiplicity) remains in the ledger.
if LoadPackage("FinSetsForCAP",false) <> true then Error("missing FinSetsForCAP"); fi;
SetPrintFormattingStatus("*stdout*",false);

LimitAnd := function(inclusions)
    local projection;
    projection:=ProjectionInFactorOfFiberProduct(inclusions,1);
    return PreCompose(projection,inclusions[1]);
end;

LimitComplement := function(domain,subset)
    local predicate,negative;
    predicate:=ClassifyingMorphismOfSubobject(subset);
    negative:=ClassifyingMorphismOfSubobject(MapOfFinSets(FinSet1(0),[],domain));
    return EmbeddingOfEqualizer([predicate,negative]);
end;

LimitBounds := function(bits)
    local domain,values,negative,zero,unblocked,absent,complete,exhausted,lower,upper,
          optimistic,entries,atoms,i,accumulate;
    if Length(bits)=0 or Length(bits) mod 5<>0 or not IsSubset([0,1],Set(bits)) then
        Error("bad coverage predicate");
    fi;
    atoms:=List([1..Length(bits)/5],i->bits{[5*i-4..5*i]});
    domain:=FinSet1(Length(atoms));
    values:=FinSet1(2);
    negative:=MapOfFinSets(domain,List(atoms,t->1),values);
    zero:=k->EmbeddingOfEqualizer([negative,MapOfFinSets(domain,List(atoms,t->1+t[k]),values)]);
    # Comparator hit, full hit by any other candidate, untried, missing, boundary.
    unblocked:=zero(1);
    absent:=zero(2);
    complete:=LimitAnd([absent,zero(3),zero(4)]);
    exhausted:=LimitAnd([complete,zero(5)]);
    lower:=LimitAnd([unblocked,LimitComplement(domain,absent)]);
    upper:=LimitAnd([unblocked,LimitComplement(domain,complete)]);
    optimistic:=LimitAnd([unblocked,LimitComplement(domain,exhausted)]);
    entries:=List(atoms,t->0);
    accumulate:=function(part,bit)
        local i;
        for i in AsList(part) do entries[i]:=entries[i]+bit; od;
    end;
    accumulate(lower,1); accumulate(upper,2); accumulate(optimistic,4);
    for i in entries do Print(i); od;
    Print("\n");
end;

Print("native ",GAPInfo.Version," ",PackageInfo("CAP")[1].Version," ",
    PackageInfo("FinSetsForCAP")[1].Version,"\n");
LimitBounds(List(SplitString(ReadLine(InputTextUser()),""," \r\t\n"),Int));
QUIT;
