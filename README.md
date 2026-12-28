# 校色打印机（macOS · 通用版）

给**任意支持 AirPrint 打印 + eSCL 扫描的打印机**做**像素级偏色校准**，并把校准结果装成一台 macOS 系统级的**校色虚拟打印机**：以后任何 App 打印时直接选它，就会自动走补偿，不改原文件、不改 ICC。

不限品牌和型号：只要打印机在系统里已经装好、PPD 里带 `image/urf`（AirPrint 机基本都有），就能用同一套 7 步流程校准出这台机器专属的校色队列。换机器不用改代码，重新走一遍校准即可。

## 问题

很多喷墨机（尤其注墨、第三方墨水）会出现通道不平衡：实测灰阶里某个通道比其它低 20 个色阶以上，打出来灰色和暗部明显偏色。打印机自身的色彩管理救不了，只能**打印前在像素层面补偿**。

## 补偿原理

把偏低的通道在中间调抬起来，黑端和白端不动，补偿量按

```
y = v + (a/255) * 4 * v * (1 - v)
```

分布：`v` 为 0~255 的原值，`a` 为峰值补偿量。中间调最强、两端归零，不会把纯黑压死或把高光烧掉。红、蓝通道各有一个峰值（`-f` 补红、`-b` 补蓝），绿通道不动。

峰值得靠校准测出来，各台机器不同。一台注墨喷墨机的实测例子：峰值大约「补红 31、补蓝 3」，A4 普通纸和 6 寸相纸都走这一套（6 寸打有涂层那面的背面）：

```
-f 31 -b 3 -p plain
```

那台机器上数值更中性的档位（`-f 36 -b 6`，R−G ≈ ±1）反而肉眼偏暖，所以最终定在 `-f 31 -b 3`（R−G ≈ −4）。**以肉眼为准**，别照抄别人的数——App 走一遍校准会算出你自己机器的那组。

## 会做什么

1. **打印初始页** — 出一张 A4 灰阶/色块测试页（不补偿）
2. **把纸放到扫描仪**（人手动作，界面有动画示意：黑角对左上、横放色块顺序）
3. **扫描** — eSCL 300dpi 回读
4. **分析算基线** — 逐档比较期望值与实测值，拟合出各通道的峰值补偿量
5. **打 ±5 对比页** — 六档偏移各一条带
6. **挑一条最顺眼的** — 人眼判断，填编号
7. **装成 CUPS 校色队列** — 生成虚拟打印机，此后打印直接选它

生成的不是 ICC 而是**CUPS filter**：以目标队列自己的 PPD 为模板，挂上 `application/vnd.cups-raster → image/urf` 段，filter 内部 `execv` 系统自带的 `rastertourf`，在转换前对 raster 逐像素做上面的 LUT，再把结果交给原驱动。因为是整份 PPD 复制过来的，纸型、双面、分辨率等原机能力全部保留。

## 通用化要点（v3.x）

- 设备列表不按型号筛选：任何 PPD 含 `image/urf` 的已安装队列都可用，界面显示它的 `ModelName` 作副标题。
- 校色队列的 PPD 由**源队列 PPD 逐行复制**生成（只删原 `*NickName` / `*cupsFilter*`，追加自己的），换机型零适配。
- 登记目录 `/Library/Printers/ColorCalibMapped`，队列名 `CALMAP_<16hex>`，与机型无关；旧 `/Library/Printers/TR4650Mapped` 记录兼容读取。
- 打印纸型可传（默认 `iso_a4_210x297mm`，6 寸相纸用 `na_index-4x6_4x6in`）。
- 测试页右上角按当前目标设备动态显示，不写死型号。
- 重名不拦，自动加序号。

## 目录

```
panel/Panel.swift    SwiftUI 界面（7 步校准向导 + 添加虚拟打印机 3 步向导）
panel/calib.py       校准主流程：chart / scan / analyze / grid / apply / status
panel/chart.swift    PDF 测试页生成（AppKit + CoreText，含中文标注）
panel/helper.py      提权安装 CUPS 队列（内嵌 filter 的 C 源码、目录登记与 PPD 生成）
panel/build.sh       打包成 .app
tools/photoprint.py  命令行版像素补偿打印（单图直接打印）
```

## 构建

```bash
cd panel
bash build.sh     # 产物在 ../../outputs/校色打印机.app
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
- 需要打印机已在系统里装好、且支持 AirPrint（PPD 含 `image/urf`）；不支持 URF 的老机型不适用。
- 打印后要用扫描仪回读，扫描走 eSCL（局域网/IPP），不需要额外驱动。
- CUPS 走本机 UNIX socket（`/private/var/run/cupsd`），不要设 `CUPS_SERVER=localhost`，否则 root 也会被拒。
- App 内访问局域网扫描仪要走直连，系统代理会返回 502。
- 每台机器偏色不同，换机器要重新走一遍校准，不要照搬上面的数值。

## License

MIT
