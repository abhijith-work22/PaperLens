import AppKit

let root = Bundle.main.bundleURL.deletingLastPathComponent().appendingPathComponent("paperlens")
let home = URL(string: "http://127.0.0.1:5173/")!
let logs = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Logs/PaperLens")
let paths = "/opt/homebrew/bin:/usr/local/bin:/Applications/Ollama.app/Contents/Resources:/usr/bin:/bin:/usr/sbin:/sbin"

final class Service {
    let name: String
    let directory: URL
    let executable: String
    let arguments: [String]
    let endpoint: URL
    let marker: String
    var child: Process?
    var failures = 0
    var nextStart = Date.distantPast
    var ready = false
    var problem = ""

    init(_ name: String, _ folder: String, _ file: String, _ args: [String], _ address: String, _ marker: String) {
        self.name = name
        directory = root.appendingPathComponent(folder)
        executable = file
        arguments = args
        endpoint = URL(string: "http://127.0.0.1:" + address)!
        self.marker = marker
    }

    // Called only on the main queue. A healthy service launched elsewhere is left alone.
    func update(_ code: Int, _ text: String) {
        ready = code == 200 && text.contains(marker)
        if ready {
            problem = ""
            if let process = child, !process.isRunning { child = nil }
            return
        }
        if child?.isRunning == true { return }
        if code != 0 {
            problem = "Another service answered on port \(endpoint.port!)."
            return
        }
        guard Date() >= nextStart else { return }
        let program = executable.hasPrefix("/") ? executable :
            paths.split(separator: ":").map { String($0) + "/" + executable }
                .first(where: { FileManager.default.isExecutableFile(atPath: $0) }) ?? executable
        nextStart = Date().addingTimeInterval(2)
        guard FileManager.default.isExecutableFile(atPath: program) else {
            problem = "Missing \(executable). See macOS setup in paperlens/README.md."
            return
        }
        do {
            let process = Process()
            process.executableURL = URL(fileURLWithPath: program)
            process.currentDirectoryURL = directory
            process.arguments = arguments
            var env = ProcessInfo.processInfo.environment
            env["PATH"] = paths
            process.environment = env
            process.standardInput = FileHandle.nullDevice
            try FileManager.default.createDirectory(at: logs, withIntermediateDirectories: true)
            let log = logs.appendingPathComponent(name + ".log")
            if !FileManager.default.fileExists(atPath: log.path) {
                FileManager.default.createFile(atPath: log.path, contents: nil, attributes: [.posixPermissions: 0o600])
            }
            let output = try FileHandle(forWritingTo: log)
            defer { try? output.close() }
            if try output.seekToEnd() > 5_000_000 { try output.truncate(atOffset: 0) }
            process.standardError = output
            process.standardOutput = output
            let started = Date()
            process.terminationHandler = { [weak self] finished in
                DispatchQueue.main.async {
                    guard let self = self, self.child === finished else { return }
                    self.child = nil
                    self.ready = false
                    self.failures = Date().timeIntervalSince(started) < 10 ? min(5, self.failures + 1) : 0
                    self.nextStart = Date().addingTimeInterval(min(30, pow(2, Double(self.failures))))
                    self.problem = "Restarting \(self.name)…"
                }
            }
            try process.run()
            child = process
            problem = ""
        } catch {
            problem = error.localizedDescription
        }
    }
}

final class PaperLens: NSObject, NSApplicationDelegate {
    let ollama = Service("Ollama", "", "ollama", ["serve"], "11434/api/tags", "\"models\"")
    let backend = Service("Backend", "backend", root.appendingPathComponent("backend/.venv312/bin/python").path,
                          ["-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000"],
                          "8000/api/v1/health", "\"ok\"")
    let frontend = Service("Frontend", "frontend", "node", ["node_modules/vite/bin/vite.js", "--host", "127.0.0.1", "--port", "5173", "--strictPort"],
                           "5173/", "PaperLens")
    lazy var services = [ollama, backend, frontend]
    let item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
    let status = NSMenuItem(title: "Starting PaperLens…", action: nil, keyEquivalent: "")
    var pending = true
    var deadline = Date().addingTimeInterval(45)
    var checking = false
    var checkingProxy = false
    var quitting = false
    var timer: Timer?
    var lastCheck = Date.distantPast

    func applicationDidFinishLaunching(_ notification: Notification) {
        item.button?.image = NSImage(systemSymbolName: "book.closed", accessibilityDescription: "PaperLens")
        item.button?.toolTip = "PaperLens"
        let menu = NSMenu()
        menu.addItem(status)
        menu.addItem(.separator())
        for (title, action) in [("Open PaperLens", #selector(show)), ("Show Logs", #selector(showLogs)), ("Quit PaperLens", #selector(quit))] {
            menu.addItem(withTitle: title, action: action, keyEquivalent: "").target = self
        }
        item.menu = menu
        timer = Timer.scheduledTimer(withTimeInterval: 1, repeats: true) { [weak self] _ in self?.check() }
        check()
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        show()
        return true
    }

    @objc func show() {
        pending = true
        deadline = Date().addingTimeInterval(45)
        check()
    }
    @objc func showLogs() { NSWorkspace.shared.open(logs) }
    @objc func quit() { NSApp.terminate(nil) }

    func probe(_ url: URL, _ done: @escaping (Int, String) -> Void) {
        let request = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 2)
        URLSession.shared.dataTask(with: request) { data, response, _ in
            let code = (response as? HTTPURLResponse)?.statusCode ?? 0
            let text = String(data: data ?? Data(), encoding: .utf8) ?? ""
            DispatchQueue.main.async { if !self.quitting { done(code, text) } }
        }.resume()
    }
    func check() {
        guard !checking, !checkingProxy, !quitting else { return }
        if !pending && services.allSatisfy({ $0.ready }) && Date().timeIntervalSince(lastCheck) < 15 { return }
        lastCheck = Date()
        checking = true
        var remaining = services.count
        for service in services {
            probe(service.endpoint) { code, text in
                service.update(code, text)
                remaining -= 1
                if remaining == 0 {
                    self.checking = false
                    self.finish()
                }
            }
        }
    }
    func finish() {
        let waiting = services.filter { !$0.ready }
        status.title = waiting.isEmpty ? "PaperLens is ready" : "Waiting for " + waiting.map { $0.name }.joined(separator: ", ")
        guard pending else { return }
        if Date() > deadline {
            pending = false
            let alert = NSAlert()
            alert.messageText = "PaperLens is still starting"
            alert.informativeText = waiting.map { $0.name + " " + $0.problem }.joined(separator: "\n") +
                "\nCheck Show Logs in the PaperLens book menu, then choose Open PaperLens."
            NSApp.activate(ignoringOtherApps: true)
            alert.runModal()
        } else if waiting.isEmpty {
            checkingProxy = true
            probe(home.appendingPathComponent("api/v1/health")) { code, body in
                self.checkingProxy = false
                if code == 200 && body.contains("\"ok\"") {
                    self.pending = false
                    NSWorkspace.shared.open(home)
                }
            }
        }
    }
    func applicationWillTerminate(_ notification: Notification) {
        quitting = true
        timer?.invalidate()
        for service in services.reversed() {
            if let process = service.child, process.isRunning { process.terminate() }
        }
    }
}

let app = NSApplication.shared
let delegate = PaperLens()
app.delegate = delegate
app.setActivationPolicy(.accessory)
app.run()
