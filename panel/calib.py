#!/usr/bin/python3 -I
# -*- coding: utf-8 -*-
"""calib.py —— 通用打印机校色面板的校准后端（任意 AirPrint 打印 + eSCL 扫描的机器）

流程：
  chart   → 打印未补偿的灰阶初始页
  scan    → 用打印机自带扫描仪把纸扫回来
  analyze → 量灰阶读数，算三通道建议峰值（锚点法）
  grid    → 以建议值为中心 ±5 出 6 档对比页并打印
  apply   → 把选中的档位换算回红/绿/蓝三个峰值

用法（供面板调用，也可单独跑）：
  python3 calib.py chart   '{}'
  python3 calib.py scan    '{"ip":"192.168.1.20"}'
  python3 calib.py analyze '{}'
  python3 calib.py grid    '{}'
  python3 calib.py apply   '{"pick":3}'
  python3 calib.py status  '{}'
参数是 JSON，也接受 base64 包一层。
"""
import base64
import json
import os
import re
import struct
import subprocess
import sys
import time
import urllib.request

# 本机网络里可能有 HTTP 代理（如 Clash），走代理访问扫描仪会 502，这里强制直连
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
from pathlib import Path

BASE = Path.home() / 'Library/Application Support/ColorCalib'
LEGACY_BASE = Path.home() / 'Library/Application Support/CanonCalib'
STATE = BASE / 'state.json'
TMP = Path('/tmp/canon_calib')
PT = 2.834645  # 1mm -> pt
PAGE_W, PAGE_H = 595.28, 841.89  # A4 pt
GAIN_DEFAULT = 0.72  # 实测：施加 a 个色阶峰值，中灰实际补 a*0.72
N_LEVELS = 17
LEVELS = [i * 15 for i in range(N_LEVELS)]  # 0,15,...,240 —— 避开纯白，白块扫不到


# ---------- 状态 ----------
def load_state():
    for p in (STATE, LEGACY_BASE / 'state.json'):
        try:
            return json.loads(p.read_text())
        except Exception:
            continue
    return {}


def save_state(s):
    BASE.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(s, ensure_ascii=False, indent=2))


# ---------- LUT ----------
def lut_table(peak):
    """峰值 -> 256 项查找表；v + (a/255)*4*v*(1-v)，两端归零。"""
    a = float(peak)
    out = []
    for i in range(256):
        v = i / 255.0
        y = v + (a / 255.0) * 4.0 * v * (1.0 - v)
        out.append(max(0, min(255, int(y * 255 + 0.5))))
    return out


def apply_peaks(r, g, b):
    return lut_table(r), lut_table(g), lut_table(b)


# ---------- PDF ----------
def mm(x):
    return x * PT


def build_pdf(path, ops):
    content = "\n".join(ops).encode()
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        ("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.2f %.2f] /Contents 4 0 R "
         "/Resources << /Font << /F1 5 0 R >> >> >>" % (PAGE_W, PAGE_H)).encode(),
        b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = b"%PDF-1.4\n"
    offs = []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += ("%d 0 obj\n" % i).encode() + o + b"\nendobj\n"
    xref = len(out)
    out += ("xref\n0 %d\n" % (len(objs) + 1)).encode() + b"0000000000 65535 f \n"
    for off in offs:
        out += ("%010d 00000 n \n" % off).encode()
    out += ("trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n"
            % (len(objs) + 1, xref)).encode()
    Path(path).write_bytes(out)
    return len(out)


def rect(ops, x_mm, y_mm, w_mm, h_mm, rgb):
    r, g, b = [max(0.0, min(1.0, c / 255.0)) for c in rgb]
    ops.append("%.4f %.4f %.4f rg %.2f %.2f %.2f %.2f re f"
               % (r, g, b, mm(x_mm), mm(y_mm), mm(w_mm), mm(h_mm)))


def text(ops, x_mm, y_mm, s, size=8):
    # 每次都先设黑色填充，否则会继承前一个色块的填充色导致文字看不见
    ops.append("0 0 0 rg BT /F1 %.1f Tf %.2f %.2f Td (%s) Tj ET"
               % (size, mm(x_mm), mm(y_mm), s))


def corner_mark(ops, x_mm=9.0, y_mm=289.0, s_mm=11.0):
    """左上角定位三角：直角在左上，扫的时候这面朝上、角朝左上就对了。"""
    ops.append("0 0 0 rg")
    ops.append("%.2f %.2f m %.2f %.2f l %.2f %.2f l h f"
               % (mm(x_mm), mm(y_mm), mm(x_mm + s_mm), mm(y_mm), mm(x_mm), mm(y_mm - s_mm)))


# ---------- 测试页 ----------
CHART_NAME = "chartbin"


def chart_bin():
    here = Path(__file__).resolve().parent
    for c in (here / CHART_NAME, here.parent / CHART_NAME, Path("/tmp") / CHART_NAME,
              Path(__file__).resolve().parent.parent.parent / "outputs" / CHART_NAME):
        if c.exists():
            return str(c)
    raise RuntimeError("找不到 chartbin，请重新编译（build.sh 会生成）")


def _run_chart(args, printer=''):
    env = dict(os.environ)
    if printer:
        env['CALIB_PRINTER'] = printer
    subprocess.run([chart_bin()] + [str(x) for x in args], check=True, env=env)


def sheet_initial(path, printer=''):
    """初始页：说明 + 17 档灰阶 + 7 个纯色块 + 放纸示意。"""
    _run_chart(["initial", path], printer)
    return Path(path).stat().st_size


def sheet_grid(path, base, channel, offsets, printer=''):
    """对比页：6 条横带，每条 17 档，只改 channel 通道。"""
    _run_chart(["grid", path, channel,
                int(base.get('r', 0)), int(base.get('g', 0)), int(base.get('b', 0)),
                ",".join("%d" % int(o) for o in offsets)], printer)
    return Path(path).stat().st_size


# ---------- 打印 ----------
def pick_queue():
    env = dict(os.environ, LANG='en_US.UTF-8', LC_ALL='en_US.UTF-8')
    try:
        out = subprocess.run(['/usr/bin/lpstat', '-v'], capture_output=True, timeout=20,
                             env=env).stdout.decode('utf-8', 'replace')
    except Exception:
        return None, None
    cands = []
    for line in out.splitlines():
        m = re.search(r'device for (\S+?):\s+(\S+://\S+)', line)
        if not m:
            m = re.search(r'\u7528\u4e8e\s*(\S+?)\u7684\u8bbe\u5907\uff1a\s*(\S+://\S+)', line)
        if not m:
            continue
        name, uri = m.groups()
        # 排除本工具自己建的校色队列，避免拿校色队列当校准来源
        if name.startswith(('CALMAP_', 'TR4650_Map_', 'TR4650_Color', 'CAL')) or 'ColorCalib' in name:
            continue
        cands.append((0 if uri.startswith('dnssd') else 1, name, uri))
    if not cands:
        return None, None
    cands.sort()
    return cands[0][1], cands[0][2]


def do_print(path, queue, media='iso_a4_210x297mm'):
    args = ['/usr/bin/lp', '-d', queue,
            '-o', 'media=' + media,
            '-o', 'print-scaling=none',
            '-o', 'MediaType=stationery',
            str(path)]
    p = subprocess.run(args, capture_output=True, timeout=60)
    out = (p.stdout + p.stderr).decode('utf-8', 'replace').strip()
    if p.returncode != 0:
        raise RuntimeError('打印失败：' + out)
    m = re.search(r'request id is (\S+)', out)
    return m.group(1) if m else out


def queue_uri(name):
    env = dict(os.environ, LANG='en_US.UTF-8', LC_ALL='en_US.UTF-8')
    try:
        out = subprocess.run(['/usr/bin/lpstat', '-v'], capture_output=True, timeout=20,
                             env=env).stdout.decode('utf-8', 'replace')
    except Exception:
        return None
    for line in out.splitlines():
        m = re.search(r'device for (\S+?):\s+(\S+://\S+)', line)
        if not m:
            m = re.search(r'\u7528\u4e8e\s*(\S+?)\u7684\u8bbe\u5907\uff1a\s*(\S+://\S+)', line)
        if m and m.group(1) == name:
            return m.group(2)
    return None


def discover_host():
    """用 mDNS 自动找同一网络里的打印机主机名。"""
    for ptype in ('_ipps._tcp', '_ipp._tcp'):
        try:
            out = subprocess.run(['/usr/bin/ippfind', ptype, '-T', '4'],
                                 capture_output=True, timeout=20).stdout.decode('utf-8', 'replace')
        except Exception:
            continue
        for line in out.splitlines():
            m = re.search(r'//([^/:]+)', line.strip())
            if m:
                return m.group(1)
    return None


def scan_host(source=None, ip=None):
    """扫描仪地址：手动 IP > 队列里的 IP > 自动发现。"""
    if ip:
        return ip.strip()
    uri = queue_uri(source) if source else None
    if uri:
        m = re.search(r'//([0-9]{1,3}(?:\.[0-9]{1,3}){3})', uri)
        if m:
            return m.group(1)
    return discover_host()


# ---------- 扫描 ----------
def do_scan(ip, out_path, dpi=300):
    xml = """<?xml version="1.0" encoding="UTF-8"?>
<scan:ScanSettings xmlns:scan="http://schemas.hp.com/imaging/escl/2011/05/03" xmlns:pwg="http://www.pwg.org/schemas/2010/12/sm">
<pwg:Version>2.6</pwg:Version>
<scan:Intent>Document</scan:Intent>
<scan:ScanRegions><scan:ScanRegion><scan:XOffset>0</scan:XOffset><scan:YOffset>0</scan:YOffset><scan:Width>2100</scan:Width><scan:Height>2970</scan:Height></scan:ScanRegion></scan:ScanRegions>
<scan:InputSource>Platen</scan:InputSource>
<scan:ColorMode>RGB24</scan:ColorMode>
<scan:XResolution>%d</scan:XResolution>
<scan:YResolution>%d</scan:YResolution>
<pwg:DocumentFormat>image/jpeg</pwg:DocumentFormat>
</scan:ScanSettings>""" % (dpi, dpi)

    last = None
    for attempt in range(3):
        try:
            req = urllib.request.Request('http://%s/eSCL/ScanJobs' % ip,
                                         data=xml.encode(),
                                         headers={'Content-Type': 'text/xml'})
            r = OPENER.open(req, timeout=30)
            loc = r.headers.get('Location') or r.headers.get('location')
            if not loc:
                raise RuntimeError('扫描仪没有返回作业地址')
            url = loc.rstrip('/') + '/NextDocument'
            for _ in range(40):
                try:
                    img = OPENER.open(url, timeout=60).read()
                except Exception as e:
                    last = e
                    time.sleep(2)
                    continue
                if len(img) > 10000:
                    Path(out_path).write_bytes(img)
                    return len(img)
                time.sleep(2)
            raise RuntimeError('扫码超时')
        except Exception as e:
            last = e
            time.sleep(3)
    raise RuntimeError('扫描失败：%s' % last)


def to_bmp(jpg, bmp):
    p = subprocess.run(['/usr/bin/sips', '-s', 'format', 'bmp', str(jpg),
                        '--out', str(bmp)], capture_output=True, timeout=120)
    if p.returncode != 0:
        raise RuntimeError('转 BMP 失败：' + p.stderr.decode('utf-8', 'replace'))
    return bmp


# ---------- 读图 ----------
def load_bmp(path):
    d = Path(path).read_bytes()
    if d[:2] != b'BM':
        raise RuntimeError('不是 BMP')
    off = struct.unpack('<I', d[10:14])[0]
    w = struct.unpack('<i', d[18:22])[0]
    h = struct.unpack('<i', d[22:26])[0]
    bpp = struct.unpack('<H', d[28:30])[0]
    if bpp != 24:
        raise RuntimeError('BMP 位深 %d，需要 24' % bpp)
    stride = ((abs(w) * 3 + 3) // 4) * 4
    return d, off, abs(w), abs(h), stride


def px(d, off, stride, x, y):
    i = off + y * stride + x * 3
    return d[i + 2], d[i + 1], d[i]


def patch(d, off, stride, x0, y0, x1, y1):
    t = [0, 0, 0]
    n = 0
    for y in range(y0, y1):
        for x in range(x0, x1):
            r, g, b = px(d, off, stride, x, y)
            t[0] += r
            t[1] += g
            t[2] += b
            n += 1
    if not n:
        return (0, 0, 0)
    return tuple(v // n for v in t)


def detect_bands(d, off, w, h, stride):
    dens = []
    for y in range(0, h, 2):
        c = 0
        for x in range(int(w * 0.05), int(w * 0.95), 4):
            r, g, b = px(d, off, stride, x, y)
            if (r + g + b) / 3 < 190:
                c += 1
        dens.append((y, c))
    peak = max((c for _, c in dens), default=0) or 1
    thr = peak * 0.25
    bands, run = [], None
    for y, c in dens:
        if c > thr:
            if run is None:
                run = y
        else:
            if run is not None:
                bands.append((run, y))
                run = None
    if run is not None:
        bands.append((run, h))
    return [b for b in bands if b[1] - b[0] > 40]


def band_blocks(d, off, w, h, stride, y0, y1):
    ym = (y0 + y1) // 2
    segs, run = [], None
    for x in range(int(w * 0.03), int(w * 0.97)):
        r, g, b = px(d, off, stride, x, ym)
        if (r + g + b) / 3 < 245:
            if run is None:
                run = x
        else:
            if run is not None and x - run > 25:
                segs.append((run, x))
            run = None
    if run is not None and int(w * 0.97) - run > 25:
        segs.append((run, int(w * 0.97)))
    out = []
    inset = max(10, (y1 - y0) // 5)
    for a, b in segs:
        half = max(8, min(40, (b - a) // 3))
        cx = (a + b) // 2
        out.append(patch(d, off, stride, cx - half, y0 + inset, cx + half, y1 - inset))
    return out


# ---------- 分析 ----------
def analyze_readings(blocks):
    """blocks: 17 个灰阶块的 (R,G,B)。返回建议峰值。"""
    mid = list(range(4, 13))  # 60~180 的中间档
    ds = []
    for i in mid:
        r, g, b = blocks[i]
        anchor = max(r, g, b)
        ds.append((anchor - r, anchor - g, anchor - b))
    avg = [sum(d[k] for d in ds) / len(ds) for k in range(3)]
    gain = GAIN_DEFAULT
    peaks = [max(-60.0, min(60.0, a / gain)) for a in avg]
    # 允许小数一位
    peaks = [round(p, 1) for p in peaks]
    return peaks, avg


# ---------- 动作 ----------
def action_chart(p):
    queue, _ = pick_queue()
    if not queue:
        raise RuntimeError('找不到可用的原始打印机队列')
    TMP.mkdir(parents=True, exist_ok=True)
    pdf = TMP / 'step1.pdf'
    build = sheet_initial(pdf, queue)
    jid = do_print(pdf, queue, p.get('media') or 'iso_a4_210x297mm')
    st = load_state()
    st['queue'] = queue
    st['step'] = 1
    save_state(st)
    return {'ok': True, 'queue': queue, 'job': jid, 'pdf': str(pdf),
            'note': '初始页已发送到 %s。等纸出来，放到扫描仪玻璃板上（对齐左上角），然后点「扫描」。' % queue}


def action_scan(p):
    st = load_state()
    host = scan_host(p.get('source'), p.get('ip')) or st.get('host')
    TMP.mkdir(parents=True, exist_ok=True)
    jpg = TMP / 'scan.jpg'
    bmp = TMP / 'scan.bmp'
    n = do_scan(host, jpg)
    to_bmp(jpg, bmp)
    st['host'] = host
    st['scan'] = str(bmp)
    save_state(st)
    return {'ok': True, 'bytes': n, 'host': host, 'jpg': str(jpg), 'bmp': str(bmp),
            'note': '扫好了，来自 %s。' % host}


def action_analyze(p):
    st = load_state()
    bmp = st.get('scan')
    if not bmp or not Path(bmp).exists():
        raise RuntimeError('还没有扫描结果，先点「扫描」')
    d, off, w, h, stride = load_bmp(bmp)
    bands = detect_bands(d, off, w, h, stride)
    if not bands:
        raise RuntimeError('没在扫描图里找到色块带，检查纸有没有放正')
    y0, y1 = bands[0]
    blocks = band_blocks(d, off, w, h, stride, y0, y1)
    if len(blocks) < 12:
        raise RuntimeError('只找到 %d 个灰块，至少要 12 个' % len(blocks))
    blocks = blocks[:N_LEVELS]
    peaks, avg = analyze_readings(blocks)
    st['baseline'] = {'r': peaks[0], 'g': peaks[1], 'b': peaks[2]}
    st['levels'] = [{'in': LEVELS[i], 'r': blocks[i][0], 'g': blocks[i][1],
                     'b': blocks[i][2]} for i in range(len(blocks))]
    st['step'] = 2
    save_state(st)
    return {'ok': True, 'baseline': st['baseline'], 'levels': st['levels'],
            'avg_delta': [round(a, 1) for a in avg],
            'bands': len(bands),
            'note': '基线算好了：红 %.1f 绿 %.1f 蓝 %.1f。下一步打 ±5 的档位页让你挑。'
                    % (peaks[0], peaks[1], peaks[2])}


def action_grid(p):
    st = load_state()
    base = st.get('baseline')
    if not base:
        raise RuntimeError('还没做分析，先跑完初始页和扫描')
    queue = st.get('queue') or pick_queue()[0]
    if not queue:
        raise RuntimeError('找不到可用的原始打印机队列')
    # 主通道 = 绝对值最大的那个
    keys = ['r', 'g', 'b']
    vals = [abs(base['r']), abs(base['g']), abs(base['b'])]
    channel = vals.index(max(vals))
    offsets = [-5.0, -3.0, -1.0, 1.0, 3.0, 5.0]
    TMP.mkdir(parents=True, exist_ok=True)
    pdf = TMP / 'step2.pdf'
    sheet_grid(pdf, base, channel, offsets, queue)
    jid = do_print(pdf, queue, p.get('media') or 'iso_a4_210x297mm')
    st['grid'] = {'channel': channel, 'offsets': offsets}
    st['step'] = 3
    save_state(st)
    return {'ok': True, 'job': jid, 'channel': 'RGB'[channel],
            'offsets': offsets, 'pdf': str(pdf),
            'note': '档位页已发送。6 条横带，左边编了 1-6。挑最中性的一条，把编号填进来。'}


def action_apply(p):
    st = load_state()
    base = st.get('baseline')
    grid = st.get('grid')
    if not base or not grid:
        raise RuntimeError('还没打过档位页')
    pick = int(p.get('pick') or 0)
    offs = grid['offsets']
    if not 1 <= pick <= len(offs):
        raise RuntimeError('编号要在 1 到 %d 之间' % len(offs))
    keys = ['r', 'g', 'b']
    ch = keys[grid['channel']]
    value = round(base[ch] + offs[pick - 1], 1)
    final = {'r': base['r'], 'g': base['g'], 'b': base['b']}
    final[ch] = value
    st['final'] = final
    st['step'] = 4
    save_state(st)
    return {'ok': True, 'final': final,
            'note': '最终峰值：红 %.1f 绿 %.1f 蓝 %.1f。把这个填进「添加打印机」的中间调补偿。'
                    % (final['r'], final['g'], final['b'])}


def action_status(p):
    st = load_state()
    queue, uri = pick_queue()
    return {'ok': True, 'state': st, 'queue': queue, 'uri': uri,
            'step': st.get('step', 0)}


ACTIONS = {
    'chart': action_chart,
    'scan': action_scan,
    'analyze': action_analyze,
    'grid': action_grid,
    'apply': action_apply,
    'status': action_status,
}


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    act = sys.argv[1]
    raw = sys.argv[2] if len(sys.argv) > 2 else '{}'
    try:
        try:
            payload = json.loads(raw)
        except Exception:
            payload = json.loads(base64.b64decode(raw))
    except Exception:
        payload = {}
    fn = ACTIONS.get(act)
    if not fn:
        print('未知动作：' + act)
        return 1
    try:
        print(json.dumps(fn(payload), ensure_ascii=False))
        return 0
    except Exception as ex:
        print('校准未完成：' + str(ex))
        return 1


if __name__ == '__main__':
    sys.exit(main())
