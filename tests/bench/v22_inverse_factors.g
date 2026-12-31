# Compile the complete nonempty incidence table for one relative read.
# Bit (3 * read + outcome), where outcome 0 = proposed, 1 = prior, 2 = other.
# The other category is only a rejection witness, never a replacement colour.
if LoadPackage("FinSetsForCAP", false) <> true then Error("FinSetsForCAP required"); fi;
SetPrintFormattingStatus("*stdout*", false);
Print("gap ",GAPInfo.Version," CAP ",PackageInfo("CAP")[1].Version,
    " FinSetsForCAP ",PackageInfo("FinSetsForCAP")[1].Version,"\n");

InverseBit := flag -> Position([false,true],flag)-1;

InverseFactor := function(leg,answer)
    local p,f;
    p:=CoastrictionToImage(leg);
    if PreCompose(p,ImageEmbedding(leg))<>leg then Error("image does not recover the observation"); fi;
    if not IsColiftable(p,answer) then return 0; fi;
    f:=Colift(p,answer);
    if PreCompose(p,f)<>answer or Set(List(AsList(Source(p)),i->p(i)))<>Set(AsList(Range(p))) then
        Error("unproved or nonunique observation factor");
    fi;
    return 1;
end;

InverseTable := function(code)
    local rows,d,truth,status,old,read,arrive,output,same,keep,exact,ordinary,binary,classified,restores;
    rows:=Filtered([0..5],i->QuoInt(code,2^i) mod 2=1);
    d:=FinSet(rows);
    truth:=FinSet([0,1]);
    status:=FinSet([0..2]);
    old:=MapOfFinSets(d,List(rows,i->[i,0]),truth);
    read:=MapOfFinSets(d,List(rows,i->[i,QuoInt(i,3)]),truth);
    arrive:=MapOfFinSets(d,List(rows,i->[i,InverseBit(i mod 3=0)]),truth);
    output:=MapOfFinSets(d,List(rows,i->[i,i mod 3]),status);
    same:=EmbeddingOfEqualizer(d,[read,arrive]);
    keep:=Set(List(AsList(Source(same)),i->same(i)));
    if keep<>Filtered(rows,i->read(i)=arrive(i)) then Error("wrong equation support"); fi;
    exact:=InverseBit(keep=rows);
    ordinary:=InverseFactor(old,arrive);
    binary:=InverseFactor(read,arrive);
    classified:=InverseFactor(read,output);
    # This specified factor is stricter than existence of some Colift.
    restores:=MapOfFinSets(truth,[[0,1],[1,0]],status);
    Print("incidence ",code," ",ordinary," ",binary," ",classified," ",exact," ",
        InverseBit(PreCompose(read,restores)=output),"\n");
end;
for code in [1..63] do InverseTable(code); od;
QUIT_GAP(0);
