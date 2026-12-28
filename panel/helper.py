#!/usr/bin/python3 -I
# 通用校色队列管理工具：任意支持 AirPrint（URF）打印的机器都能建校色队列。只管理本工具登记的本机队列。
import base64, fcntl, hashlib, ipaddress, json, math, os, re, shutil, stat, subprocess, sys, uuid, zlib
from pathlib import Path
ROOT = Path('/Library/Printers/ColorCalibMapped')
LEGACY = Path('/Library/Printers/TR4650Mapped')
OWNERS = ('ColorCalib-v3', 'TR4650Mapped-v1')
PPDS = Path('/etc/cups/ppd')
ADMIN = '/usr/sbin/lpadmin'
STAT = '/usr/bin/lpstat'
FILTER = '/usr/libexec/cups/filter/rastertourf'
ENV = dict(PATH='/usr/bin:/bin:/usr/sbin:/sbin',HOME='/var/root',LANG='en_US.UTF-8',CUPS_SERVER='/private/var/run/cupsd')
PAT = re.compile(r'(?:CALMAP|TR4650_Map)_[0-9a-f]{16}')
C_SOURCE = r"""#include <cups/raster.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
#include <sys/wait.h>

int main(int argc,char **argv){
 if(argc!=6&&argc!=7)return 1;
 int fd=argc==7?open(argv[6],O_RDONLY):0,p[2];
 if(fd<0||pipe(p))return 1;
 cups_raster_t *in=cupsRasterOpen(fd,CUPS_RASTER_READ);
 if(!in)return 1;
 pid_t child=fork();
 if(child<0)return 1;
 if(!child){
  close(p[1]);dup2(p[0],0);close(p[0]);argv[6]=NULL;
  execv("/usr/libexec/cups/filter/rastertourf",argv);_exit(1);
 }
 close(p[0]);cups_raster_t *out=cupsRasterOpen(p[1],CUPS_RASTER_WRITE);
 if(!out)return 1;
 cups_page_header2_t h;int pages=0;
 while(cupsRasterReadHeader2(in,&h)){
 unsigned n=h.cupsBytesPerLine;
 if(h.cupsBitsPerColor!=8||h.cupsColorOrder!=CUPS_ORDER_CHUNKED||n>1000000||!n)return 1;
 int rgb=h.cupsColorSpace==CUPS_CSPACE_SRGB||h.cupsColorSpace==CUPS_CSPACE_RGB;
 if(rgb?(h.cupsBitsPerPixel!=24||h.cupsWidth>n/3):(h.cupsBitsPerPixel!=8||h.cupsColorSpace!=CUPS_CSPACE_SW))return 1;
 unsigned char *buf=malloc(n);
 if(!buf||!cupsRasterWriteHeader2(out,&h))return 1;
 for(unsigned y=0;y<h.cupsHeight;y++){
 if(cupsRasterReadPixels(in,buf,n)!=n)return 1;
 if(rgb)for(unsigned x=0;x<3*h.cupsWidth;x+=3){buf[x]=red[buf[x]];buf[x+1]=green[buf[x+1]];buf[x+2]=blue[buf[x+2]];}
 if(cupsRasterWritePixels(out,buf,n)!=n)return 1;
 }
 free(buf);pages++;
 }
 cupsRasterClose(in);cupsRasterClose(out);close(p[1]);int status;
 return !(pages&&waitpid(child,&status,0)==child&&WIFEXITED(status)&&!WEXITSTATUS(status));
}
"""
PPD = zlib.decompress(base64.b64decode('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'))

def require(ok, msg):
    if not ok: raise ValueError(msg)

def run(*args):
    p = subprocess.run(list(map(str,args)),capture_output=True,env=ENV,timeout=60)
    require(p.returncode==0,(p.stderr+p.stdout).decode(errors='replace').strip() or '系统命令失败 '+str(args[0]))
    return p.stdout.decode(errors='replace').strip()

def make_table(spec):
    if 'peaks' in spec:
        values=list(map(float,spec['peaks']))
        if len(values)==2: values.insert(1,0.0)
        r,g,b=values
        require(all(math.isfinite(x) and abs(x)<=255 for x in (r,g,b)),'峰值范围为 −255 到 255。')
        def channel(a):
            result=[]
            for i in range(256):
                v=i/255.0
                y=v+(a/255.0)*4.0*v*(1.0-v)
                result.append(max(0,min(255,int(y*255+0.5))))
            return result
        return [channel(r),channel(g),channel(b)]
    rows=spec['points']
    require(2<=len(rows)<=256 and all(len(row)==4 and all(type(v)==int and 0<=v<=255 for v in row) for row in rows),'每行输入四个 0 至 255 的整数。')
    require(rows[0][0]==0 and rows[-1][0]==255 and all(a[0]<b[0] for a,b in zip(rows,rows[1:])),'输入列必须从 0 递增到 255。')
    tables=[]
    for k in (1,2,3):
        t=[]
        for a,b in zip(rows,rows[1:]):
            for i in range(a[0],b[0]):
                t.append(int(a[k]+(b[k]-a[k])*(i-a[0])/(b[0]-a[0])+0.5))
        tables.append(t+[rows[-1][k]])
    return tables

def validate(d):
    require(PAT.fullmatch(d['q']),'队列标识无效。')
    if 'target' in d:
        require(d['target'].startswith(('ipp://','ipps://','ippusb://','dnssd://')),'设备连接类型无效。')
    else: check_ip(d)
    require(re.fullmatch(r'[\w .+()（）-]{1,48}',d['title']),'名称允许 1 至 48 个汉字、字母、数字、空格或 . + ( ) _ -')
    return make_table(d['spec'])

def check_ip(d):
    ip=ipaddress.IPv4Address(d['ip'])
    require(ip.is_private and not (ip.is_loopback or ip.is_multicast or ip.is_unspecified or ip.is_reserved),'请填写局域网打印机的 IPv4 地址。')
def uri(d): return d['target'] if 'target' in d else 'ipp://'+d['ip']+'/ipp/print'
def label(d): return d['title']
def directory(d):
    new=ROOT/d['q']
    if new.exists(): return new
    old=LEGACY/d['q']
    return old if old.exists() else new
def binary(d): return directory(d)/'rgbmap'
def marker(d): return b'*cupsFilter2: "application/vnd.cups-raster image/urf 0 '+os.fsencode(binary(d))+b'"'
def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest()

def make_ppd(d):
    """以源队列的 PPD 为模板：保留原机全部属性（纸张、分辨率、色彩选项），
    只去掉原有的转换链与名称，挂上本工具的 raster→urf 补偿 filter。
    找不到源 PPD 时退回内置模板（Canon 系列）。"""
    raw=None
    src=d.get('source')
    if src and re.fullmatch(r'[a-zA-Z0-9_.-]+',src):
        p=PPDS/(src+'.ppd')
        if p.is_file(): raw=p.read_bytes()
    if raw is None: raw=PPD
    keep=[l for l in raw.splitlines()
          if not l.startswith(b'*NickName:') and not l.startswith(b'*ShortNickName:')
          and not l.startswith(b'*cupsFilter')]
    body=b'\n'.join(keep)+b'\n'
    if not body.startswith(b'*PPD-Adobe'):
        body=b'*PPD-Adobe: "4.3"\n'+body
    return body+b'*NickName: "'+d['q'].encode()+b'"\n'+marker(d)+b'\n'

def build(d,folder):
    t=validate(d)
    src=''.join('static const unsigned char '+name+'[256]={'+','.join(map(str,row))+'};\n' for name,row in zip(('red','green','blue'),t))
    (folder/'rgbmap.c').write_text(src+C_SOURCE)
    run('/usr/bin/cc','-O2',folder/'rgbmap.c','-lcups','-o',folder/'rgbmap')
    (folder/'rgbmap').chmod(0o755)
    (folder/'queue.ppd').write_bytes(make_ppd(d))

def trusted(p,isdir=False):
    s=p.lstat()
    return (stat.S_ISDIR(s.st_mode) if isdir else stat.S_ISREG(s.st_mode)) and s.st_uid==0 and not s.st_mode&0o022

def managed(q):
    require(PAT.fullmatch(q),'拒绝管理其他队列。')
    folder=directory(dict(q=q))
    record=folder/'record.json'
    require(trusted(folder,True) and trusted(record),'登记文件不可信。')
    d=json.loads(record.read_text())
    require(d['q']==q and d['owner'] in OWNERS,'队列身份不符。')
    validate(d)
    ppd=PPDS/(q+'.ppd')
    require(trusted(binary(d)) and trusted(ppd) and digest(binary(d))==d['hash'],'过滤器或队列已变更。')
    lines=ppd.read_bytes().splitlines()
    require([l for l in lines if l.startswith(b'*cupsFilter')]==[marker(d)] and b'*NickName: "'+q.encode()+b'"' in lines,'过滤器标记不匹配。')
    status=run(STAT,'-v',q)
    require(status.strip().endswith(uri(d)) and q in status,'打印机地址已变更。')
    return d

def eligible():
    out=[]
    for root in (ROOT,LEGACY):
        if not root.exists(): continue
        require(trusted(root,True),'工具目录权限异常。')
        for p in sorted(root.iterdir()):
            if PAT.fullmatch(p.name) and p.name not in [a['q'] for a in out]:
                try: out.append(managed(p.name))
                except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError):
                    continue
    return out

def install(d):
    validate(d)
    q=d['q']; folder=ROOT/q
    require(Path(FILTER).is_file(),'系统没有 rastertourf，未添加。')
    require(q.lower() not in run(STAT,'-v').lower() and not (PPDS/(q+'.ppd')).exists(),'同名队列已存在，未覆盖。')
    folder.mkdir(mode=0o755)
    try:
        build(d,folder)
        d.update(owner=OWNERS[0],hash=digest(binary(d)))
        (folder/'record.json').write_text(json.dumps(d,ensure_ascii=False,indent=2))
    except Exception:
        shutil.rmtree(folder)
        raise
    run(ADMIN,'-p',q,'-E','-v',uri(d),'-D',label(d),'-P',folder/'queue.ppd',
        '-o','printer-is-shared=false','-o','printer-error-policy=stop-printer','-o','sides-default=one-sided')
    managed(q)
    print('创建已完成')

def remove(d):
    q=d['q']
    require(managed(q)==d,'记录变化，取消删除。')
    require(not run(STAT,'-o',q),'还有未完成作业。请等队列清空再删除。')
    require(managed(q)==d,'队列已变化，取消删除。')
    run(ADMIN,'-x',q)
    require(q.lower() not in run(STAT,'-v').lower(),'暂时未确认删除，保留过滤器文件。')
    shutil.rmtree(directory(d))
    print('已删除',label(d))

def privileged(action,d):
    require(os.geteuid()==0,'需要管理员权限。')
    os.umask(0o022)
    os.chdir('/')
    validate(d)
    if action=='add': ROOT.mkdir(mode=0o755,exist_ok=True)
    require(trusted(ROOT,True),'工具目录权限异常。')
    with (ROOT/'.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        if action=='add': install(d)
        elif action=='delete': remove(d)
        else: raise ValueError('操作无效。')

import ctypes as c
from urllib.parse import urlsplit
def devices():
    os.environ['CUPS_SERVER']='/private/var/run/cupsd'
    lib=c.CDLL('/usr/lib/libcups.2.dylib')
    class Dest(c.Structure):
        _fields_=[('name',c.c_char_p),('instance',c.c_char_p),('default',c.c_int),('n',c.c_int),('options',c.c_void_p)]
    ptr=c.POINTER(Dest)()
    lib.cupsGetOption.restype=c.c_char_p
    lib.cupsGetOption.argtypes=[c.c_char_p,c.c_int,c.c_void_p]
    result=[]
    for i in range(lib.cupsGetDests(c.byref(ptr))):
        item=ptr[i]
        if item.instance: continue
        key=item.name.decode()
        def get(k): return (lib.cupsGetOption(k,item.n,item.options) or b'').decode()
        target=get(b'device-uri')
        scheme=urlsplit(target).scheme
        name=get(b'printer-info') or key
        ppd=PPDS/(key+'.ppd')
        if not ppd.is_file() or not re.fullmatch(r'[a-zA-Z0-9_.-]+',key): continue
        raw=ppd.read_bytes()
        if PAT.fullmatch(key) or b'/ColorCalibMapped/' in raw or b'/TR4650Mapped/' in raw or b'/TR4650Color/' in raw: continue
        if b'image/urf' not in raw: continue   # 只接受 AirPrint(URF) 机：补偿 filter 内部转 urf，其它机型链不起来
        if scheme not in ('dnssd','ippusb','ipp','ipps') or '@' in target or any(s.isspace() for s in target): continue
        kind={'dnssd':'网络 · AirPrint','ippusb':'USB · AirPrint','ipp':'网络 · IPP','ipps':'网络 · IPPS'}[scheme]
        model=''
        m=re.search(rb'^\*ModelName: "([^"]+)"',raw,re.M)
        if m: model=m.group(1).decode('utf-8','replace')
        result.append(dict(id=key,name=name,kind=kind,uri=target,model=model))
    return sorted(result,key=lambda x:('USB' in x['kind'],x['name']))

def request(action,p):
    if action=='list':
        rows=eligible()
        return dict(devices=devices(),queues=[dict(id=d['q'],name=label(d),kind=d.get('source') or d.get('ip',''),
                                                   target=d.get('target') or '',spec=d.get('spec')) for d in rows])
    if action=='add':
        d=dict(q='CALMAP_'+uuid.uuid4().hex[:16],title=p['name'].strip(),spec=p['spec'],v=3)
        if p.get('source'):
            require(any(a['id']==p['source'] and a['uri']==p['uri'] for a in devices()),'所选设备已变更，请刷新后重选。')
            d.update(source=p['source'],target=p['uri'])
        else: d['ip']=p['ip'].strip()
        require(d['title'] and d['title'].casefold() not in [a['name'].casefold() for a in devices()]+[label(a).casefold() for a in eligible()],'请换一个未使用的打印机名称。')
        validate(d)
        privileged('add',d)
    elif action=='delete':
        d=managed(p['id'])
        require(label(d)==p['name'],'名称已更改，请刷新。')
        privileged('delete',d)
    else: raise ValueError('操作无效。')

if __name__=='__main__':
    try:
        response=request(sys.argv[1],json.loads(base64.b64decode(sys.argv[2])))
        if response is not None: print(json.dumps(response,ensure_ascii=False))
    except Exception as ex:
        print('操作未完成。'+str(ex));sys.exit(1)
