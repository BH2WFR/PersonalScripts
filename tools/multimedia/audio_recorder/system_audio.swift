import AudioToolbox
import CoreMedia
import Foundation
import ScreenCaptureKit

func fail(_ message: String) -> Never {
    FileHandle.standardError.write(Data((message + "\n").utf8))
    exit(1)
}

@available(macOS 13.0, *)
final class SystemAudio: NSObject, SCStreamDelegate, SCStreamOutput {
    private var stream: SCStream?

    func start() async throws {
        let content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: true)
        guard let display = content.displays.first else { fail("No display available for system audio.") }
        let filter = SCContentFilter(display: display, excludingWindows: [])
        let config = SCStreamConfiguration()
        config.capturesAudio = true
        config.sampleRate = 48000
        config.channelCount = 2
        config.width = 2
        config.height = 2
        let session = SCStream(filter: filter, configuration: config, delegate: self)
        try session.addStreamOutput(self, type: .audio, sampleHandlerQueue: DispatchQueue(label: "audio.capture"))
        stream = session
        try await session.startCapture()
    }

    func stream(_ stream: SCStream, didStopWithError error: Error) {
        fail(error.localizedDescription)
    }

    func stream(_ stream: SCStream, didOutputSampleBuffer buffer: CMSampleBuffer, of type: SCStreamOutputType) {
        guard type == .audio, buffer.isValid, buffer.numSamples > 0 else { return }
        guard let format = buffer.formatDescription?.audioStreamBasicDescription,
              format.mChannelsPerFrame == 2, format.mSampleRate == 48000,
              format.mBitsPerChannel == 32, format.mFormatFlags & kAudioFormatFlagIsFloat != 0
        else { fail("Unexpected system audio format.") }
        do {
            try buffer.withAudioBufferList { buffers, _ in
                let frames = buffer.numSamples
                if buffers.count == 1, let bytes = buffers[0].mData,
                   buffers[0].mDataByteSize >= frames * 8 {
                    try FileHandle.standardOutput.write(contentsOf: Data(bytes: bytes, count: frames * 8))
                } else if buffers.count == 2, let l = buffers[0].mData, let r = buffers[1].mData,
                          buffers[0].mDataByteSize >= frames * 4, buffers[1].mDataByteSize >= frames * 4 {
                    let left = l.assumingMemoryBound(to: Float.self)
                    let right = r.assumingMemoryBound(to: Float.self)
                    var stereo = [Float](repeating: 0, count: frames * 2)
                    for i in 0..<frames {
                        stereo[2 * i] = left[i]
                        stereo[2 * i + 1] = right[i]
                    }
                    try stereo.withUnsafeBytes { try FileHandle.standardOutput.write(contentsOf: Data($0)) }
                } else { fail("Incomplete system audio buffer.") }
            }
        } catch { fail(error.localizedDescription) }
    }
}

if #available(macOS 13.0, *) {
    let capture = SystemAudio()
    Task {
        do { try await capture.start() }
        catch { fail("System audio requires Screen Recording access. " + error.localizedDescription) }
    }
    withExtendedLifetime(capture) { RunLoop.main.run() }
} else { fail("System audio requires macOS 13 or later.") }
