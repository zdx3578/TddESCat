# Independent finite comparison, including all observed truth images.
ACTestPredicateImages:=function(images)
    local count,codes,expected,i,j,rows,bad,domain;
    count:=0;
    for codes in images do
        expected:=[Length(codes)];
        for i in [1..9] do
            rows:=Positions(codes,i);
            Append(expected,[Length(rows)]);
            Append(expected,rows);
        od;
        for j in [2,4] do
            bad:=Positions(codes,j);
            if not IsEmpty(bad) then
                Append(expected,[-Length(bad)]);
                Append(expected,bad);
            else
                domain:=Positions(codes,5);
                Append(expected,[Length(domain)]);
                Append(expected,domain);
            fi;
        od;
        if ACPredicateRegions(codes)<>expected then Error("incorrect predicate regions"); fi;
        count:=count+1;
        if count mod 32=0 then Print("predicate images checked ",count," at ",Runtime()," ms\n"); fi;
    od;
    Print("finite predicate images ",count,"\n");
end;
# Cover both directions, missing values and the full joint image in the
# default suite. The separate exhaustive check traverses all 512 images.
ACTestPredicateImages(Concatenation([[],[1..9],[1,2,4,5],[1,5,9],[3,6,7,8],[1,3,4,5,6,9]],
    List([1..9],i->[i])));
