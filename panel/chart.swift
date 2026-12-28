import AppKit
import CoreText
import Foundation

let PT: CGFloat = 72.0 / 25.4
let PW: CGFloat = 210.0
let PH: CGFloat = 297.0

var gctx: CGContext?

func lut(_ peak: Double) -> [Double] {
    var out: [Double] = []
    for i in 0...255 {
        let v = Double(i) / 255.0
        let y = v + (peak / 255.0) * 4.0 * v * (1.0 - v)
        out.append(max(0.0, min(1.0, y)))
    }
    return out
}

func rgb(_ v: Double) -> CGColor {
    let c = CGFloat(max(0, min(1, v)))
    return CGColor(srgbRed: c, green: c, blue: c, alpha: 1)
}

func color(_ r: Double, _ g: Double, _ b: Double) -> CGColor {
    CGColor(srgbRed: CGFloat(r / 255.0), green: CGFloat(g / 255.0), blue: CGFloat(b / 255.0), alpha: 1)
}

func box(_ ctx: CGContext, _ x: CGFloat, _ y: CGFloat, _ w: CGFloat, _ h: CGFloat, _ c: CGColor) {
    ctx.setFillColor(c)
    ctx.fill(CGRect(x: x * PT, y: y * PT, width: w * PT, height: h * PT))
}

func strokeBox(_ ctx: CGContext, _ x: CGFloat, _ y: CGFloat, _ w: CGFloat, _ h: CGFloat,
               _ gray: CGFloat, _ lw: CGFloat = 0.3) {
    ctx.setStrokeColor(CGColor(srgbRed: gray, green: gray, blue: gray, alpha: 1))
    ctx.setLineWidth(lw * PT)
    ctx.stroke(CGRect(x: x * PT, y: y * PT, width: w * PT, height: h * PT))
}

func font(_ size: CGFloat, _ bold: Bool) -> NSFont {
    let name = bold ? "PingFangSC-Semibold" : "PingFangSC-Regular"
    return NSFont(name: name, size: size) ?? NSFont.systemFont(ofSize: size, weight: bold ? .semibold : .regular)
}

func mkline(_ s: String, _ size: CGFloat, _ bold: Bool, _ gray: CGFloat) -> CTLine {
    let attrs: [NSAttributedString.Key: Any] = [
        .font: font(size, bold),
        .foregroundColor: NSColor(srgbRed: gray, green: gray, blue: gray, alpha: 1),
    ]
    return CTLineCreateWithAttributedString(NSAttributedString(string: s, attributes: attrs))
}

func txt(_ s: String, _ x: CGFloat, _ y: CGFloat, _ size: CGFloat, bold: Bool = false, gray: CGFloat = 0.0) {
    guard let ctx = gctx else { return }
    ctx.textPosition = CGPoint(x: x * PT, y: y * PT)
    CTLineDraw(mkline(s, size, bold, gray), ctx)
}

/// 水平居中：cx 是中心 x（mm）
func ctxt(_ s: String, _ cx: CGFloat, _ y: CGFloat, _ size: CGFloat, bold: Bool = false, gray: CGFloat = 0.0) {
    let l = mkline(s, size, bold, gray)
    let w = CGFloat(CTLineGetTypographicBounds(l, nil, nil, nil)) / PT
    guard let ctx = gctx else { return }
    ctx.textPosition = CGPoint(x: (cx - w / 2) * PT, y: y * PT)
    CTLineDraw(l, ctx)
}

func rtxt(_ s: String, _ rightX: CGFloat, _ y: CGFloat, _ size: CGFloat, bold: Bool = false, gray: CGFloat = 0.0) {
    let l = mkline(s, size, bold, gray)
    let w = CGFloat(CTLineGetTypographicBounds(l, nil, nil, nil)) / PT
    guard let ctx = gctx else { return }
    ctx.textPosition = CGPoint(x: (rightX - w) * PT, y: y * PT)
    CTLineDraw(l, ctx)
}

func hline(_ ctx: CGContext, _ x1: CGFloat, _ x2: CGFloat, _ y: CGFloat, _ gray: CGFloat, _ lw: CGFloat = 0.25) {
    ctx.setStrokeColor(CGColor(srgbRed: gray, green: gray, blue: gray, alpha: 1))
    ctx.setLineWidth(lw * PT)
    ctx.move(to: CGPoint(x: x1 * PT, y: y * PT))
    ctx.addLine(to: CGPoint(x: x2 * PT, y: y * PT))
    ctx.strokePath()
}

func tri(_ ctx: CGContext, _ x: CGFloat, _ y: CGFloat, _ s: CGFloat) {
    ctx.setFillColor(CGColor(srgbRed: 0, green: 0, blue: 0, alpha: 1))
    ctx.beginPath()
    ctx.move(to: CGPoint(x: x * PT, y: y * PT))
    ctx.addLine(to: CGPoint(x: (x + s) * PT, y: y * PT))
    ctx.addLine(to: CGPoint(x: x * PT, y: (y - s) * PT))
    ctx.closePath()
    ctx.fillPath()
}

func cornerMark(_ ctx: CGContext, _ x: CGFloat = 9, _ y: CGFloat = 289, _ s: CGFloat = 11) {
    tri(ctx, x, y, s)
}

let LEVELS: [Int] = stride(from: 0, through: 240, by: 15).map { $0 }

func openPDF(_ path: String) -> CGContext? {
    let url = URL(fileURLWithPath: path) as CFURL
    guard let consumer = CGDataConsumer(url: url) else { return nil }
    var mbox = CGRect(x: 0, y: 0, width: PW * PT, height: PH * PT)
    guard let ctx = CGContext(consumer: consumer, mediaBox: &mbox, nil) else { return nil }
    ctx.beginPDFPage(nil)
    gctx = ctx
    return ctx
}

func finish(_ ctx: CGContext) {
    ctx.endPDFPage()
    ctx.closePDF()
}

// ---------- 第 1 页：初始页 ----------
func initial(_ path: String) {
    guard let ctx = openPDF(path) else { return }
    cornerMark(ctx, 9, 289, 9)

    txt("COLOR CALIBRATION　校准测试页", 26, 283, 13, bold: true)
    let pt = (ProcessInfo.processInfo.environment["CALIB_PRINTER"] ?? "").replacingOccurrences(of: "_", with: " ")
    if !pt.isEmpty { rtxt(pt, 195, 283, 7, gray: 0.45) }
    hline(ctx, 15, 195, 276, 0.55, 0.35)

    let df = DateFormatter()
    df.dateFormat = "yyyy-MM-dd"
    txt("A4 普通纸　·　100% 无缩放　·　不补偿初始页　·　" + df.string(from: Date()), 15, 269, 7, gray: 0.45)
    rtxt("黑角对齐扫描仪左上角", 195, 269, 7, gray: 0.45)

    // 01 灰阶
    txt("01　灰阶阶梯", 15, 250, 9, bold: true)
    rtxt("NEUTRAL GRAY 17 STEPS　0 – 240", 195, 250, 7, gray: 0.45)
    let w: CGFloat = 9.4, gap: CGFloat = 1.3, h: CGFloat = 58.0, y0: CGFloat = 176.0
    for (i, v) in LEVELS.enumerated() {
        let x = 15 + CGFloat(i) * (w + gap)
        box(ctx, x, y0, w, h, rgb(Double(v) / 255.0))
        ctxt("\(v)", x + w / 2, y0 - 7, 5.5, gray: 0.4)
    }
    strokeBox(ctx, 14.5, y0 - 1.5, 182.4, h + 3, 0.8, 0.2)

    // 02 纯色块
    txt("02　纯色块", 15, 155, 9, bold: true)
    rtxt("SOLID PATCHES　各 100%", 195, 155, 7, gray: 0.45)
    let cols: [(String, String, Double, Double, Double)] = [
        ("青", "C", 0, 255, 255), ("洋红", "M", 255, 0, 255), ("黄", "Y", 255, 255, 0),
        ("红", "R", 255, 0, 0), ("绿", "G", 0, 255, 0), ("蓝", "B", 0, 0, 255), ("黑", "K", 0, 0, 0),
    ]
    let cw: CGFloat = 23.8, cgap: CGFloat = 2.0, ch: CGFloat = 64.0, cy: CGFloat = 84.0
    for (i, c) in cols.enumerated() {
        let x = 15 + CGFloat(i) * (cw + cgap)
        box(ctx, x, cy, cw, ch, color(c.2, c.3, c.4))
        ctxt(c.1, x + cw / 2, cy - 8, 6.5, bold: true)
        ctxt(c.0, x + cw / 2, cy - 15, 6, gray: 0.45)
    }

    hline(ctx, 15, 195, 40, 0.55, 0.35)
    txt("校准测试页 · v1 · 共 2 页　第 1 页：初始页", 15, 33, 6, gray: 0.55)
    rtxt("打印后不需任何处理，直接放入扫描仪", 195, 33, 6, gray: 0.55)

    finish(ctx)
}

// ---------- 第 2 页：对比页 ----------
func grid(_ path: String, channel: Int, base: [Double], offsets: [Double]) {
    guard let ctx = openPDF(path) else { return }
    cornerMark(ctx, 9, 289, 9)
    let names = ["补红量", "补绿量", "补蓝量"]

    txt("COLOR CALIBRATION　对比页", 26, 283, 13, bold: true)
    let pt2 = (ProcessInfo.processInfo.environment["CALIB_PRINTER"] ?? "").replacingOccurrences(of: "_", with: " ")
    if !pt2.isEmpty { rtxt(pt2, 195, 283, 7, gray: 0.45) }
    hline(ctx, 15, 195, 276, 0.55, 0.35)

    let off = offsets.map { Int($0.rounded()) }
    let df = DateFormatter()
    df.dateFormat = "yyyy-MM-dd"
    txt("A4 普通纸　·　100% 无缩放　·　只改" + names[channel] + "　·　" + df.string(from: Date()), 15, 269, 7, gray: 0.45)
    rtxt("黑角对齐扫描仪左上角", 195, 269, 7, gray: 0.45)

    txt("01　六档对比", 15, 250, 9, bold: true)
    rtxt("挑灰最中性的一条，回软件填它左边的编号", 195, 250, 7, gray: 0.45)

    let n = offsets.count
    let top: CGFloat = 234.0, bottom: CGFloat = 52.0
    let bh = (top - bottom) / CGFloat(n)
    let w: CGFloat = 8.6, gap: CGFloat = 1.5

    for k in 0..<n {
        var p = base
        p[channel] += offsets[k]
        let lr = lut(p[0]), lg = lut(p[1]), lb = lut(p[2])
        let y0 = top - CGFloat(k + 1) * bh
        ctxt("\(k + 1)", 7.5, y0 + bh / 2 - 5, 14, bold: true)
        ctxt((off[k] > 0 ? "+" : "") + "\(off[k])", 7.5, y0 + bh / 2 - 11.5, 5.5, gray: 0.5)
        for (i, v) in LEVELS.enumerated() {
            let x = 18 + CGFloat(i) * (w + gap)
            box(ctx, x, y0 + 5, w, bh - 11,
                CGColor(srgbRed: CGFloat(lr[v]), green: CGFloat(lg[v]), blue: CGFloat(lb[v]), alpha: 1))
        }
    }
    strokeBox(ctx, 17.4, bottom - 2, 176, top - bottom + 4, 0.8, 0.2)

    hline(ctx, 15, 195, 40, 0.55, 0.35)
    txt("校准测试页 · v1 · 共 2 页　第 2 页：对比页", 15, 27, 6, gray: 0.55)
    rtxt("数值仅供参考，以肉眼为准", 195, 27, 6, gray: 0.55)

    finish(ctx)
}

// ---------- 入口 ----------
let a = CommandLine.arguments
guard a.count >= 3 else {
    print("usage: chart initial <out.pdf> | chart grid <out.pdf> <ch> <r> <g> <b> <o1,o2,...>")
    exit(2)
}
if a[1] == "initial" {
    initial(a[2])
} else if a[1] == "grid", a.count >= 8 {
    let ch = Int(a[3]) ?? 0
    let base = [Double(a[4]) ?? 0, Double(a[5]) ?? 0, Double(a[6]) ?? 0]
    let offs = a[7].split(separator: ",").compactMap { Double($0) }
    grid(a[2], channel: ch, base: base, offsets: offs)
} else {
    print("bad args")
    exit(2)
}
