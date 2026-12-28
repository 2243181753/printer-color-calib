import SwiftUI
import AppKit

struct Device: Codable,Identifiable {let id,name,kind:String; var uri:String?; var model:String?}
struct Snapshot: Codable {var devices:[Device]; var queues:[Device]}
struct Problem: LocalizedError {var errorDescription:String?; init(_ s:String){errorDescription=s}}
func backend(_ mode:String,_ args:[String:Any]) throws -> String {
 let data = try JSONSerialization.data(withJSONObject:args).base64EncodedString()
 let url=Bundle.main.url(forResource:"helper",withExtension:"py")!
 let process=Process(), pipe=Pipe()
 process.standardOutput=pipe;process.standardError=pipe
 if mode=="list" {
  process.executableURL=URL(fileURLWithPath:"/usr/bin/python3")
  process.arguments=["-I",url.path,mode,data]
 } else {
  let code=try Data(contentsOf:url).base64EncodedString()
  let prompt=mode=="add" ? "添加校色打印机和专用过滤器" : "删除选中的校色队列及其专用过滤器"
  let command="echo "+code+" | /usr/bin/base64 -D | /usr/bin/python3 -I - "+mode+" "+data
  process.executableURL=URL(fileURLWithPath:"/usr/bin/osascript")
  process.arguments=["-e","on run argv","-e","do shell script (item 1 of argv) with administrator privileges with prompt \""+prompt+"\"","-e","end run",command]
 }
 try process.run()
 let text=String(decoding:pipe.fileHandleForReading.readDataToEndOfFile(),as:UTF8.self)
 process.waitUntilExit()
 if process.terminationStatus != 0 {throw Problem(text.contains("-128") ? "已取消管理员授权。" : String(text.suffix(600)))}
 return text
}

func calibCall(_ action:String,_ args:[String:Any]=[:]) throws -> [String:Any] {
 let data = try JSONSerialization.data(withJSONObject:args).base64EncodedString()
 guard let url=Bundle.main.url(forResource:"calib",withExtension:"py") else {throw Problem("缺少校准组件 calib.py")}
 let process=Process(), pipe=Pipe()
 process.standardOutput=pipe;process.standardError=pipe
 process.executableURL=URL(fileURLWithPath:"/usr/bin/python3")
 process.arguments=["-I",url.path,action,data]
 try process.run()
 let text=String(decoding:pipe.fileHandleForReading.readDataToEndOfFile(),as:UTF8.self)
 process.waitUntilExit()
 if let s=text.firstIndex(of:"{"), let obj=try? JSONSerialization.jsonObject(with:Data(text[s...].utf8)) as? [String:Any] {return obj}
 throw Problem(text.trimmingCharacters(in:.whitespacesAndNewlines))
}

func num(_ d:[String:Any],_ k:String)->Double { (d[k] as? NSNumber)?.doubleValue ?? 0 }

struct Panel:View {
 @State var snapshot=Snapshot(devices:[],queues:[])
 @State var tab=0
 @State var manual=false; @State var loading=false
 @State var selected=""; @State var ip=""; @State var name="日常校色"
 @State var red="--"; @State var green="--"; @State var blue="--"; @State var calibrated=false
 @State var pending:Device?
 @State var error=""; @State var notice=""
 @State var calibStep=0; @State var calibMsg=""; @State var wiz=0
 let stepHint=["将打印一张 A4 测试页，不补偿","纸放好后点右下角「下一步」","点下面的「扫描」按钮","读扫描结果，算出补偿基线","将打印一张 A4 对比页，共 6 条","选好编号再点下一步","把补偿装成一台校色打印机"]
 @State var pick=3; @State var wizAdd=0; @State var calibBase:[String:Double]=[:]; @State var working=false
 let accent=Color(red:0.04,green:0.40,blue:0.67)
 var device:Device? {snapshot.devices.first{$0.id==selected}}
 var title:String {name.trimmingCharacters(in:.whitespacesAndNewlines)}
 var proposedName:String {
  let taken = (snapshot.devices+snapshot.queues).map{$0.name.lowercased()}
  guard taken.contains(title.lowercased()) else {return title}
  var i=2
  while taken.contains("\(title) \(i)".lowercased()) {i += 1}
  return "\(title) \(i)"
 }
 var payload:[String:Any] {get throws {
  if !manual && device == nil {throw Problem("请选择一台已安装的打印机（需支持 AirPrint），或切换到手动输入 IP。")}
  if manual {
   let a=ip.split(separator:".",omittingEmptySubsequences:false).compactMap{UInt8($0)}
   guard a.count==4,a.map({String($0)}).joined(separator:".")==ip,(a[0]==10 || (a[0]==192 && a[1]==168) || (a[0]==172 && (16...31).contains(a[1]))) else {throw Problem("请输入打印机的局域网 IPv4 地址，例如 192.168.1.20。")}
  }
  guard !title.isEmpty,title.count<=48,title.range(of:"^[\\w .+()（）-]+$",options:.regularExpression) != nil else {throw Problem("名称限 1–48 个字，可用汉字、字母、数字、空格及 . + ( ) _ -")}
  var p:[String:Any]=["name":proposedName,"ip":ip]
  if !manual,let d=device {p["source"]=d.id;p["uri"]=d.uri}
  guard calibrated,let r=Double(red),let g=Double(green),let b=Double(blue) else {
   throw Problem("还没有校准结果。请先到「校准」页签把五步走完。")
  }
  p["spec"]=["peaks":[r,g,b]]
  return p
 }}
 var hint:String {
  do {_ = try payload;return ""} catch {return error.localizedDescription}
 }
 func perform(_ op:String="list",_ args:[String:Any]=[:]){
  loading=true;error="";notice=""
  DispatchQueue.global(qos:.userInitiated).async {
   do {
    let msg=op=="list" ? "" : try backend(op,args)
    let raw=try backend("list",[:])
    let snap=try JSONDecoder().decode(Snapshot.self,from:Data(raw.utf8))
    DispatchQueue.main.async {
     snapshot=snap
     if !snap.devices.contains(where:{$0.id==selected}) {selected=snap.devices.first?.id ?? ""}
     if snap.devices.isEmpty {manual=true}
     loading=false
     if op != "list" {notice=msg}
    }
   } catch let e {DispatchQueue.main.async {loading=false;error=e.localizedDescription}}
  }
 }
 func heading(_ text:String,_ icon:String)->some View {
  Label(text,systemImage:icon).font(.system(size:14,weight:.semibold)).foregroundStyle(.primary)
 }
 func row<V:View>(_ s:String,@ViewBuilder content:()->V)->some View {
  HStack(spacing:12){Text(s).foregroundStyle(.secondary).frame(width:98,alignment:.trailing);content();Spacer(minLength:0)}
 }
 var add:some View {
  VStack(alignment:.leading,spacing:10){
   heading("添加虚拟打印机","printer")
   if !snapshot.queues.isEmpty {
    HStack(spacing:6){
     Image(systemName:"checkmark.circle.fill").foregroundStyle(.green)
     Text("已创建 \(snapshot.queues.count) 台：").font(.callout)
     Text(snapshot.queues.map{$0.name}.joined(separator:"、")).font(.callout).foregroundStyle(.secondary)
    }
   }
   HStack(spacing:5){
    ForEach(0..<3,id:\.self){i in Capsule().fill(i<=wizAdd ? accent : Color.secondary.opacity(0.16)).frame(height:4)}
   }.padding(.top,4)
   Text(addTitles[min(wizAdd,2)]).font(.system(size:18,weight:.bold)).padding(.top,2)
   Text(addNotes[min(wizAdd,2)]).font(.callout).foregroundStyle(.secondary).fixedSize(horizontal:false,vertical:true)
   if wizAdd==0 {
    connPick
   } else if wizAdd==1 {
    TextField("例如  日常校色",text:$name).frame(maxWidth:420)
   } else {
    HStack(spacing:12){
     Image(systemName:"printer.fill").font(.system(size:16)).foregroundStyle(.white).frame(width:34,height:34).background(accent,in:RoundedRectangle(cornerRadius:9))
     VStack(alignment:.leading,spacing:3){
      Text(name.isEmpty ? "（还没起名字）" : proposedName).font(.system(size:15,weight:.bold))
      Text("目标设备："+(manual ? ip : (device?.name ?? "未选择"))).font(.callout).foregroundStyle(.secondary)
      if calibrated,let r=Double(red),let g=Double(green),let b=Double(blue) {
       HStack(spacing:7){
        Text("校准值").font(.callout).foregroundStyle(.secondary)
        Circle().fill(Color.red).frame(width:8,height:8);Text("红 "+String(format:"%.1f",r)).monospacedDigit()
        Circle().fill(Color.green).frame(width:8,height:8);Text("绿 "+String(format:"%.1f",g)).monospacedDigit()
        Circle().fill(Color.blue).frame(width:8,height:8);Text("蓝 "+String(format:"%.1f",b)).monospacedDigit()
       }.font(.callout)
      }
     }
     Spacer()
    }
    .padding(12).frame(maxWidth:.infinity,alignment:.leading)
    .background(accent.opacity(0.09),in:RoundedRectangle(cornerRadius:12))
    .overlay(RoundedRectangle(cornerRadius:12).strokeBorder(accent.opacity(0.35),lineWidth:1))
    Button("创建虚拟打印机"){if let p=try? payload {perform("add",p)}}.buttonStyle(.borderedProminent).controlSize(.large).disabled(!hint.isEmpty || working)
   }
  }.textFieldStyle(.roundedBorder)
 }
 func loadCalibration(){
  DispatchQueue.global(qos:.userInitiated).async {
   guard let r=try? calibCall("status"),let st=r["state"] as? [String:Any] else {return}
   DispatchQueue.main.async {
    if let b=st["baseline"] as? [String:Any] {
     calibBase=["r":num(b,"r"),"g":num(b,"g"),"b":num(b,"b")]
    }
    if let f=st["final"] as? [String:Any] {
     red=String(format:"%.1f",num(f,"r"));green=String(format:"%.1f",num(f,"g"));blue=String(format:"%.1f",num(f,"b"))
     calibrated=true;calibStep=5
    } else if let s=st["step"] as? Int {calibStep=s}
   }
  }
 }
 func calibGo(_ a:String,_ done:@escaping ()->Void = {}){
  working=true;error="";notice="";calibMsg=""
  let args:[String:Any] = a=="scan" ? (manual ? ["ip":ip] : ["source":selected]) : (a=="apply" ? ["pick":pick] : [:])
  DispatchQueue.global(qos:.userInitiated).async {
   do {
    let r=try calibCall(a,args)
    DispatchQueue.main.async {
     working=false
     calibMsg=(r["note"] as? String) ?? ""
     if let b=r["baseline"] as? [String:Any] {
      calibBase=["r":num(b,"r"),"g":num(b,"g"),"b":num(b,"b")]
     }
     if let f=r["final"] as? [String:Any] {
      red=String(format:"%.1f",num(f,"r"));green=String(format:"%.1f",num(f,"g"));blue=String(format:"%.1f",num(f,"b"))
      calibStep=5;calibrated=true
      calibMsg += " 已经填好了，直接去「添加打印机」。"
      tab=1
     }
     if a=="chart" {calibStep=1} else if a=="scan" {calibStep=2} else if a=="analyze" {calibStep=3} else if a=="grid" {calibStep=4}
     done()
    }
   } catch let e {DispatchQueue.main.async {working=false;error=e.localizedDescription}}
  }
 }
 @ViewBuilder var connPick:some View {
  VStack(spacing:8){
   Picker("",selection:$manual){Text("已安装的打印机").tag(false);Text("手动输入 IP").tag(true)}.labelsHidden().pickerStyle(.segmented).frame(width:280)
   if manual {
    TextField("例如 192.168.1.20",text:$ip).frame(width:220)
   } else {
    Picker("",selection:$selected){
     if snapshot.devices.isEmpty {Text("尚未找到兼容设备").tag("")}
     ForEach(snapshot.devices){d in Text(d.name+"  —  "+d.kind).tag(d.id)}
    }.labelsHidden().frame(width:330)
   }
  }.textFieldStyle(.roundedBorder)
 }
 var addTitles:[String] {["选目标设备","给虚拟打印机起名字","确认并创建"]}
 var addNotes:[String] {["虚拟打印机建在这台已安装的打印机之上，原设备保留。也可以用局域网 IP 手动指定。","这个名字会出现在 ⌘P 打印列表里，建议带上「校色」两个字，方便和原打印机区分。","确认无误就创建。创建时需要管理员授权。"]}
 var stepTitles:[String] {["打印初始页","把纸放到扫描仪","扫描","分析算基线","打 ±5 对比页","挑一条最顺眼的","填进补偿值"]}
 var stepNotes:[String] {[
  "点一下，从打印机打出一张 A4 灰阶测试页。这张不做任何补偿，是给扫描仪量底子用的。",
  "纸打出来后，正面朝下放到扫描仪玻璃板上，左上角对齐。有颜色那面贴着玻璃。",
  "扫描仪自己把纸扫进电脑。盖子开合都行，只要纸贴平、没歪。",
  "量出 17 档灰阶的实际读数，再算出红、绿、蓝三个通道各该补多少。",
  "再打一张 A4，上面 6 条横带，每条补偿量差一点，左边编了 1–6。",
  "拿起来对着光看，哪一条灰最中性、不发绿不发红，就选它的编号。",
  "把选中的值填好，下一步就能直接去添加打印机。"]}
 var calibPanel:some View {
  VStack(spacing:0){
   HStack(spacing:5){
    ForEach(0..<7,id:\.self){i in
     Capsule().fill(i<=wiz ? accent : Color.secondary.opacity(0.16)).frame(height:4)
    }
   }.padding(.bottom,22)
   Spacer(minLength:0)
   VStack(spacing:13){
    Text("第 \(wiz+1) 步 / 共 7 步").font(.caption).foregroundStyle(.secondary)
    Text(stepTitles[min(wiz,6)]).font(.system(size:21,weight:.bold))
    Text(stepNotes[min(wiz,6)]).font(.callout).foregroundStyle(.secondary).multilineTextAlignment(.center).frame(maxWidth:470).fixedSize(horizontal:false,vertical:true)
    ZStack{stepFig}.frame(height:188).clipped()
    stepAction
   }
   Spacer(minLength:0)
  }
 }
 @ViewBuilder var stepFig:some View {
  switch wiz {
  case 0: FigPrint()
  case 1: FigPlaten()
  case 2: FigScan()
  case 3: FigMeasure()
  case 4: FigBands(sel:-1)
  case 5: FigBands(sel:pick-1)
  default: FigDone()
  }
 }
 @ViewBuilder var stepAction:some View {
  VStack(spacing:8){
   if wiz==0 {connPick}
   if wiz==5 {
    HStack(spacing:10){
     Text("第几条最中性：").font(.callout).foregroundStyle(.secondary)
     Picker("",selection:$pick){ForEach(1...6,id:\.self){Text("第 \($0) 条").tag($0)}}.labelsHidden().frame(width:104)
    }
   }
   Text(stepHint[wiz]).font(.caption).foregroundStyle(.secondary)
   if let (t,a2) = stepButton {
    Button(t){act(a2)}.buttonStyle(.borderedProminent).controlSize(.large)
   }
   if wiz==3 && !calibBase.isEmpty {
    Text(String(format:"基线：红 %.1f   绿 %.1f   蓝 %.1f",calibBase["r"] ?? 0,calibBase["g"] ?? 0,calibBase["b"] ?? 0)).monospacedDigit().foregroundStyle(accent).font(.callout)
   }
   if !calibMsg.isEmpty {
    Text(calibMsg).font(.caption).foregroundStyle(.secondary).multilineTextAlignment(.center).frame(maxWidth:470).fixedSize(horizontal:false,vertical:true)
   }
  }
 }

 var stepButton:(String,String)? {
  switch wiz {
  case 0: return ("打印初始页","chart")
  case 2: return ("扫描","scan")
  case 3: return ("分析算基线","analyze")
  case 4: return ("打 ±5 对比页","grid")
  case 6: return ("安装校色打印机","apply")
  default: return nil
  }
 }

 func act(_ a:String){
  if a=="apply" {calibGo("apply"); return}
  let next=wiz+1
  calibGo(a){withAnimation(.easeInOut(duration:0.25)){wiz=min(6,next)}}
 }

 var manage:some View {
  VStack(alignment:.leading,spacing:18){
   HStack{heading("本工具创建的虚拟打印机","printer.fill");Spacer();Button("刷新"){perform()}}
   Text("仅列出登记记录、过滤器和设备地址均核验通过的队列。原打印机和之前单独安装的校色版不会出现在这里。").foregroundStyle(.secondary).fixedSize(horizontal:false,vertical:true)
   if snapshot.queues.isEmpty {
    VStack(spacing:12){Image(systemName:"tray").font(.system(size:36)).foregroundStyle(.secondary);Text("暂无可管理的虚拟打印机").font(.headline);Button("去添加"){tab=0}}.frame(maxWidth:.infinity,maxHeight:.infinity)
   } else {
    ScrollView{ForEach(snapshot.queues){d in
     HStack{VStack(alignment:.leading){Text(d.name).bold();Text(d.kind+"  ·  "+d.id).font(.caption).foregroundStyle(.secondary)};Spacer();Button("删除…",role:.destructive){pending=d}}.padding(.vertical,10);Divider()
    }}
   }
  }
 }
 var body:some View {
  VStack(spacing:0){
   HStack(spacing:14){
    Image(systemName:"printer.fill").font(.system(size:25)).foregroundStyle(.white).frame(width:48,height:48).background(accent,in:RoundedRectangle(cornerRadius:12))
    VStack(alignment:.leading,spacing:3){Text("校色打印机").font(.title2.bold());Text(device?.model?.isEmpty == false ? device!.model! : "任意支持 AirPrint 的打印机").font(.callout).foregroundStyle(.secondary)}
    Spacer()
    Picker("",selection:$tab){Text("校准").tag(0);Text("添加虚拟打印机").tag(1);Text("管理与删除").tag(2)}.labelsHidden().pickerStyle(.segmented).frame(width:392)
   }.padding(24)
   VStack(alignment:.leading){if tab==0 {calibPanel} else if tab==1 {add} else {manage};Spacer(minLength:0)}.padding(24).frame(maxWidth:.infinity,maxHeight:.infinity,alignment:.topLeading).background(Color(nsColor:.controlBackgroundColor),in:RoundedRectangle(cornerRadius:15)).padding(.horizontal,24)
   HStack(spacing:12){
    if loading {ProgressView().controlSize(.small);Text("正在读取或核对打印机…")}
    else if working {ProgressView().controlSize(.small);Text("正在校准，请稍等…")}
    else if tab==0 {Text(calibrated ? "校准完成，可以去「添加打印机」建校色队列。以后要打印，用这台已校准色彩的打印机。" : "校准会真的打印 A4 纸，请先放好 A4 普通纸。").foregroundStyle(calibrated ? Color.secondary : Color.secondary).font(.callout)}
    else if tab==1 {Text((wizAdd==2 && !hint.isEmpty) ? hint : "默认 A4 · 普通纸 · 彩色 · 单面。校色后的虚拟打印机建好后，打印时选它的名字。").foregroundStyle((wizAdd==2 && !hint.isEmpty) ? Color.orange : Color.secondary).font(.callout).fixedSize(horizontal:false,vertical:true)}
    else {Text("有待处理作业的队列无法删除。").foregroundStyle(.secondary)}
    Spacer()
    if tab==0 {
     Button("上一步"){withAnimation(.easeInOut(duration:0.25)){wiz=max(0,wiz-1)}}
      .buttonStyle(.bordered).controlSize(.large)
      .disabled(working || wiz==0)
     Button("下一步"){withAnimation(.easeInOut(duration:0.25)){wiz=min(6,wiz+1)}}
      .buttonStyle(.bordered).controlSize(.large)
      .disabled(working || wiz==6)
      .padding(.trailing,4)
    }
    if tab==1 {
     Button("上一步"){withAnimation(.easeInOut(duration:0.25)){wizAdd=max(0,wizAdd-1)}}
      .buttonStyle(.bordered).controlSize(.large)
      .disabled(working || wizAdd==0)
     Button("下一步"){withAnimation(.easeInOut(duration:0.25)){wizAdd=min(2,wizAdd+1)}}
      .buttonStyle(.bordered).controlSize(.large)
      .disabled(working || wizAdd==2)
      .padding(.trailing,4)
    }
   }.frame(height:64).padding(.horizontal,26)
  }.frame(width:738,height:654).tint(accent).disabled(loading||working).onAppear{perform();loadCalibration()}
  .alert("删除这台虚拟打印机？",isPresented:Binding(get:{pending != nil},set:{if !$0{pending=nil}}),presenting:pending){d in
   Button("取消",role:.cancel){};Button("删除",role:.destructive){perform("delete",["id":d.id,"name":d.name])}
  }message:{d in Text("将删除「"+d.name+"」及其专用过滤器，原设备保留。")}
  .alert("操作提示",isPresented:Binding(get:{!error.isEmpty || !notice.isEmpty},set:{if !$0{error="";notice=""}})){Button("好"){} }message:{Text(error.isEmpty ? notice:error)}
 }
}
@main struct Manager:App {
 var body:some Scene {Window("校色打印机",id:"main"){Panel()}.windowResizability(.contentSize)}
}

// MARK: - 分步示意动画

struct FigTray: Shape {
 func path(in r:CGRect) -> Path {
  var p=Path()
  p.move(to:CGPoint(x:r.minX,y:r.minY))
  p.addLine(to:CGPoint(x:r.maxX,y:r.minY))
  p.addLine(to:CGPoint(x:r.maxX-7,y:r.maxY))
  p.addLine(to:CGPoint(x:r.minX+7,y:r.maxY))
  p.closeSubpath()
  return p
 }
}

struct FigCorner: View {
 var color:Color = .black
 var size:CGFloat = 13
 var body: some View {
  Path{p in
   p.move(to:CGPoint(x:0,y:0))
   p.addLine(to:CGPoint(x:size,y:0))
   p.addLine(to:CGPoint(x:0,y:size))
   p.closeSubpath()
  }
  .fill(color)
  .frame(width:size,height:size)
 }
}

struct FigSheet: View {
 var w:CGFloat = 76
 var h:CGFloat = 106
 var turned:Bool = false
 var cornerOp:Double? = nil
 var body: some View {
  let g=CGFloat(w*0.035)
  let s=CGFloat(w*0.12)
  let op:Double = turned ? 0.5 : 1.0
  let red=Color(red:0.88,green:0.16,blue:0.16)
  let green=Color(red:0.20,green:0.66,blue:0.28)
  let blue=Color(red:0.16,green:0.32,blue:0.86)
  let black=Color.black
  // 竖放（第1步）：红 绿 / 蓝 黑；横放（第2步，纸转到扫描仪里）：红 蓝 / 绿 黑
  let c1 = red
  let c2 = turned ? blue : green
  let c3 = turned ? green : blue
  let c4 = black
  RoundedRectangle(cornerRadius:3).fill(Color.white)
   .overlay(RoundedRectangle(cornerRadius:3).stroke(Color.secondary.opacity(0.45),lineWidth:1))
   .overlay(alignment:.topLeading){FigCorner(color:.black,size:w*0.17).padding(w*0.06).opacity(cornerOp ?? op)}
   .overlay{
    VStack(spacing:g){
     HStack(spacing:g){
      Rectangle().fill(c1).opacity(op)
      Rectangle().fill(c2).opacity(op)
     }
     HStack(spacing:g){
      Rectangle().fill(c3).opacity(op)
      Rectangle().fill(c4).opacity(op)
     }
    }
    .frame(width:s*2+g,height:s*2+g)
   }
   .frame(width:w,height:h)
 }
}

struct FigPrint: View {
 @State var go=false
 var body: some View {
  ZStack{
   FigSheet().offset(y: go ? 40 : 28)
   RoundedRectangle(cornerRadius:9).fill(Color.secondary.opacity(0.30)).frame(width:152,height:58)
    .overlay(RoundedRectangle(cornerRadius:1).fill(Color.white).frame(width:100,height:5).offset(y:23))
    .overlay(Image(systemName:"printer.fill").font(.system(size:16)).foregroundStyle(.secondary).offset(y:-6))
    .offset(y:-50)
   FigTray().fill(Color.secondary.opacity(0.35))
    .overlay(FigTray().stroke(Color.secondary.opacity(0.55),lineWidth:1))
    .frame(width:124,height:14)
    .offset(y:-18)
  }
  .frame(width:200,height:190)
  .onAppear{withAnimation(.easeInOut(duration:2.0).repeatForever(autoreverses:true)){go=true}}
 }
}

struct FigPlaten: View {
 var body: some View {
  TimelineView(.animation) { tl in
   let period = 3.0
   let ph = CGFloat((1 - cos(2 * Double.pi * tl.date.timeIntervalSinceReferenceDate / period)) / 2)
   ZStack{
    RoundedRectangle(cornerRadius:5).fill(Color.secondary.opacity(0.15))
     .overlay(RoundedRectangle(cornerRadius:5).stroke(Color.secondary.opacity(0.35),lineWidth:1))
     .frame(width:62,height:44)
     .offset(y:82)
    RoundedRectangle(cornerRadius:10).fill(Color.secondary.opacity(0.15)).frame(width:176,height:132)
     .overlay(RoundedRectangle(cornerRadius:10).stroke(Color.secondary.opacity(0.30),lineWidth:1))
     .offset(y:-6)
    RoundedRectangle(cornerRadius:4).stroke(Color.secondary.opacity(0.35),lineWidth:1).frame(width:154,height:109).offset(y:-6)
    Rectangle().fill(Color.secondary.opacity(0.45)).frame(width:7,height:109).offset(x:-73.5,y:-6)
    Rectangle().fill(Color.secondary.opacity(0.45)).frame(width:154,height:7).offset(x:0,y:-57)
    FigCorner(color:.secondary.opacity(0.55),size:25).offset(x:-48,y:-32)
    FigSheet(w:148,h:105,turned:true,cornerOp: 0.5 + 0.5 * Double(ph))
     .offset(x: 28 - 24 * ph, y: 26 - 27 * ph)
   }
  }
 }
}

struct FigScan: View {
 @State var x:CGFloat = -80
 var body: some View {
  ZStack{
   RoundedRectangle(cornerRadius:10).fill(Color.secondary.opacity(0.15)).frame(width:210,height:132)
   RoundedRectangle(cornerRadius:3).fill(Color.white).overlay(RoundedRectangle(cornerRadius:3).stroke(Color.secondary.opacity(0.4))).frame(width:150,height:112)
    .overlay(VStack(spacing:3){ForEach(0..<5,id:\.self){_ in Capsule().fill(Color.black.opacity(0.25)).frame(width:96,height:5)}})
   RoundedRectangle(cornerRadius:2).fill(LinearGradient(colors:[Color.accentColor.opacity(0),Color.accentColor.opacity(0.55),Color.accentColor.opacity(0)],startPoint:.top,endPoint:.bottom))
    .frame(width:26,height:112).offset(x:x)
  }
  .onAppear{withAnimation(.easeInOut(duration:1.5).repeatForever(autoreverses:true)){x=72}}
 }
}

struct FigMeasure: View {
 @State var x:CGFloat = -92
 var body: some View {
  ZStack{
   HStack(spacing:4){
    ForEach(0..<17,id:\.self){i in
     RoundedRectangle(cornerRadius:1).fill(Color(white:Double(i)/16.0)).frame(width:7,height:96)
    }
   }
   RoundedRectangle(cornerRadius:2).stroke(Color.accentColor,lineWidth:2).frame(width:16,height:104).offset(x:x)
  }
  .onAppear{withAnimation(.easeInOut(duration:2.2).repeatForever(autoreverses:true)){x=92}}
 }
}

struct FigBands: View {
 var sel:Int
 var body: some View {
  VStack(spacing:5){
   ForEach(0..<6,id:\.self){k in
    HStack(spacing:6){
     Text("\(k+1)").font(.system(size:9,weight:.bold)).foregroundStyle(.secondary).frame(width:10)
     HStack(spacing:2){
      ForEach(0..<17,id:\.self){i in
       RoundedRectangle(cornerRadius:1).fill(Color(white:Double(i)/16.0)).frame(width:8,height:16)
      }
     }
     .padding(.vertical,2)
     .padding(.horizontal,3)
     .background(sel==k ? Color.accentColor.opacity(0.14) : Color.clear,in:RoundedRectangle(cornerRadius:3))
     .overlay(RoundedRectangle(cornerRadius:3).stroke(sel==k ? Color.accentColor : Color.clear,lineWidth:1.5))
    }
   }
  }
 }
}

struct FigDone: View {
 @State var on=false
 var body: some View {
  VStack(spacing:14){
   HStack(spacing:16){
    ForEach(0..<3,id:\.self){i in
     VStack(spacing:6){
      Circle().fill([Color.red,Color.green,Color.blue][i]).frame(width:9,height:9)
      Text(["--","--","--"][i]).font(.system(size:13,weight:.bold,design:.monospaced)).foregroundStyle(.secondary)
     }
    }
   }
   HStack(spacing:10){
    RoundedRectangle(cornerRadius:4).fill(Color(white:128/255.0)).frame(width:30,height:22)
    Image(systemName:"arrow.right").foregroundStyle(.secondary)
    RoundedRectangle(cornerRadius:4).fill(Color(red:0.62,green:0.5,blue:0.51)).frame(width:30,height:22)
   }.opacity(on ? 1 : 0.35)
  }
  .onAppear{withAnimation(.easeInOut(duration:1.2).repeatForever(autoreverses:true)){on=true}}
 }
}
