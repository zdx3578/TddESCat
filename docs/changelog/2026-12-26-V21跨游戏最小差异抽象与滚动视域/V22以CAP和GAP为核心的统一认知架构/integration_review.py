"""只读三个源码目录，在临时目录检查合入与 Julia 语法。不加载求解器。"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory


def sources(path):
    return {file.name:file for file in path.iterdir() if file.suffix in (".jl",".g")}


def changes(first, second):
    return sorted(name for name in set(first) | set(second) if name not in first or
                  name not in second or first[name].read_bytes()!=second[name].read_bytes())


def check(base, primary, extension, julia):
    original, current, parallel = [sources(folder) for folder in (base,primary,extension)]
    changed = changes(original,current)
    added = changes(original,parallel)
    shared = sorted(set(changed) & set(added))
    if shared != ["AdjacentIntake.jl","OnlineDriver.jl"]:
        raise ValueError("new overlap, inspect again")
    result=dict(original=len(original), primary=len(current), extension=len(parallel),
                primary_changes=changed, extension_changes=added, merged_shared={})
    with TemporaryDirectory() as folder:
        directory=Path(folder)
        for name in sorted(set(original)|set(current)|set(parallel)):
            if name in shared:
                data=run(["diff3","-m",str(current[name]),str(original[name]),str(parallel[name])],
                         capture_output=True,check=True).stdout
                result["merged_shared"][name]=sha256(data).hexdigest()
            else:
                selected=parallel if name in added else current
                if name not in selected:
                    continue
                data=selected[name].read_bytes()
            (directory/name).write_bytes(data)
        syntax="""
        function verify_tree(node, path)
            if node isa Expr
                node.head in (:error,:incomplete) && error("parse error in "*path)
                foreach(child -> verify_tree(child,path), node.args)
            end
        end
        files=filter(name->endswith(name,".jl"),readdir(only(ARGS);join=true))
        for path in files
            verify_tree(Meta.parseall(read(path,String);filename=path),path)
        end
        println(VERSION," ",length(files))
        """
        version, count=run([str(julia),"--startup-file=no","--history-file=no","-e",syntax,folder],
                            capture_output=True,check=True,text=True).stdout.split()
        result.update(julia=version, parsed=int(count), gap_files=sorted(x.name for x in directory.glob("*.g")))
        for name in shared:
            file=(directory/name).read_text()
            must_have = (["refresh_adjacent!", "prepared.before", "prepared.command", "action_equalizer", "55"] if
                         name=="AdjacentIntake.jl" else ["with_quotient_backend", "adjacent_commitment(",
                         "dispatch_cognitive_action!", "revisit_projection", "endpoint_projections"])
            missing = [token for token in must_have if token not in file]
            if missing:
                raise ValueError((name,missing))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("base","primary","extension","julia"):
        parser.add_argument(name,type=Path)
    print(json.dumps(check(**vars(parser.parse_args())), indent=2, sort_keys=True))
