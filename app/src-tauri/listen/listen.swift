// His words, made on this Mac. The app (src/listen.rs) starts this helper, reads its lines, and ends it by closing its input, so it dies with the app too.
//
//     listen --locale ru-RU                       hears the microphone until its input closes
//     listen --locale ru-RU --file words.aiff     hears a sound file to its end, by the same road: it is proven with no voice in the room
//
// Each change is one JSON line: {"final": what is settled since the line before, "partial": all that is half heard now, which the next line
// replaces}, {"state": "fetching" or "listening"}, {"error": why}. SpeechAnalyzer with DictationTranscriber works on the device alone. One thing
// ever comes in: Apple's own file for a language this Mac has not heard yet, once. No sound is kept, and nothing of his goes out.
import AVFoundation
import Speech

func say(_ line: [String: String]) {
    if let text = try? JSONEncoder().encode(line) { FileHandle.standardOutput.write(text + Data("\n".utf8)) }
}
func fail(_ why: String) -> Never { say(["error": why]); exit(1) }
func option(_ name: String) -> String? {
    let all = CommandLine.arguments
    return all.firstIndex(of: name).flatMap { $0 + 1 < all.count ? all[$0 + 1] : nil }
}

/// Any sound, in the form the analyzer takes: it converts none itself.
@available(macOS 26, *)
final class Pour: @unchecked Sendable {
    let form: AVAudioFormat, into: AsyncStream<AnalyzerInput>.Continuation
    var turn: AVAudioConverter?
    init(_ form: AVAudioFormat, _ into: AsyncStream<AnalyzerInput>.Continuation) { (self.form, self.into) = (form, into) }
    func add(_ sound: AVAudioPCMBuffer) {
        if turn?.inputFormat != sound.format { turn = AVAudioConverter(from: sound.format, to: form) }
        let room = AVAudioFrameCount(Double(sound.frameLength) * form.sampleRate / sound.format.sampleRate) + 64
        guard let turn, let out = AVAudioPCMBuffer(pcmFormat: form, frameCapacity: room) else { return }
        nonisolated(unsafe) var next: AVAudioPCMBuffer? = sound  // given once; the converter keeps its place between two sounds
        var why: NSError?
        turn.convert(to: out, error: &why) { _, status in
            defer { next = nil }
            status.pointee = next == nil ? .noDataNow : .haveData
            return next
        }
        if out.frameLength > 0 { into.yield(AnalyzerInput(buffer: out)) }
    }
    func end() {  // a second of silence, then no more: he stops right after his last word, and without it that word is lost
        if let still = AVAudioPCMBuffer(pcmFormat: form, frameCapacity: AVAudioFrameCount(form.sampleRate)) {
            still.frameLength = still.frameCapacity
            for part in UnsafeMutableAudioBufferListPointer(still.mutableAudioBufferList) { if let at = part.mData { memset(at, 0, Int(part.mDataByteSize)) } }
            into.yield(AnalyzerInput(buffer: still))
        }
        into.finish()
    }
}

@MainActor enum Input { static var closed: () -> Void = { exit(0) } }  // what its closing does; nothing listens yet

@available(macOS 26, *) @MainActor
func hear(_ asked: Locale, _ file: String?) async throws {
    guard let locale = await DictationTranscriber.supportedLocale(equivalentTo: asked) else { fail("language") }
    if file == nil, await !AVCaptureDevice.requestAccess(for: .audio) { fail("denied") }
    if file == nil, AVCaptureDevice.default(for: .audio) == nil { fail("microphone") }
    let ear = DictationTranscriber(locale: locale, preset: .progressiveLongDictation)
    do {
        if let missing = try await AssetInventory.assetInstallationRequest(supporting: [ear]) {
            say(["state": "fetching"]); try await missing.downloadAndInstall()
        }
    } catch { fail("fetch") }
    guard let form = await SpeechAnalyzer.bestAvailableAudioFormat(compatibleWith: [ear]) else { fail("language") }
    let (sounds, into) = AsyncStream<AnalyzerInput>.makeStream(), pour = Pour(form, into), engine = AVAudioEngine()
    if let file {
        let tape = try AVAudioFile(forReading: URL(fileURLWithPath: file))
        while tape.framePosition < tape.length, let some = AVAudioPCMBuffer(pcmFormat: tape.processingFormat, frameCapacity: 8192) {
            try tape.read(into: some); pour.add(some)
        }
        pour.end()
    } else {
        engine.inputNode.installTap(onBus: 0, bufferSize: 4096, format: nil) { @Sendable sound, _ in pour.add(sound) }
        do { try engine.start() } catch { fail("microphone") }
        Input.closed = {  // the microphone is let go at once, the last words are still written; stuck, it goes all the same
            engine.stop(); pour.end()
            DispatchQueue.main.asyncAfter(deadline: .now() + 5) { exit(0) }
        }
    }
    say(["state": "listening"])
    let analyzer = SpeechAnalyzer(modules: [ear])
    let work = Task {
        if let last = try await analyzer.analyzeSequence(sounds) { try await analyzer.finalizeAndFinish(through: last) }
        else { await analyzer.cancelAndFinishNow() }
    }
    var half: [(at: CMTimeRange, words: String)] = []  // not settled yet, by its place in the sound: each phrase is heard anew until it is
    for try await one in ear.results {
        let words = String(one.text.characters).trimmingCharacters(in: .whitespacesAndNewlines)
        half.removeAll { $0.at.start < one.range.end && (one.isFinal || $0.at.end > one.range.start) }
        if !one.isFinal { half.append((one.range, words)) }
        say(["final": one.isFinal ? words : "", "partial": half.map(\.words).joined(separator: " ")])
    }
    try await work.value
}

let file = option("--file")
if file == nil { Thread.detachNewThread { while readLine() != nil {}; DispatchQueue.main.async { Input.closed() } } }
if #available(macOS 26, *) {
    Task { @MainActor in
        do { try await hear(Locale(identifier: option("--locale") ?? "en-US"), file) } catch { fail(error.localizedDescription) }
        exit(0)
    }
} else { fail("old") }
dispatchMain()
