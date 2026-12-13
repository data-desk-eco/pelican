import SwiftUI
import AppKit
import UniformTypeIdentifiers

struct Preview: Decodable {
    let kind: String
    let points: [[Double]]
    let done: Bool
}

@MainActor final class Runner: ObservableObject {
    @Published var server: Process?
    @Published var job: Process?
    @Published var status = "Choose a model pack or use a running server."
    @Published var image: NSImage?
    @Published var frame: Preview?
    let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    var preview: URL { root.appendingPathComponent("live") }
    var log: URL { root.appendingPathComponent("pelican.log") }
    var last: Data?
    func update() {
        guard let data = try? Data(contentsOf: preview.appendingPathExtension("json")), data != last,
              let f = try? JSONDecoder().decode(Preview.self, from: data),
              let bytes = try? Data(contentsOf: preview.appendingPathExtension("jpg")) else { return }
        frame = f
        image = NSImage(data: bytes)
        last = data
    }
    func choose(serverMode: Bool) {
        NSApp.activate(ignoringOtherApps: true)
        let pick = NSOpenPanel()
        pick.canChooseDirectories = serverMode
        pick.canChooseFiles = !serverMode
        if !serverMode { pick.allowedContentTypes = [.commaSeparatedText] }
        guard pick.runModal() == .OK, let input = pick.url else { return }
        var args = ["serve", input.path]
        if !serverMode {
            let save = NSSavePanel()
            save.nameFieldStringValue = "pelican.parquet"
            guard save.runModal() == .OK, let target = save.url else { return }
            args = ["batch", input.path, target.path]
        }
        let p = Process()
        p.executableURL = Bundle.main.executableURL!.deletingLastPathComponent().appendingPathComponent("pelican-cli")
        p.arguments = args
        var env = ProcessInfo.processInfo.environment
        env["PATH"] = NSHomeDirectory() + "/.local/bin:/opt/homebrew/bin:/usr/local/bin:" + (env["PATH"] ?? "/usr/bin:/bin")
        env["PELICAN_PREVIEW"] = preview.path
        p.environment = env
        do {
            try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
            if !FileManager.default.fileExists(atPath: log.path) { FileManager.default.createFile(atPath: log.path, contents: nil) }
            let handle = try FileHandle(forWritingTo: log)
            try handle.seekToEnd()
            p.standardOutput = handle
            p.standardError = handle
            p.terminationHandler = { proc in
                Task { @MainActor in
                    if serverMode { self.server = nil } else { self.job = nil }
                    self.status = proc.terminationStatus == 0 ? "Finished" : "Stopped. See log for details."
                }
            }
            try p.run()
            if serverMode { server = p; status = "Starting Sushi on port 9964. Check the log for readiness." }
            else { job = p; status = "Drawing " + input.lastPathComponent }
        } catch { status = error.localizedDescription }
    }
}

@main struct Pelican: App {
    @StateObject var runner = Runner()
    let icon: NSImage = {
        let im = NSImage(contentsOf: Bundle.main.url(forResource:"Menu", withExtension:"png")!)!
        im.size = NSSize(width:18,height:18)
        im.isTemplate = true
        return im
    }()
    var body: some Scene {
        MenuBarExtra {
            VStack(alignment:.leading, spacing:12) {
                HStack(spacing:5) {
                    Image(nsImage:NSImage(contentsOf:Bundle.main.url(forResource:"PelicanMono",withExtension:"png")!)!).resizable().frame(width:32,height:32)
                    Text("PELICAN").font(.system(size:17,weight:.bold).italic()).kerning(-0.5)
                    Spacer()
                    Text(runner.frame?.kind.replacingOccurrences(of:"_",with:" ") ?? "Qwen4-35B-A3B")
                }
                ZStack {
                    Color.black
                    if let im = runner.image, let f = runner.frame {
                        Image(nsImage:im).resizable()
                        Canvas { ctx,size in
                            var line = Path()
                            for (i,v) in f.points.enumerated() {
                                let pt = CGPoint(x:v[0]*size.width/1000,y:v[1]*size.height/1000)
                                if i==0 { line.move(to:pt) } else { line.addLine(to:pt) }
                            }
                            if f.done { line.closeSubpath() }
                            ctx.stroke(line,with:.color(.black.opacity(0.6)),lineWidth:4)
                            ctx.stroke(line,with:.color(.cyan),lineWidth:2)
                        }
                    } else { Image(nsImage:NSApp.applicationIconImage).resizable().frame(width:120,height:120) }
                }.frame(width:320,height:320).clipShape(RoundedRectangle(cornerRadius:12))
                Text(runner.status).font(.callout)
                HStack {
                    Button(runner.job == nil ? "Run CSV…" : "Stop job") {
                        if let job = runner.job { job.terminate() } else { runner.choose(serverMode:false) }
                    }
                    Spacer()
                    Button(runner.server == nil ? "Start server…" : "Stop server") {
                        if let server = runner.server { server.terminate() } else { runner.choose(serverMode:true) }
                    }.disabled(runner.job != nil)
                }
                Divider()
                HStack {
                    Button("Log") { NSWorkspace.shared.open(runner.log) }
                    Spacer()
                    Button("Quit") { NSApp.terminate(nil) }.disabled(runner.job != nil || runner.server != nil)
                }.buttonStyle(.link)
            }.padding(16).frame(width:352).task {
                while !Task.isCancelled { runner.update(); try? await Task.sleep(for:.milliseconds(180)) }
            }
        } label: { Image(nsImage:icon) }.menuBarExtraStyle(.window)
    }
}
