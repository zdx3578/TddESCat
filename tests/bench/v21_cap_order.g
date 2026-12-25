# Match each outgoing value to its own next requirement. The slot
# number is part of the codomain, so repeated colours cannot cross-link.
if LoadPackage("FinSetsForCAP",false) <> true then Error("FinSetsForCAP required"); fi;
SetPrintFormattingStatus("*stdout*",false);

OrderedJoin := function(numbers)
    local changes,width,sites,palette,keys,incoming,outgoing,left,right,pull,p,q,
          keep,initial,observed,returns,bad,matched,slot;
    if fail in numbers or Length(numbers)<4 or Length(numbers) mod 2<>0
        or Minimum(numbers)<0 or Maximum(numbers)>255 then Error("phase input"); fi;
    changes:=QuoInt(Length(numbers),2)-1;
    width:=Maximum(numbers)+1;
    sites:=FinSet1(changes+1);
    palette:=FinSet1(width);
    keys:=FinSet1((changes+1)*width);
    incoming:=Concatenation(List([1..changes],i->numbers[2*i+1]),[numbers[2]]);
    outgoing:=Concatenation([numbers[1]],List([1..changes],i->numbers[2*i+2]));
    left:=MapOfFinSets(sites,List([1..changes+1],i->(i-1)*width+1+outgoing[i]),keys);
    right:=MapOfFinSets(sites,Reversed(List([1..changes+1],i->(i-1)*width+1+incoming[i])),keys);
    pull:=[left,right];
    p:=ProjectionInFactorOfFiberProduct(pull,1);
    q:=ProjectionInFactorOfFiberProduct(pull,2);
    if PreCompose(p,left)<>PreCompose(q,right) then Error("unaligned handoff"); fi;
    keep:=AsList(ImageEmbedding(p));
    matched:=Set(keep);
    bad:=Difference([1..changes+1],matched);
    # Return the earliest observed restoration in edit order. The caller
    # retains the original window indices, including all silent windows.
    initial:=MapOfFinSets(FinSet1(changes),ListWithIdenticalEntries(changes,numbers[1]+1),palette);
    observed:=MapOfFinSets(FinSet1(changes),List([1..changes],i->1+outgoing[i+1]),palette);
    returns:=AsList(EmbeddingOfEqualizer([initial,observed]));
    slot:=0;
    if not IsEmpty(returns) then slot:=Minimum(returns); fi;
    Print("order ",Length(matched)," ",slot);
    for p in bad do Print(" ",p); od;
    Print("\n");
end;

OrderStream := function(stream)
    local line;
    Print("native ",GAPInfo.Version," ",PackageInfo("CAP")[1].Version," ",
          PackageInfo("FinSetsForCAP")[1].Version,"\n");
    while true do
        line:=ReadLine(stream);
        if line=fail then break; fi;
        OrderedJoin(List(SplitString(line,""," \n\t\r"),Int));
    od;
end;
OrderStream(InputTextUser());
QUIT;
