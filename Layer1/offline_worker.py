"""Linux-only, fail closed. Start this worker with closed descriptors and pipes."""
import ctypes as C,errno,os,sys,json,socket
from pathlib import Path
def isolate():
    if not sys.platform.startswith('linux') or len(os.listdir('/proc/self/task'))!=1:
        raise RuntimeError('需在 Linux 獨立程序中啟動')
    lib=C.CDLL('libseccomp.so.2')
    lib.seccomp_init.argtypes=[C.c_uint32];lib.seccomp_init.restype=C.c_void_p
    lib.seccomp_rule_add.argtypes=[C.c_void_p,C.c_uint32,C.c_int,C.c_uint]
    lib.seccomp_syscall_resolve_name.argtypes=[C.c_char_p]
    lib.seccomp_load.argtypes=[C.c_void_p]
    lib.seccomp_release.argtypes=[C.c_void_p]
    ctx=lib.seccomp_init(0x7fff0000)
    if not ctx:raise RuntimeError('seccomp 初始化失敗')
    try:
        for name in ('socket','socketpair','connect','bind','listen','accept','accept4','sendto','sendmsg','sendmmsg','io_uring_setup'):
            n=lib.seccomp_syscall_resolve_name(name.encode())
            if n<0 or lib.seccomp_rule_add(ctx,0x00050000|errno.EPERM,n,0)!=0:raise RuntimeError('無法封鎖連線')
        if lib.seccomp_load(ctx)!=0:raise RuntimeError('無法套用隔離設定')
    finally:lib.seccomp_release(ctx)
    try:s=socket.socket()
    except PermissionError:return
    s.close();raise RuntimeError('未隔離，停止推論')
def boot():
    isolate()
    os.environ.update(OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='3',RAYON_NUM_THREADS='2',HF_HUB_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1')
    rt=Path(__file__).resolve().parent/"models"/"runtime"
    if rt.is_dir():sys.path.insert(0,str(rt))
    import onnxruntime as ort
    ort.disable_telemetry_events()
    return ort.__version__
if __name__=='__main__':
    ver=boot()
    import neural,retrieve
    if sys.argv[1:]==['--check']:
        model=neural.Engine()
        print('Network denied · CPU · ONNX',ver,model.predict('embed',['test']).shape,model.predict('rank',[('test','test')]).shape)
    else:
        request=json.load(sys.stdin)
        groups=neural.pipeline(retrieve.index(request['doc']),request['text'],request['extra'],request['modes'])
        json.dump({k:v[:10] for k,v in groups.items()},sys.stdout)
