"""Native incremental histogram construction, plus an independent Python routing check."""
import ctypes
from pathlib import Path
import subprocess
import tempfile
import numpy as np

_libraries={}
_directories={}


def compile_kernel(width=24):
    assert width in (24,32)
    if width not in _libraries:
        _directory=tempfile.TemporaryDirectory(prefix='gradient_partitions_')
        target=Path(_directory.name)/'frontier.so'
        source=Path(__file__).with_name('frontier.cpp')
        subprocess.run(['g++','-DGRADIENT_WIDTH='+str(width),'-O3','-std=c++17','-fPIC','-shared',str(source),'-o',str(target)],check=True)
        _file=ctypes.CDLL(str(target))
        _file.gradient_width=width
        pointer=ctypes.c_void_p
        integer=ctypes.c_int
        _file.learn.argtypes=[pointer,pointer,integer,integer,integer,integer,ctypes.c_double,integer]+[pointer]*7
        _file.learn.restype=integer
        _file.apply_tree.argtypes=[pointer,integer,integer]+[pointer]*5
        _file.apply_tree.restype=None
        _libraries[width]=_file
        _directories[width]=_directory
    return _libraries[width]


def ptr(array):
    assert array.flags.c_contiguous
    return array.ctypes.data_as(ctypes.c_void_p)


def route(contexts,program):
    data=np.ascontiguousarray(contexts,dtype=np.uint8)
    columns,members,jump,labels=program
    assert columns.dtype==members.dtype==np.uint8 and jump.dtype==labels.dtype==np.int16
    assert columns.ndim==jump.ndim==labels.ndim==1 and len(columns)==len(jump)==len(labels)
    assert members.shape==(len(labels),32) and int(columns.max())<data.shape[1]
    internal=np.flatnonzero(labels<0)
    assert np.all(jump[internal]>internal) and np.all(jump[internal]+1<len(labels))
    result=np.empty(len(data),np.int16)
    if not _libraries:
        compile_kernel()
    next(iter(_libraries.values())).apply_tree(ptr(data),len(data),data.shape[1],*map(ptr,program),ptr(result))
    return result


def grow_tree(contexts,gradients,options,mode):
    data=np.ascontiguousarray(contexts,dtype=np.uint8)
    grad=np.ascontiguousarray(gradients,dtype=np.float64)
    assert grad.shape in ((len(data),24),(len(data),32)) and len(data)<2**30
    assert grad.shape[1]==compile_kernel(grad.shape[1]).gradient_width
    limit=options['leaves']
    nodes=2*limit-1
    columns=np.zeros(nodes,np.uint8)
    members=np.zeros((nodes,32),np.uint8)
    jump=np.zeros(nodes,np.int16)
    labels=np.full(nodes,-1,np.int16)
    pooled=np.zeros(nodes,np.uint8)
    gain=np.zeros(nodes,np.float64)
    visits=np.zeros(1,np.int64)
    program=(columns,members,jump,labels)
    actual=compile_kernel(grad.shape[1]).learn(ptr(data),ptr(grad),len(data),data.shape[1],limit,
                                 options["minimum"],options["ridge"],int(mode not in ("quick","quick_permuted")),
                                 *map(ptr,(*program,pooled,gain,visits)))
    assert actual==limit
    assignments=route(data,program)
    active=labels<0
    info=dict(split_columns=np.bincount(columns[active],minlength=data.shape[1]).tolist(),
              multi_value_splits=int(pooled.sum()),visited=int(visits[0]),
              root_column=int(columns[0]),root_set=np.flatnonzero(np.unpackbits(members[0],bitorder="little")).tolist())
    for which in np.flatnonzero(pooled)[:1]:
        info['first_multi_value']=dict(column=int(columns[which]),node=int(which),gain=float(gain[which]),
            values=np.flatnonzero(np.unpackbits(members[which],bitorder='little')).tolist())
    return program,assignments,info
