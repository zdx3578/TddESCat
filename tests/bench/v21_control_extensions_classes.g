# Each row stores multiplicities and sets of distinct concrete colour readings.
# Neither copies of one value nor pairs of actual individual slots are expanded.
if LoadPackage("FinSetsForCAP",false) <> true then Error("missing FinSetsForCAP"); fi;
SetPrintFormattingStatus("*stdout*",false);

ReadCoverage := function(flat)
    local position,rows,coefficients,table,left,right,i,n,m,u,v,labels,counts,colours,
          column,a,b,c,d,p,q,equal,unequal,cardinality,reach,result,k;
    rows:=[]; left:=[]; right:=[]; position:=1;
    while position <= Length(flat) do
        i:=Length(rows)+1;
        n:=flat[position]; m:=flat[position+1];
        u:=flat[position+2]; v:=flat[position+3];
        if Minimum(n,m,u)<=0 or u>n or v<0 or v>m then Error("bad multiplicity"); fi;
        position:=position+4;
        Add(rows,[n,m]);
        Append(left,List(flat{[position..position+u-1]},x->[i,x+1]));
        position:=position+u;
        if v=0 then
            Append(right,List(flat{[position-u..position-1]},x->[i,x+1]));
        else
            Append(right,List(flat{[position..position+v-1]},x->[i,x+1]));
        fi;
        position:=position+v;
    od;
    if Length(left)*Length(right)>65536 then Error("oversized colour fibre"); fi;
    labels:=FinSet1(Length(rows));
    counts:=FinSet1(Maximum(Concatenation(rows)));
    colours:=FinSet1(Maximum(List(Concatenation(left,right),x->x[2])));
    column:=function(items,index,target)
        return MapOfFinSets(FinSet1(Length(items)),List(items,t->t[index]),target);
    end;
    cardinality:=EmbeddingOfEqualizer([column(rows,1,counts),column(rows,2,counts)]);
    a:=column(left,1,labels); b:=column(right,1,labels);
    c:=column(left,2,colours); d:=column(right,2,colours);
    p:=ProjectionInFactorOfFiberProduct([a,b],1);
    q:=ProjectionInFactorOfFiberProduct([a,b],2);
    if PreCompose(p,a)<>PreCompose(q,b) then Error("wrong colour class"); fi;
    equal:=EmbeddingOfEqualizer([PreCompose(p,c),PreCompose(q,d)]);
    coefficients:=AsList(PreCompose(p,a));
    unequal:=Difference([1..Length(coefficients)],Set(AsList(equal)));
    reach:=Set(coefficients{AsList(equal)});
    table:=Set(coefficients{unequal});
    result:=List(rows,x->0);
    for i in AsList(cardinality) do result[i]:=1; od;
    for k in reach do result[k]:=result[k]+2; od;
    for k in table do result[k]:=result[k]+4; od;
    Print(JoinStringsWithSeparator(List(result,String)," "),"\n");
end;

CoverageRequests := function(stream)
    local line;
    Print("native ",GAPInfo.Version," ",PackageInfo("CAP")[1].Version," ",
        PackageInfo("FinSetsForCAP")[1].Version,"\n");
    while true do
        line:=ReadLine(stream);
        if line=fail then Error("incomplete stream"); fi;
        if line="end\n" then break; fi;
        ReadCoverage(List(SplitString(line,""," \r\t\n"),Int));
    od;
end;

CoverageRequests(InputTextUser());
QUIT;
