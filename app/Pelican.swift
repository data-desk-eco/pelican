import SwiftUI
import AppKit
import UniformTypeIdentifiers

struct Preview: Decodable {
    let kind: String
    let points: [[Double]]
    let done: Bool
    let jpeg: Data
}

@MainActor final class Runner: ObservableObject {
    @Published var server: Process?
    @Published var job: Process?
    @Published var status = ""
    @Published var activity = "Checking Sushi…"
    @Published var model = ""
    @Published var active = false
    @Published var connected = false
    let endpoint = ProcessInfo.processInfo.environment["PELICAN_URL"] ?? "http://127.0.0.1:9964"

    init() {
        Task { [weak self] in
            var tick = 0
            while !Task.isCancelled {
                await self?.poll(refreshModel: tick % 5 == 0)
                tick += 1
                try? await Task.sleep(for: .seconds(1))
            }
        }
    }

    func fetch(_ route: String) async throws -> [String:Any] {
        guard let url = URL(string: endpoint + route) else { throw URLError(.badURL) }
        let request = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 2)
        let (data, _) = try await URLSession.shared.data(for: request)
        guard let json = try JSONSerialization.jsonObject(with: data) as? [String:Any] else {
            throw URLError(.cannotParseResponse)
        }
        return json
    }

    func poll(refreshModel: Bool) async {
        if refreshModel || !connected {
            do {
                let models = try await fetch("/v1/models")["data"] as? [[String:Any]] ?? []
                let loaded = models.first { $0["loaded"] as? Bool == true } ?? models.first
                model = loaded?["id"] as? String ?? ""
                connected = true
            } catch {
                connected = false
                active = false
                model = ""
                activity = server == nil ? "Server offline" : "Starting Sushi…"
                return
            }
        }
        guard let gauges = try? await fetch("/metrics.json")["gauges"] as? [String:Any],
              let count = gauges["requests_running"] as? Int else {
            active = false
            activity = "Activity unavailable"
            return
        }
        let waiting = gauges["requests_waiting"] as? Int ?? 0
        active = count + waiting > 0
        let phase = (gauges["requests_prefilling"] as? Int ?? 0) > 0 ? "Reading input" : "Generating"
        activity = count > 0 ? "\(phase) · \(count) active" : "Idle"
        if waiting > 0 { activity += " · \(waiting) queued" }
    }

    @Published var image: NSImage?
    @Published var frame: Preview?
    let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    let preview = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(".cache/pelican/live.json")
    var log: URL { root.appendingPathComponent("pelican.log") }
    var last = Date.distantPast
    func update() {
        guard let date = try? preview.resourceValues(forKeys: [.contentModificationDateKey]).contentModificationDate,
              date > last, let data = try? Data(contentsOf: preview),
              let f = try? JSONDecoder().decode(Preview.self, from: data),
              let im = NSImage(data: f.jpeg) else { return }
        frame = f
        image = im
        last = date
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
            if serverMode { server = p; status = "" }
            else { job = p; status = "Drawing " + input.lastPathComponent }
        } catch { status = error.localizedDescription }
    }
}

@main struct Pelican: App {
    @StateObject var runner = Runner()
    let icons = [0.35, 1].map { a in
        let src = NSImage(contentsOf:
            Bundle.main.url(forResource:"Menu", withExtension:"png")!)!
        let im = NSImage(size:NSSize(width:18,height:18), flipped:false) {
            src.draw(in:$0, from:.zero, operation:.sourceOver, fraction:a)
            return true
        }
        im.isTemplate = true
        return im
    }
    var body: some Scene {
        MenuBarExtra {
            VStack(alignment:.leading, spacing:12) {
                HStack(spacing:5) {
                    Image(nsImage:NSImage(contentsOf:Bundle.main.url(forResource:"PelicanMono",withExtension:"png")!)!).resizable().frame(width:32,height:32)
                    Text("PELICAN").font(.system(size:17,weight:.bold).italic()).kerning(-0.5)
                    Spacer()
                    Text(runner.activity).font(.callout.monospacedDigit())
                }
                if !runner.model.isEmpty {
                    Text(runner.model).font(.caption).lineLimit(1).truncationMode(.middle).help(runner.model)
                }
                ZStack {
                    Color.black
                    if let im = runner.image, let f = runner.frame {
                        Image(nsImage:im).resizable()
                        Canvas { ctx,size in
                            var line = Path()
                            for (i,v) in f.points.enumerated() where v.count == 2 {
                                let pt = CGPoint(x:v[0]*size.width/1000,y:v[1]*size.height/1000)
                                if i==0 { line.move(to:pt) } else { line.addLine(to:pt) }
                            }
                            if f.done { line.closeSubpath() }
                            ctx.stroke(line,with:.color(.black.opacity(0.6)),lineWidth:4)
                            ctx.stroke(line,with:.color(.cyan),lineWidth:2)
                        }
                    } else { Image(nsImage:NSApp.applicationIconImage).resizable().frame(width:120,height:120) }
                }.frame(width:320,height:320).clipShape(RoundedRectangle(cornerRadius:12))
                if let f = runner.frame {
                    let live = runner.active && !f.done && runner.last.timeIntervalSinceNow > -10
                    Text((live ? "Drawing · " : "Last preview · ") + f.kind.replacingOccurrences(of:"_",with:" ")).font(.callout)
                }
                if !runner.status.isEmpty { Text(runner.status).font(.callout) }
                HStack {
                    Button(runner.job == nil ? "Run CSV…" : "Stop job") {
                        if let job = runner.job { job.terminate() } else { runner.choose(serverMode:false) }
                    }
                    Spacer()
                    Button(runner.server == nil ? (runner.connected ? "External server" : "Start server…") : "Stop server") {
                        if let server = runner.server { server.terminate() } else { runner.choose(serverMode:true) }
                    }.disabled(runner.job != nil || runner.active || (runner.connected && runner.server == nil))
                }
                Divider()
                HStack {
                    Button("Log") { NSWorkspace.shared.open(runner.log) }.disabled(!FileManager.default.fileExists(atPath: runner.log.path))
                    Spacer()
                    Button("Quit") { NSApp.terminate(nil) }.disabled(runner.job != nil || runner.server != nil)
                }.buttonStyle(.link)
            }.padding(16).frame(width:352).task {
                while !Task.isCancelled { runner.update(); try? await Task.sleep(for:.milliseconds(180)) }
            }
        } label: { Image(nsImage:icons[runner.active ? 1 : 0]) }.menuBarExtraStyle(.window)
    }
}
