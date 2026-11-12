"""Fixed app resource bootstrap; verify all packaged controller bytes before import."""
import hashlib,json,os,socket,stat,sys
from pathlib import Path

def unique(pairs):
    result={}
    for k,v in pairs:
        if k in result:raise ValueError()
        result[k]=v
    return result

def bounded(path):
    fd=os.open(str(path),os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,'rb') as stream:
        before=os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode) or before.st_nlink!=1 or before.st_uid!=os.getuid() or stat.S_IMODE(before.st_mode)&0o077 or not 0<=before.st_size<=1048576:raise ValueError()
        raw=stream.read(1048577);after=os.fstat(stream.fileno())
        if len(raw)!=before.st_size or any(getattr(before,k)!=getattr(after,k) for k in ('st_dev','st_ino','st_size','st_mtime_ns','st_ctime_ns','st_mode','st_uid','st_nlink')):raise ValueError()
        return raw

def adopt_storage_socket():
    """Adopt the private socket mapped onto the diagnostic descriptor."""
    descriptor = os.dup(2)
    try:
        storage = socket.socket(fileno=descriptor)
    except BaseException:
        os.close(descriptor)
        raise
    try:
        if storage.family != socket.AF_UNIX or storage.getsockopt(socket.SOL_SOCKET, socket.SO_TYPE) != socket.SOCK_DGRAM:
            raise ValueError()
        storage.getpeername()
        with open(os.devnull, 'wb') as diagnostics:
            os.dup2(diagnostics.fileno(), 2)
        return storage
    except BaseException:
        storage.close()
        raise


OWNER_CHANNEL_BUNDLES = {
    "--owned-storage-pdf-channels": (b"imperium-owned-storage-pdf-v1", ("storage", "pdf")),
    "--owned-storage-sms-channels": (b"imperium-owned-storage-sms-v1", ("storage", "sms")),
    "--owned-pdf-sms-channels": (b"imperium-owned-pdf-sms-v1", ("pdf", "sms")),
    "--owned-storage-pdf-sms-channels": (b"imperium-owned-storage-pdf-sms-v1", ("storage", "pdf", "sms")),
}


def adopt_owner_channels(mailbox, bundle=OWNER_CHANNEL_BUNDLES["--owned-storage-pdf-channels"]):
    """Adopt the fixed descriptor count and ordering for the reviewed launch mode."""
    tag, roles = bundle
    import array
    descriptors=array.array('i');channels=[]
    try:
        mailbox.settimeout(2)
        raw,ancillary,flags,_=mailbox.recvmsg(64,socket.CMSG_SPACE(4*descriptors.itemsize))
        for level,kind,data in ancillary:
            if level==socket.SOL_SOCKET and kind==socket.SCM_RIGHTS:
                descriptors.frombytes(data[:len(data)-len(data)%descriptors.itemsize])
        for fd in descriptors:os.set_inheritable(fd,False)
        if (raw!=tag or flags&(socket.MSG_TRUNC|socket.MSG_CTRUNC) or
                len(ancillary)!=1 or len(descriptors)!=len(roles)):raise ValueError()
        while descriptors:
            fd=descriptors.pop(0)
            try:channel=socket.socket(fileno=fd)
            except BaseException:os.close(fd);raise
            channels.append(channel)
            if (channel.family!=socket.AF_UNIX or channel.getsockopt(socket.SOL_SOCKET,socket.SO_TYPE)!=socket.SOCK_DGRAM or
                    channel.fileno()<3):raise ValueError()
            channel.getpeername()
        return tuple(channels)
    except BaseException:
        for channel in channels:channel.close()
        raise
    finally:
        for fd in descriptors:os.close(fd)


def request_sms_relay(mailbox):
    """Request one connected relay for this start through the inherited mailbox."""
    import array

    request = b"imperium-owned-sms-v1:" + os.urandom(16)
    descriptors = array.array("i")
    try:
        mailbox.settimeout(2)
        mailbox.send(request)
        raw, ancillary, flags, _ = mailbox.recvmsg(64, socket.CMSG_SPACE(4 * descriptors.itemsize))
        for level, kind, data in ancillary:
            if level == socket.SOL_SOCKET and kind == socket.SCM_RIGHTS:
                descriptors.frombytes(data[:len(data) - len(data) % descriptors.itemsize])
        if (raw != request or flags & (socket.MSG_TRUNC | socket.MSG_CTRUNC)
                or len(ancillary) != 1 or len(descriptors) != 1):
            raise ValueError("invalid SMS relay mailbox response")
        descriptor = descriptors.pop()
        try:
            relay = socket.socket(fileno=descriptor)
        except BaseException:
            os.close(descriptor)
            raise
        try:
            relay.set_inheritable(False)
            if relay.family != socket.AF_UNIX or relay.type != socket.SOCK_STREAM:
                raise ValueError("invalid SMS relay socket")
            relay.getpeername()
            return relay
        except BaseException:
            relay.close()
            raise
    finally:
        for descriptor in descriptors:
            os.close(descriptor)


def main():
    root=Path(__file__).resolve().parent
    mode=sys.argv[3] if len(sys.argv)==4 else None
    single_channels = ('--owned-storage-channel', '--owned-pdf-channel', '--owned-sms-channel')
    if ((len(sys.argv) != 3 and mode not in single_channels and mode not in OWNER_CHANNEL_BUNDLES)
            or hashlib.sha256(bounded(root/'complete.json')).hexdigest() != sys.argv[2]):
        raise ValueError()
    raw=bounded(root/'review.json')
    if len(raw)>32768 or hashlib.sha256(raw).hexdigest()!=sys.argv[1]:raise ValueError()
    record=json.loads(raw.decode('utf-8'),object_pairs_hook=unique)
    if set(record)!={'profile','release','record_sha256','state','controller_sha256'} or record['profile']!='uninstalled-native-shell-v1':raise ValueError()
    base=root/'controller';expected=record['controller_sha256']
    entries=list(base.rglob('*'))
    if len(entries)>128 or {str(p.relative_to(base)) for p in entries if not p.is_dir()}!=set(expected):raise ValueError()
    for entry in [base,*entries]:
        info=entry.lstat()
        if entry.is_symlink() or info.st_uid!=os.getuid() or stat.S_IMODE(info.st_mode)&0o077:raise ValueError()
    for name,digest in expected.items():
        path=base/name;info=path.lstat()
        if (path.resolve()!=path or not stat.S_ISREG(info.st_mode) or info.st_nlink!=1 or info.st_uid!=os.getuid()
                or stat.S_IMODE(info.st_mode)&0o077 or info.st_size>1048576
                or hashlib.sha256(bounded(path)).hexdigest()!=digest):raise ValueError()
    sys.path.insert(0,str(base))
    from tools.runtime_control import run
    if mode=='--owned-storage-channel':
        with adopt_storage_socket() as storage:run(record,storage_socket=storage)
    elif mode=='--owned-pdf-channel':
        with adopt_storage_socket() as pdf:run(record,pdf_socket=pdf)
    elif mode in OWNER_CHANNEL_BUNDLES:
        from contextlib import ExitStack

        bundle = OWNER_CHANNEL_BUNDLES[mode]
        with adopt_storage_socket() as mailbox:
            channels = adopt_owner_channels(mailbox, bundle)
        with ExitStack() as stack:
            owned = dict(zip(bundle[1], (stack.enter_context(channel) for channel in channels)))
            sms = owned.get("sms")
            run(record, storage_socket=owned.get("storage"), pdf_socket=owned.get("pdf"),
                sms_socket_factory=None if sms is None else lambda _state: request_sms_relay(sms))
    elif mode == "--owned-sms-channel":
        with adopt_storage_socket() as mailbox:
            run(record, sms_socket_factory=lambda _state: request_sms_relay(mailbox))
    else:run(record)

if __name__=='__main__':
    try:main()
    except Exception:sys.exit(1)
