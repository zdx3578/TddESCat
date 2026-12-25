if LoadPackage("FinSetsForCAP",false)<>true then Error("FinSetsForCAP required"); fi;
SetPrintFormattingStatus("*stdout*",false);

# Each line contains a group address list and exact equality classes of the
# full colour word of each member, in the same order. Codes are group local.
CheckAction := function(stream,header)
    local row,total,labels,raw,coarse,refined,point,leader,current,entry,words,
          domain,range,identity,endpoint,window,signature,legs,fine,legal,
          projection,descent,conflicts,extra,count,impacted,subset;
    total:=Int(header[3]);
    coarse:=[]; refined:=[]; labels:=[];
    conflicts:=0; impacted:=0; extra:=0;
    for row in [1..total] do
        raw:=SplitString(ReadLine(stream),""," \n\t\r");
        words:=List(raw{[2..Length(raw)]},Int);
        if Length(Set(words))>1 then
            conflicts:=conflicts+1;
            impacted:=impacted+Length(words);
        fi;
        leader:=Length(coarse)+1;
        current:=[];
        for entry in words do
            point:=Length(coarse)+1;
            if not IsBound(current[entry]) then
                current[entry]:=point;
                extra:=extra+1;
            fi;
            Add(coarse,leader);
            Add(refined,current[entry]);
            Add(labels,entry);
        od;
    od;
    count:=Length(coarse);
    domain:=FinSet1(count);
    range:=FinSet1(Maximum(labels));
    identity:=IdentityMorphism(domain);
    endpoint:=MapOfFinSets(domain,coarse,domain);
    window:=MapOfFinSets(domain,refined,domain);
    signature:=MapOfFinSets(domain,labels,range);
    legs:=[identity,endpoint];
    legal:=PreCompose(endpoint,signature)=signature;
    if legal<>(conflicts=0) then Error("descent mismatch"); fi;
    subset:=EmbeddingOfEqualizer([signature,PreCompose(endpoint,signature)]);
    if Length(AsList(subset))=count and conflicts>0 then Error("missing witness"); fi;
    if Cardinality(Coequalizer(legs))<>total then Error("incorrect original quotient"); fi;
    fine:=[identity,window];
    if PreCompose(window,signature)<>signature then Error("unstable refinement"); fi;
    projection:=ProjectionOntoCoequalizer(fine);
    descent:=UniversalMorphismFromCoequalizer(fine,signature);
    if Cardinality(Range(projection))<>extra or PreCompose(projection,descent)<>signature
        then Error("failed factorization"); fi;
    Print(header[1],",",header[2],",",total,",",count,",",conflicts,",",impacted,",",extra,
        ",",count-Length(AsList(subset)),"\n");
end;
RunChecks:=function(stream)
    local line;
    Print("game,step,groups,members,split_groups,affected_members,refined,unequal_to_anchor\n");
    while true do
        line:=ReadLine(stream);
        if line=fail then break; fi;
        CheckAction(stream,SplitString(line,""," \n\t\r"));
    od;
end;
RunChecks(InputTextUser());
QUIT;
