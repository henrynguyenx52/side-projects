import AVFoundation
import CoreGraphics
import CoreML
import Foundation
import ImageIO
import MatAnyoneKitCoreML

enum CLIError: Error, CustomStringConvertible {
    case usage
    case message(String)

    var description: String {
        switch self {
        case .usage:
            return "usage: matanyone-cli INPUT.mp4 MASK.png OUTPUT.raw MODELS_DIR [warmup]"
        case .message(let text):
            return text
        }
    }
}

func loadMask(path: String, width: Int, height: Int) throws -> [Float] {
    let url = URL(fileURLWithPath: path) as CFURL
    guard let source = CGImageSourceCreateWithURL(url, nil),
          let image = CGImageSourceCreateImageAtIndex(source, 0, nil) else {
        throw CLIError.message("cannot read mask: \(path)")
    }

    var bytes = [UInt8](repeating: 0, count: width * height)
    guard let context = CGContext(
        data: &bytes,
        width: width,
        height: height,
        bitsPerComponent: 8,
        bytesPerRow: width,
        space: CGColorSpaceCreateDeviceGray(),
        bitmapInfo: CGImageAlphaInfo.none.rawValue
    ) else {
        throw CLIError.message("cannot create mask context")
    }
    context.interpolationQuality = .high
    context.draw(image, in: CGRect(x: 0, y: 0, width: width, height: height))
    return bytes.map { $0 >= 128 ? 1 : 0 }
}

func run() throws {
    let args = CommandLine.arguments
    guard args.count >= 5 else { throw CLIError.usage }

    let inputURL = URL(fileURLWithPath: args[1])
    let maskPath = args[2]
    let outputURL = URL(fileURLWithPath: args[3])
    let modelsURL = URL(fileURLWithPath: args[4], isDirectory: true)
    let warmup = args.count > 5 ? (Int(args[5]) ?? 5) : 5

    let model = try MatAnyoneCoreML(
        modelsDir: modelsURL,
        computeUnits: .cpuAndNeuralEngine,
        unitOverrides: ["objsummary": .cpuAndGPU]
    )
    let engine = MatAnyoneCoreMLEngine(model: model)
    let bridge = CoreMLFrameBridge(width: model.workingW, height: model.workingH)
    let seedMask = try loadMask(path: maskPath, width: model.workingW, height: model.workingH)

    if FileManager.default.fileExists(atPath: outputURL.path) {
        try FileManager.default.removeItem(at: outputURL)
    }
    FileManager.default.createFile(atPath: outputURL.path, contents: nil)
    let output = try FileHandle(forWritingTo: outputURL)
    defer { try? output.close() }

    let asset = AVURLAsset(url: inputURL)
    guard let track = asset.tracks(withMediaType: .video).first else {
        throw CLIError.message("input has no video track")
    }
    let reader = try AVAssetReader(asset: asset)
    let settings: [String: Any] = [
        kCVPixelBufferPixelFormatTypeKey as String: kCVPixelFormatType_32BGRA
    ]
    let readerOutput = AVAssetReaderTrackOutput(track: track, outputSettings: settings)
    readerOutput.alwaysCopiesSampleData = false
    guard reader.canAdd(readerOutput) else {
        throw CLIError.message("cannot add video reader output")
    }
    reader.add(readerOutput)
    guard reader.startReading() else {
        throw CLIError.message("cannot start reader: \(reader.error?.localizedDescription ?? "unknown")")
    }

    var frameIndex = 0
    let started = Date()
    while let sample = readerOutput.copyNextSampleBuffer(),
          let pixelBuffer = CMSampleBufferGetImageBuffer(sample) {
        guard let image = bridge.imageTensor(from: pixelBuffer) else {
            throw CLIError.message("preprocess failed at frame \(frameIndex)")
        }
        let alpha = try frameIndex == 0
            ? engine.seed(image: image, seedMask: seedMask, warmup: warmup)
            : engine.step(image: image)
        let alphaBytes = alpha.map { UInt8(max(0, min(255, $0 * 255 + 0.5))) }
        output.write(Data(alphaBytes))
        frameIndex += 1
        if frameIndex == 1 || frameIndex % 24 == 0 {
            let elapsed = Date().timeIntervalSince(started)
            let fps = Double(frameIndex) / max(elapsed, 0.001)
            fputs("frame=\(frameIndex) speed=\(String(format: "%.2f", fps))fps\n", stderr)
        }
    }

    guard reader.status == .completed else {
        throw CLIError.message("reader failed: \(reader.error?.localizedDescription ?? "unknown")")
    }
    print("frames=\(frameIndex) width=\(model.workingW) height=\(model.workingH)")
    print(outputURL.path)
}

do {
    try run()
} catch {
    fputs("error: \(error)\n", stderr)
    exit(1)
}
