ACTestGainMethods := function()
    local generated,rows,cols,child,another,code,q,reader,n,g,a,v,expected,trial,i,j,x,y,checks;
    generated:=[ACGainRoot];
    child:=ACModifyGenerator(ACGainRoot,[[6,8,2,32,18]]);
    if child.site<>2 then Error("did not select the most repeated subgraph"); fi;
    Add(generated,child.code);
    another:=ACModifyGenerator(ACGainRoot,[[6,8,8,32,18]]);
    if another.site<>3 then Error("waste selection ignored evidence"); fi;
    Add(generated,another.code);
    child:=ACModifyGenerator(child.code,[[6,2,2,8,6]]);
    another:=ACModifyGenerator(another.code,[[6,8,2,18,18]]);
    if child.site<>3 or another.site<>2 or child.code<>another.code
        or ACModifyGenerator(child.code,[[6,2,2,6,6]]).site<>0
        or ACModifyGenerator(ACGainRoot,[[6,1,1,4,4]]).site<>0 then
        Error("failed to compose or terminate graph edits");
    fi;
    Add(generated,child.code);
    for n in [1..32] do
        cols:=[];
        for i in [1..n] do Append(cols,[[1,0],[3,i],[5,0],[7,i]]); od;
        if ACGainTermImage(n)<>ACGainImage(cols) then Error("wrong inverse of gain image"); fi;
    od;
    for code in generated do
        cols:=[[2,1,1],[1,2,1],[1,2,2]];
        q:=ACGenerateGain(code,[1,1,1],cols,[3,2,3,1,1,2],[1,2,2]);
        v:=ACGenerateGain(code,[1,1,1],cols{[3,2,3,1,1,2]},[1..6],[1,2,2]);
        if q<>v or ACRunGain(q)<>ACRunGain(v) then Error("alias order changed program"); fi;
        q:=ACGenerateGain(code,[1],[[1]],[1,1,1],[1]);
        if ACRunGain(q).gains<>[0,0,0] then Error("lost single-class aliases"); fi;
    od;
    checks:=0;
    for n in [1..4] do
        rows:=Tuples([1..Minimum(n,2)],n);
        for g in rows do
            for a in rows do
                cols:=Concatenation(rows,[g,a]);
                expected:=[];
                for reader in cols do
                    v:=[0,0,0,0];
                    for i in [1..n] do
                        for j in [1..i-1] do
                            if g[i]<>g[j] then continue; fi;
                            v[1]:=v[1]+1;
                            if reader[i]=reader[j] then v[2]:=v[2]+1; fi;
                            if a[i]=a[j] then v[3]:=v[3]+1; fi;
                            if reader[i]=reader[j] and a[i]=a[j] then v[4]:=v[4]+1; fi;
                        od;
                    od;
                    Add(expected,v);
                od;
                for code in generated do
                    q:=ACGenerateGain(code,g,cols,[1..Length(cols)],a);
                    trial:=ACRunGain(q);
                    for i in [1..Length(cols)] do
                        x:=i;
                        if not IsEmpty(q.readProjection) then x:=q.readProjection[i]; fi;
                        if ACPartitionKey(cols[i])<>q.readings[x] then Error("lost definition"); fi;
                        y:=[4*x-3..4*x];
                        if not IsEmpty(q.termProjection) then y:=q.termProjection{y}; fi;
                        v:=expected[i];
                        if trial.counts{y}<>v or trial.gains[i]<>v[1]-v[2]-v[3]+v[4] then
                            Error("noncommuting gain program");
                        fi;
                        checks:=checks+1;
                    od;
                od;
            od;
        od;
    od;
    Print("generated gain definitions checked ",checks,"\n");
end;
ACTestGainMethods();
