// snap.swift - take a clean still from a Mac camera, used to look at the e-paper panel while debugging.
//
// Run it through tools/cam.sh, which builds it into a small app bundle (tools/build/PanelCam.app) so macOS can ask
// for camera permission; a bare command-line binary started from Claude is refused without a prompt.
//
//   snap list
//   snap OUT.png|OUT.jpg [--cam NAME] [--warmup S] [--frames N] [--crop X,Y,W,H] [--rotate DEG] [--scale K]
//                        [--no-levels] [--fast]
//
//   --cam        first camera whose name contains NAME (default "c270"; also "facetime", "iphone")
//   --warmup     seconds for auto exposure to settle before frames are kept (default 2.5)
//   --frames     frames to average; removes most sensor noise from a still scene (default 8)
//   --crop       region of the raw frame to keep, in pixels from its top-left corner
//   --rotate     degrees counter-clockwise to straighten the crop, turned about the crop's centre
//   --scale      enlarge the result with a Lanczos filter, e.g. 4
//   --no-levels  skip the contrast stretch applied to crops (luminance 0.5 % .. 99.5 % -> full range)
//   --fast       use the fastest format (usually MJPEG-compressed) instead of the largest uncompressed one
//
// Logitech C270: 1280 x 960 uncompressed (YUY2) at 7.5 fps is the sharpest mode; its 30 fps modes are MJPEG.
// It has a fixed-focus lens and no manual exposure.

import AVFoundation
import CoreImage
import Foundation
import ImageIO
import UniformTypeIdentifiers

func fail(_ s: String) -> Never {
    FileHandle.standardError.write((s + "\n").data(using: .utf8)!)
    exit(1)
}

// ---------- arguments ----------
var args = Array(CommandLine.arguments.dropFirst())
if args.isEmpty { fail("usage: snap list | snap OUT.png [--cam NAME] [--crop X,Y,W,H] [--scale K] ...") }
let out = args.removeFirst()
var camName = "c270", warmup = 2.5, nFrames = 8, scale = 1.0, rotate = 0.0, levels = true, fast = false
var crop: CGRect? = nil
while !args.isEmpty {
    let a = args.removeFirst()
    func value() -> String {
        if args.isEmpty { fail("\(a) needs a value") }
        return args.removeFirst()
    }
    switch a {
    case "--cam": camName = value().lowercased()
    case "--warmup": warmup = Double(value()) ?? warmup
    case "--frames": nFrames = max(1, Int(value()) ?? nFrames)
    case "--scale": scale = Double(value()) ?? 1
    case "--rotate": rotate = Double(value()) ?? 0
    case "--crop":
        let p = value().split(separator: ",").compactMap { Double($0) }
        if p.count != 4 { fail("--crop wants X,Y,W,H") }
        crop = CGRect(x: p[0], y: p[1], width: p[2], height: p[3])
    case "--no-levels": levels = false
    case "--fast": fast = true
    default: fail("unknown option \(a)")
    }
}

// ---------- camera ----------
let devices = AVCaptureDevice.DiscoverySession(
    deviceTypes: [.builtInWideAngleCamera, .external, .continuityCamera],
    mediaType: .video, position: .unspecified).devices
if out == "list" {
    for d in devices { print(d.localizedName) }
    exit(0)
}
guard let dev = devices.first(where: { $0.localizedName.lowercased().contains(camName) }) else {
    fail("no camera matching '\(camName)'; have: \(devices.map { $0.localizedName })")
}

var granted = false
switch AVCaptureDevice.authorizationStatus(for: .video) {
case .authorized:
    granted = true
case .notDetermined:
    let sem = DispatchSemaphore(value: 0)
    AVCaptureDevice.requestAccess(for: .video) { ok in granted = ok; sem.signal() }
    sem.wait()
default:
    break
}
if !granted { fail("camera access denied: allow PanelCam in System Settings > Privacy & Security > Camera") }

func fourcc(_ f: AVCaptureDevice.Format) -> String {
    let c = CMFormatDescriptionGetMediaSubType(f.formatDescription)
    return String(bytes: [24, 16, 8, 0].map { UInt8((c >> $0) & 255) }, encoding: .ascii) ?? "?"
}
func dims(_ f: AVCaptureDevice.Format) -> CMVideoDimensions { CMVideoFormatDescriptionGetDimensions(f.formatDescription) }
func maxFps(_ f: AVCaptureDevice.Format) -> Double { f.videoSupportedFrameRateRanges.map { $0.maxFrameRate }.max() ?? 0 }
let uncompressed: Set<String> = ["yuvs", "2vuy", "yuv2"]
func rank(_ f: AVCaptureDevice.Format) -> (Int32, Double) {
    let d = dims(f)
    return (d.width * d.height, fast ? maxFps(f) : (uncompressed.contains(fourcc(f)) ? 1 : 0))
}
guard let fmt = dev.formats.max(by: { rank($0) < rank($1) }) else { fail("\(dev.localizedName) lists no formats") }
let fd = dims(fmt)

let session = AVCaptureSession()
guard let input = try? AVCaptureDeviceInput(device: dev), session.canAddInput(input) else {
    fail("can't open \(dev.localizedName)")
}
session.addInput(input)
let output = AVCaptureVideoDataOutput()
output.videoSettings = [
    kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA,
    kCVPixelBufferWidthKey as String: Int(fd.width),
    kCVPixelBufferHeightKey as String: Int(fd.height),
]
output.alwaysDiscardsLateVideoFrames = true
guard session.canAddOutput(output) else { fail("can't add video output") }
session.addOutput(output)

// ---------- frame averaging ----------
final class Grabber: NSObject, AVCaptureVideoDataOutputSampleBufferDelegate {
    let warmup: Double, want: Int
    var start: CMTime?
    var sum: [UInt32] = []
    var w = 0, h = 0, got = 0
    let done = DispatchSemaphore(value: 0)

    init(warmup: Double, want: Int) { self.warmup = warmup; self.want = want }

    func captureOutput(_ o: AVCaptureOutput, didOutput sb: CMSampleBuffer, from c: AVCaptureConnection) {
        guard got < want, let pb = CMSampleBufferGetImageBuffer(sb) else { return }
        let t = CMSampleBufferGetPresentationTimeStamp(sb)
        if start == nil { start = t }
        if CMTimeGetSeconds(t - start!) < warmup { return }
        CVPixelBufferLockBaseAddress(pb, .readOnly)
        defer { CVPixelBufferUnlockBaseAddress(pb, .readOnly) }
        let bw = CVPixelBufferGetWidth(pb), bh = CVPixelBufferGetHeight(pb), bpr = CVPixelBufferGetBytesPerRow(pb)
        if sum.isEmpty { w = bw; h = bh; sum = [UInt32](repeating: 0, count: w * h * 4) }
        guard bw == w, bh == h, let base = CVPixelBufferGetBaseAddress(pb) else { return }
        let p = base.assumingMemoryBound(to: UInt8.self)
        let rowLen = w * 4
        sum.withUnsafeMutableBufferPointer { s in
            for y in 0..<h {
                let row = p + y * bpr, o = y * rowLen
                for i in 0..<rowLen { s[o + i] &+= UInt32(row[i]) }
            }
        }
        got += 1
        if got == want { done.signal() }
    }
}

let grabber = Grabber(warmup: warmup, want: nFrames)
output.setSampleBufferDelegate(grabber, queue: DispatchQueue(label: "frames"))
do { try dev.lockForConfiguration() } catch { fail("can't configure \(dev.localizedName): \(error)") }
dev.activeFormat = fmt
if let r = fmt.videoSupportedFrameRateRanges.max(by: { $0.maxFrameRate < $1.maxFrameRate }) {
    dev.activeVideoMinFrameDuration = r.minFrameDuration
}
session.startRunning()  // the lock is held until the session runs, so it can't swap the format back
dev.unlockForConfiguration()
let fps = maxFps(fmt)
if grabber.done.wait(timeout: .now() + warmup + Double(nFrames) / max(fps, 1) + 15) == .timedOut {
    fail("timed out waiting for frames (got \(grabber.got))")
}
session.stopRunning()

let w = grabber.w, h = grabber.h, n = UInt32(grabber.got)
var px = [UInt8](repeating: 0, count: w * h * 4)
grabber.sum.withUnsafeBufferPointer { s in
    for i in 0..<px.count { px[i] = UInt8((s[i] + n / 2) / n) }
}
let srgb = CGColorSpace(name: CGColorSpace.sRGB)!
guard let provider = CGDataProvider(data: Data(px) as CFData),
      let frame = CGImage(width: w, height: h, bitsPerComponent: 8, bitsPerPixel: 32, bytesPerRow: w * 4, space: srgb,
                          bitmapInfo: CGBitmapInfo(rawValue: CGBitmapInfo.byteOrder32Little.rawValue
                                                   | CGImageAlphaInfo.noneSkipFirst.rawValue),
                          provider: provider, decode: nil, shouldInterpolate: false, intent: .defaultIntent)
else { fail("can't build the image") }

// ---------- crop, straighten, stretch, enlarge ----------
let ctx = CIContext(options: [.workingColorSpace: NSNull(), .outputColorSpace: NSNull()])  // plain pixel maths
var img = CIImage(cgImage: frame)
var note = ""
if let c = crop {
    let r = CGRect(x: c.minX, y: CGFloat(h) - c.maxY, width: c.width, height: c.height)  // CoreImage is y-up
    if rotate != 0 {
        img = img.transformed(by: CGAffineTransform(translationX: r.midX, y: r.midY)
            .rotated(by: rotate * .pi / 180).translatedBy(x: -r.midX, y: -r.midY))
    }
    img = img.cropped(to: r).transformed(by: CGAffineTransform(translationX: -r.minX, y: -r.minY))

    if levels {
        let e = img.extent.integral
        let count = Int(e.width) * Int(e.height)
        var buf = [UInt8](repeating: 0, count: count * 4)
        ctx.render(img, toBitmap: &buf, rowBytes: Int(e.width) * 4, bounds: e, format: .RGBA8, colorSpace: nil)
        var hist = [Int](repeating: 0, count: 256)
        for i in stride(from: 0, to: count * 4, by: 4) {
            hist[(Int(buf[i]) * 299 + Int(buf[i + 1]) * 587 + Int(buf[i + 2]) * 114) / 1000] += 1
        }
        func percentile(_ q: Double) -> Double {
            var acc = 0
            for v in 0..<256 {
                acc += hist[v]
                if Double(acc) >= q * Double(count) { return Double(v) }
            }
            return 255
        }
        let lo = percentile(0.005), hi = percentile(0.995)
        if hi - lo > 8 {
            let k = 255 / (hi - lo), b = -lo / (hi - lo)
            img = img.applyingFilter("CIColorMatrix", parameters: [
                "inputRVector": CIVector(x: k, y: 0, z: 0, w: 0),
                "inputGVector": CIVector(x: 0, y: k, z: 0, w: 0),
                "inputBVector": CIVector(x: 0, y: 0, z: k, w: 0),
                "inputAVector": CIVector(x: 0, y: 0, z: 0, w: 1),
                "inputBiasVector": CIVector(x: b, y: b, z: b, w: 0),
            ]).applyingFilter("CIColorClamp")
            note = ", levels \(Int(lo))..\(Int(hi))"
        }
    }
}
if scale != 1 {
    img = img.applyingFilter("CILanczosScaleTransform", parameters: [kCIInputScaleKey: scale, kCIInputAspectRatioKey: 1.0])
}

let ext = img.extent.integral
guard let cg = ctx.createCGImage(img, from: ext, format: .RGBA8, colorSpace: srgb) else { fail("render failed") }
let type = out.lowercased().hasSuffix(".png") ? UTType.png : UTType.jpeg
guard let dest = CGImageDestinationCreateWithURL(URL(fileURLWithPath: out) as CFURL, type.identifier as CFString, 1, nil)
else { fail("can't write \(out)") }
CGImageDestinationAddImage(dest, cg, [kCGImageDestinationLossyCompressionQuality: 0.95] as CFDictionary)
if !CGImageDestinationFinalize(dest) { fail("can't write \(out)") }
print("\(out): \(cg.width)x\(cg.height) from \(dev.localizedName) \(fd.width)x\(fd.height) \(fourcc(fmt)) "
      + "@\(Int(fps.rounded())) fps, \(grabber.got) frames averaged\(note)")
