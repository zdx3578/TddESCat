# Independent finite-set interpreter. Inputs are plain data, never GAP code.
if LoadPackage("FinSetsForCAP",false)<>true then Error("FinSetsForCAP required"); fi;
SetPrintFormattingStatus("*stdout*",false);

BindingDecode:=function(wire)
    local program,results,order,item,fields,symbol,port,args,mask,inputs,
          ids,i,j;
    program:=[]; results:=[]; order:=[];
    for item in SplitString(wire,";") do
        fields:=SplitString(item,",");
        if Length(fields)<2 then return fail; fi;
        symbol:=fields[1]; port:=Int(fields[2]); args:=List(fields{[3..Length(fields)]},Int);
        if ForAny(args,i->not IsInt(i) or i<1 or i>Length(results)) then return fail; fi;
        if symbol="input//1/0" then
            if not (port in [1,2]) or not IsEmpty(args) then return fail; fi;
            mask:=1;
        else
            if port<>0 then return fail; fi;
            inputs:=results{args};
            if symbol="image/1/0/1" and inputs=[1] then mask:=0;
            elif symbol="meet/0.1/1/0" and inputs=[0,1] then mask:=1;
            elif symbol="complement/0/0/0" and inputs=[0] then mask:=0;
            elif symbol="complement/1/1/0" and inputs=[1] then mask:=1;
            elif symbol in ["meet/0.0/0/0","union/0.0/0/0","difference/0.0/0/0"] and
                 inputs=[0,0] then mask:=0;
            elif symbol in ["meet/1.1/1/0","union/1.1/1/0","difference/1.1/1/0"] and
                 inputs=[1,1] then mask:=1;
            else return fail; fi;
        fi;
        Add(results,mask);
        ids:=[];
        for i in args do
            for j in order[i] do if not j in ids then Add(ids,j); fi; od;
        od;
        Add(ids,Length(results)); Add(order,ids);
        Add(program,[SplitString(symbol,"/")[1],port,args]);
    od;
    if IsEmpty(results) or Last(results)<>1 or Last(order)<>[1..Length(results)] then return fail; fi;
    return program;
end;

# A scalar is the full set or the empty set. Membership of a member in
# the result is tested by the equalizer with the constant true arrow.
BindingRun:=function(program,cols)
    local domain,columns,values,node,a,op,x,truth,expected,accepted;
    domain:=[1..Length(cols[1])];
    columns:=List(cols,v->Filtered(domain,i->v[i]='1'));
    values:=[];
    for node in program do
        op:=node[1]; a:=values{node[3]};
        if op="input" then x:=columns[node[2]];
        elif op="image" then if IsEmpty(a[1]) then x:=[]; else x:=domain; fi;
        elif op="complement" then x:=Difference(domain,a[1]);
        elif op="union" then x:=Union(a[1],a[2]);
        elif op="meet" then x:=Intersection(a[1],a[2]);
        elif op="difference" then x:=Difference(a[1],a[2]);
        fi;
        Add(values,x);
    od;
    truth:=MapOfFinSets(FinSet1(Length(domain)),List(domain,i->Position([false,true],i in Last(values))),FinSet1(2));
    expected:=MapOfFinSets(Source(truth),List(domain,i->2),Range(truth));
    accepted:=EmbeddingOfEqualizer([truth,expected]);
    if PreCompose(accepted,truth)<>PreCompose(accepted,expected) or Set(AsList(accepted))<>Set(Last(values))
        then Error("noncommuting Boolean equalizer"); fi;
    return List(domain,i->"01"[Position([false,true],i in AsList(accepted))]);
end;

BindingCase:=function(line)
    local fields,cols,program,bits,s,rows;
    fields:=SplitString(line,"|");
    if Length(fields)<>10 then return "shape"; fi;
    if fields[1]<>"before/member-1/bool-pair/lexicographic/v1" then return "version"; fi;
    if fields{[2..7]}<>["before","1","1","11","12","1"] then return "shape"; fi;
    cols:=fields{[8,9]};
    if IsEmpty(cols[1]) or Length(cols[1])<>Length(cols[2]) or
        ForAny(Concatenation(cols),x->not x in "01") then return "domain"; fi;
    program:=BindingDecode(fields[10]);
    if program=fail then return "graph"; fi;
    bits:="";
    for s in [1..15] do
        rows:=Filtered([0..3],i->QuoInt(s,2^(3-i)) mod 2=1);
        Append(bits,BindingRun(program,[List(rows,i->"0011"[1+i]),List(rows,i->"0101"[1+i])]));
    od;
    return Concatenation("ok|",BindingRun(program,cols),"|",bits);
end;

BindingCheck:=function()
    local input,line;
    input:=ReadAll(InputTextUser());
    for line in SplitString(input,"\n") do
        Print(BindingCase(line),"\n");
    od;
end;
BindingCheck();
QUIT;
