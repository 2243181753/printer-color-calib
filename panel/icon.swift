import AppKit
let folder="Print.iconset/"
for size in [16,32,128,256,512] {
 for scale in [1,2] {
  let w=size*scale
  let rep=NSBitmapImageRep(bitmapDataPlanes:nil,pixelsWide:w,pixelsHigh:w,bitsPerSample:8,samplesPerPixel:4,hasAlpha:true,isPlanar:false,colorSpaceName:.deviceRGB,bytesPerRow:0,bitsPerPixel:0)!
  NSGraphicsContext.saveGraphicsState()
  NSGraphicsContext.current=NSGraphicsContext(bitmapImageRep:rep)
  let t=NSAffineTransform(); t.scale(by:CGFloat(w)/1024);t.concat()
  func box(_ x:Int,_ y:Int,_ w:Int,_ h:Int,_ r:Int,_ col:NSColor){col.setFill();NSBezierPath(roundedRect:NSRect(x:x,y:y,width:w,height:h),xRadius:CGFloat(r),yRadius:CGFloat(r)).fill()}
  let bg=NSBezierPath(roundedRect:NSRect(x:84,y:84,width:856,height:856),xRadius:202,yRadius:202)
  NSGradient(starting:NSColor(red:0.04,green:0.24,blue:0.5,alpha:1),ending:NSColor(red:0.09,green:0.58,blue:0.88,alpha:1))!.draw(in:bg,angle:90)
  box(315,644,394,150,28,.white);box(211,356,602,254,49,.white);box(291,314,442,156,25,NSColor(red:0.07,green:0.32,blue:0.58,alpha:1));box(315,229,394,216,14,.white)
  for (i,c) in [NSColor.systemCyan,.systemPink,.systemYellow,.black].enumerated(){box(349+i*84,271,73,130,6,c)}
  box(694,521,59,28,12,.systemGreen)
  NSGraphicsContext.restoreGraphicsState()
  try! rep.representation(using:.png,properties:[:])!.write(to:URL(fileURLWithPath:folder+"icon_\(size)x\(size)"+(scale==2 ? "@2x":"")+".png"))
 }
}
