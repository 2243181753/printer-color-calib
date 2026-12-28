# Canon TR4650 校色打印机（macOS）

给 Canon PIXMA TR4650 / TR4600 series（PG-545 / CL-546 注墨墨盒）做**像素级偏色校准**，并把校准结果装成一台 macOS 系统级的**校色虚拟打印机**：以后任何 App 打印时直接选它，就会自动走补偿，不改原文件、不改 ICC。

## 问题

这台机器用注墨的 CL-546 彩色墨盒，实测灰阶 R 通道比 G 低 20~26 个色阶（中间调最严重），打出来灰色和暗部明显发青绿。打印机自身的色彩管理救不了，只能**打印前在像素层面补偿**。

## 补偿原理

把 R（红）通道在中间调抬起来，黑端和白端不动，补偿量按

```
y = v + (a/255) * 4 * v * (1 - v)
```

分布：`v` 为 0~255 的原值，`a` 为峰值补偿量。中间调最强、两端归零，不会把纯黑压死或把高光烧掉。`-b` 对蓝通道同理。

实测最优值（A4 普通纸与 6 寸相纸通用，6 寸打**背面**）：

```
-f 31 -b 3 -p plain
```

`-f` 补红量、`-b` 补蓝量，绿通道不动。数值上 `-f 36 -b 6` 更接近中性（R−G ≈ ±1），但这台机器的肉眼判断偏暖，**以肉眼为准**，所以定在 `-f 31 -b 3`（R−G ≈ −4）。

## 会做什么

1. **打印初始页** — 出一张 A4 灰阶/色块测试页（不补偿）
2. **把纸放到扫描仪**（人手动作，界面有动画示意：黑角对左上、横放色块顺序）
3. **扫描** — eSCL 300dpi 回读
4. **分析算基线** — 逐档比较期望值与实测值，拟合出 R/B 的峰值补偿量
5. **打 ±5 对比页** — 六档偏移各一条带
6. **挑一条最顺眼的** — 人眼判断，填编号
7. **装成 CUPS 校色队列** — 生成虚拟打印机，此后打印直接选它

生成的不是 ICC 而是**CUPS filter**：把 PPD 挂在 `application/vnd.cups-raster → image/urf` 段，filter 内部 `execv` 系统自带的 `rastertourf`，在转换前对 raster 逐像素做上面的 LUT，再把结果交给原驱动。所以任何 App、任何格式（含不支持的 PDF 直通）都能走。

## 目录

```
panel/Panel.swift    SwiftUI 界面（7 步向导 + 添加虚拟打印机 3 步向导）
panel/calib.py       校准主流程：chart / scan / analyze / grid / apply / status
panel/chart.swift    PDF 测试页生成（AppKit + CoreText，含中文）
panel/helper.py      提权安装 CUPS 队列（内嵌 filter 的 C 源码与 PPD）
panel/build.sh       打包成 .app
tools/photoprint.py  命令行版像素补偿打印（单图直接打印）
```

## 构建

```bash
cd panel
bash build.sh     # 产物在 ../../outputs/佳能校色打印机管理.app
```

依赖：macOS 14+、Xcode 命令行工具（swiftc）、系统自带 `/usr/bin/python3`。不需要 pip 包。

## 命令行用法

```bash
python3 tools/photoprint.py 照片.jpg              # 默认补偿打印
python3 tools/photoprint.py 照片.jpg -f 0         # 不补偿
python3 tools/photoprint.py 照片.jpg --preview out.jpg   # 只出校正图
```

## 注意

- 校准过程**会真的打印 A4 纸**，请先放好纸。
- 安装队列要管理员密码（写 `/Library/Printers` 和 `/etc/cups/ppd`）。
- CUPS 走本机 UNIX socket（`/private/var/run/cupsd`），不要设 `CUPS_SERVER=localhost`，否则 root 也会被拒。
- App 内访问局域网扫描仪要走直连，系统代理会返回 502。
- 换分辨率或换机型需要重新校准。

## License

MIT
