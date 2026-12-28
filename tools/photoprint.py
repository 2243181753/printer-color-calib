#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
photoprint.py —— 给 Canon TR4600 打照片用的"偏绿补偿"打印脚本

背景：这台机器用注墨的 CL-546 彩色墨盒，实测灰阶 R 通道比 G 低 20~26 个色阶
（R−G ≈ −26 在中间调最严重），打出来灰和暗部发青绿。

补偿原理：在中间调把 R 通道抬起来（等于多压一点洋红/黄），黑色和白色端不动。
补偿量按 4v(1-v) 曲线分布 —— 中间调最强，两头归零。

用法：
    python3 photoprint.py 照片.jpg                # 用默认补偿量 26 打印
    python3 photoprint.py 照片.jpg -f 0           # 不打补偿（原样）
    python3 photoprint.py 照片.jpg -f 34          # 补偿更重
    python3 photoprint.py 照片.jpg -p glossy      # 指定照片纸
    python3 photoprint.py 照片.jpg -n 2           # 打两张
    python3 photoprint.py 照片.jpg --preview out.jpg   # 只出校正后的图，不打印
    python3 photoprint.py 照片.jpg --dry          # 只算不打印，看补偿量
"""
import argparse
import os
import struct
import subprocess
import sys
import tempfile

QUEUE = "Canon_TR4600_series"
PAPERS = {
    "auto": "auto",
    "plain": "stationery",
    "glossy": "com.canon.mtglossy",
    "platinum": "com.canon.mtplatinum",
    "luster": "com.canon.mtluster",
    "matte": "com.canon.mtmat",
    "semi": "com.canon.mtsemisuper",
}


def run(cmd):
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit("命令失败: %s\n%s" % (cmd, r.stderr.strip()))
    return r.stdout


def sips_convert(src, dst, fmt):
    run('sips -s format %s "%s" --out "%s"' % (fmt, src, dst))


def read_bmp(path):
    d = open(path, "rb").read()
    if d[:2] != b"BM":
        raise ValueError("不是 BMP 文件: " + path)
    off = struct.unpack("<I", d[10:14])[0]
    w = struct.unpack("<i", d[18:22])[0]
    h = struct.unpack("<i", d[22:26])[0]
    bpp = struct.unpack("<H", d[28:30])[0]
    if bpp != 24:
        raise ValueError("只支持 24 位 BMP，当前 %d 位" % bpp)
    return d, off, abs(w), abs(h)


def to_bmp24(src, dst):
    """尽力一次转成 24bpp BMP（不经 JPEG 中转）。
    成功返回 True；若出来是 32bpp（PNG 带 alpha 时会发生）返回 False。"""
    sips_convert(src, dst, "bmp")
    try:
        read_bmp(dst)
        return True
    except ValueError:
        return False


# 相纸实测：源灰阶 -> 需要补的红（色阶），来自 6 寸光面相纸实测
# 依据 scan_6n 实测残余二次修正（2026-12-28）：45~60 段原补偿过量约 10~19
GLOSSY_TABLE = [(0, 0.0), (15, 20.0), (30, 73.8), (45, 72.0),
                (55, 52.0), (60, 46.0), (75, 30.0), (90, 9.0), (100, 0.0)]


def table_delta(v):
    """v: 0-255 -> 该亮度下应补的红"""
    vp = v / 255.0 * 100.0
    t = GLOSSY_TABLE
    for i in range(len(t) - 1):
        a, b = t[i], t[i + 1]
        if a[0] <= vp <= b[0]:
            k = (vp - a[0]) / (b[0] - a[0])
            return a[1] + (b[1] - a[1]) * k
    return 0.0


def build_lut(amount, b_amount=0.0, channel_gamma=(1.0, 1.0, 1.0)):
    """amount: R 通道中间调抬升色阶数；b_amount: B 通道中间调抬升色阶数（补偿偏黄）
    gamma 做精细微调"""
    lut = []
    for ch, gamma in enumerate(channel_gamma):
        t = bytearray(256)
        for i in range(256):
            v = i / 255.0
            x = v
            if gamma != 1.0:
                x = v ** (1.0 / gamma) if ch == 0 else v ** gamma
            # 中间调补偿曲线：4v(1-v)，两端归零
            bump = (amount / 255.0) * 4.0 * x * (1.0 - x) if ch == 0 else 0.0
            if ch == 2:
                bump = (b_amount / 255.0) * 4.0 * x * (1.0 - x)
            y = x + bump
            t[i] = 255 if y >= 1.0 else (0 if y <= 0.0 else int(y * 255 + 0.5))
        lut.append(bytes(t))
    return lut


def apply_lut(data, off, w, h, lut):
    """BMP 像素是 BGR 排列；R 是每 3 字节的第 3 个"""
    stride = ((w * 3 + 3) // 4) * 4
    body = bytearray(data[off:off + stride * h])
    rb, gg, bb = lut[0], lut[1], lut[2]
    for y in range(h):
        s = y * stride
        e = s + w * 3
        # 24bpp BGR：byte0=B byte1=G byte2=R
        body[s:e:3] = body[s:e:3].translate(bb)
        body[s + 1:e:3] = body[s + 1:e:3].translate(gg)
        body[s + 2:e:3] = body[s + 2:e:3].translate(rb)
    head = data[:off]
    out = bytearray(head + body)
    # 修正头部里的文件大小字段
    out[2:6] = struct.pack("<I", off + stride * h)
    return bytes(out)


def apply_neutral(data, off, w, h, strength=1.0, low=20.0, high=45.0):
    """只对中性（低饱和）像素补红，彩色像素完全不动。
    判断依据：max-min 色差；<=low 认为是灰，>=high 完全不动，中间线性过渡。"""
    stride = ((w * 3 + 3) // 4) * 4
    body = bytearray(data[off:off + stride * h])
    tbl = [table_delta(v) * strength for v in range(256)]
    span = high - low
    for y in range(h):
        base = y * stride
        for x in range(w):
            i = base + x * 3
            b = body[i]; g = body[i + 1]; r = body[i + 2]
            mx = r if r > g else g
            if b > mx: mx = b
            mn = r if r < g else g
            if b < mn: mn = b
            ch = mx - mn
            if ch >= high:
                continue
            wgt = 1.0 if ch <= low else (high - ch) / span
            d = tbl[g] * wgt
            if d < 0.5:
                continue
            v = r + d
            body[i + 2] = 255 if v > 255 else int(v + 0.5)
    out = bytearray(data[:off] + body)
    out[2:6] = struct.pack("<I", off + stride * h)
    return bytes(out)


def main():
    ap = argparse.ArgumentParser(add_help=True)
    ap.add_argument("image")
    ap.add_argument("-m", "--mode", choices=["neutral", "simple"], default=None,
                    help="neutral=只修灰不动彩色；simple=全局中间调加红。"
                         "不指定时按纸张自动判断：照片纸->neutral，其它->simple")
    ap.add_argument("-f", "--fix", type=float, default=None,
                    help="neutral 模式下是补偿百分比(默认100)；simple 模式下是抬升色阶数(默认26)")
    ap.add_argument("-b", "--blue", type=float, default=0.0,
                    help="simple 模式下 B 通道中间调抬升色阶数（补偿偏黄，默认0）")
    ap.add_argument("-p", "--paper", default="auto", choices=sorted(PAPERS),
                    help="纸张类型，默认 auto")
    ap.add_argument("-n", "--copies", type=int, default=1)
    ap.add_argument("-s", "--size", default="a4", choices=["a4", "4x6"], help="纸张尺寸")
    ap.add_argument("--preview", metavar="OUT", help="只输出校正后的图，不打印")
    ap.add_argument("--dry", action="store_true", help="只显示补偿参数")
    args = ap.parse_args()

    if not os.path.exists(args.image):
        sys.exit("找不到文件: " + args.image)

    PHOTO_PAPERS = ("glossy", "platinum", "luster", "semi", "matte")
    mode = args.mode or ("neutral" if args.paper in PHOTO_PAPERS else "simple")

    if mode == "simple":
        amount = 26.0 if args.fix is None else args.fix
        b_amount = args.blue
        lut = build_lut(amount, b_amount)
        if args.dry:
            for v in (32, 64, 96, 128, 160, 192, 224):
                print("R %3d -> %3d (%+d)   B %3d -> %3d (%+d)"
                      % (v, lut[0][v], lut[0][v] - v, v, lut[2][v], lut[2][v] - v))
            return
    else:
        pct = 100.0 if args.fix is None else args.fix
        if args.dry:
            for v in (32, 64, 96, 128, 160, 192, 224):
                print("灰 %3d  补红 +%.1f" % (v, table_delta(v) * pct / 100.0))
            return
    tmp = tempfile.mkdtemp(prefix="photoprint_")
    mid_jpg = os.path.join(tmp, "mid.jpg")
    bmp_in = os.path.join(tmp, "in.bmp")
    bmp_out = os.path.join(tmp, "out.bmp")
    img_out = os.path.join(tmp, "out.jpg")

    # 输入优先直接转 BMP，只有出来是 32bpp（带 alpha）才退回 JPEG 中转，
    # 这样常见的 JPG / 无 alpha PNG 输入完全没有额外的 JPEG 往返。
    if not to_bmp24(args.image, bmp_in):
        run('sips -s format jpeg -s formatOptions 100 "%s" --out "%s"' % (args.image, mid_jpg))
        sips_convert(mid_jpg, bmp_in, "bmp")
    data, off, w, h = read_bmp(bmp_in)
    if mode == "simple":
        fixed = apply_lut(data, off, w, h, lut)
    else:
        fixed = apply_neutral(data, off, w, h, strength=pct / 100.0)
    open(bmp_out, "wb").write(fixed)
    sips_convert(bmp_out, img_out, "jpeg")

    if args.preview:
        run('cp "%s" "%s"' % (img_out, args.preview))
        print("已输出: " + args.preview)
        return

    paper = PAPERS[args.paper]
    media = "iso_a4_210x297mm" if args.size == "a4" else "na_index-4x6_4x6in"
    cmd = ('lp -d %s -n %d -o media=%s -o ColorModel=RGB -o MediaType=%s -o print-scaling=none "%s"'
           % (QUEUE, args.copies, media, paper, img_out))
    print(run(cmd).strip())
    tag = ("neutral 只修灰 %d%%" % pct) if mode != "simple" else ("simple 加红 +%.0f" % amount)
    print("模式 %s，纸张 %s" % (tag, args.paper))


if __name__ == "__main__":
    main()
