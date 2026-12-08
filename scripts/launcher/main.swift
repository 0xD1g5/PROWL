// PROWL.app executable. Compiled by scripts/build_app.sh with
//   swiftc -O -swift-version 5 -target arm64-apple-macos14.0
//
// This program holds no logic beyond display (D-375): a Dock icon, menus, an
// open panel, alerts, an argv-array spawn of `prowl launch`, and Quit as SIGTERM
// to the one child this app started. Everything with logic lives in the tested
// Python. The only fixed texts here cover what Python cannot report (D-392
// exception): the drive is not mounted, the venv is missing, macOS privacy
// denial on exec, an incomplete bundle, the crash alert and the attached refusal.
// The browser is opened here, on the readiness-gated ready/attached events
// Python prints, because cli.py is shell-free (D-36).

import AppKit
import Darwin

enum StubTitle {
    static let volume = "The drive holding PROWL is not connected"
    static let venv = "PROWL's Python environment is missing"
    static let privacy = "macOS is blocking PROWL from its drive"
    static let bundle = "This copy of PROWL.app is incomplete"
    static let crashed = "PROWL's server stopped unexpectedly"
    static let attached = "PROWL is attached to a server it did not start"
}

// Mirror of backend/capture_text.py FORMAT_RANGES (same order, inclusive).
let formatRanges: [(UInt32, UInt32)] = [
    (0x00AD, 0x00AD),
    (0x0600, 0x0605),
    (0x061C, 0x061C),
    (0x06DD, 0x06DD),
    (0x070F, 0x070F),
    (0x0890, 0x0891),
    (0x08E2, 0x08E2),
    (0x180E, 0x180E),
    (0x200B, 0x200F),
    (0x2028, 0x202E),
    (0x2060, 0x2064),
    (0x2066, 0x206F),
    (0xD800, 0xDFFF),
    (0xFEFF, 0xFEFF),
    (0xFFF9, 0xFFFB),
    (0x110BD, 0x110BD),
    (0x110CD, 0x110CD),
    (0x13430, 0x1343F),
    (0x1BCA0, 0x1BCA3),
    (0x1D173, 0x1D17A),
    (0xE0001, 0xE0001),
    (0xE0020, 0xE007F),
]

func hexPad(_ v: UInt32, _ width: Int) -> String {
    let s = String(v, radix: 16)
    return String(repeating: "0", count: max(0, width - s.count)) + s
}

func escapeLine(_ s: String) -> String {
    var result = ""
    for u in s.unicodeScalars {
        let v = u.value
        if v == 0x5C {
            result += "\\\\"
        } else if v <= 0x1F || (v >= 0x7F && v <= 0x9F) {
            result += "\\x" + hexPad(v, 2)
        } else if formatRanges.contains(where: { v >= $0.0 && v <= $0.1 }) {
            if v <= 0xFFFF {
                result += "\\u" + hexPad(v, 4)
            } else {
                result += "\\U" + hexPad(v, 8)
            }
        } else {
            result.unicodeScalars.append(u)
        }
    }
    return String(result.prefix(300))
}

final class AppDelegate: NSObject, NSApplicationDelegate {
    var repo = ""
    var child: Process?
    var outPipe: Pipe?
    var errPipe: Pipe?
    var owned = false
    var attachedPid: Int32?
    var url: String?
    var dbPath: String?
    var quitting = false
    var handledExit = false
    var pendingDb: String?
    var pendingPort: Int?
    var restartPending = false
    var lastStderr = ""
    var stdoutBuffer = Data()

    var openItem = NSMenuItem()
    var dbItem = NSMenuItem()
    var urlItem = NSMenuItem()
    var attachedItem = NSMenuItem()

    var prowlPath: String { return repo + "/.venv/bin/prowl" }

    // MARK: launch

    func applicationDidFinishLaunching(_ notification: Notification) {
        buildMenus()
        guard let r = Bundle.main.infoDictionary?["PROWLRepo"] as? String, !r.isEmpty else {
            fatal(StubTitle.bundle, "PROWL.app does not know where its checkout is. Run `make app` in the PROWL checkout to rebuild it.")
            return
        }
        repo = r
        if !preflight() { return }
        spawn()
    }

    func buildMenus() {
        let main = NSMenu()

        let appItem = NSMenuItem()
        let appMenu = NSMenu(title: "PROWL")
        appMenu.addItem(withTitle: "About PROWL", action: #selector(NSApplication.orderFrontStandardAboutPanel(_:)), keyEquivalent: "")
        appMenu.addItem(NSMenuItem.separator())
        appMenu.addItem(withTitle: "Quit PROWL", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        appItem.submenu = appMenu
        main.addItem(appItem)

        let fileItem = NSMenuItem()
        let fileMenu = NSMenu(title: "File")
        fileMenu.autoenablesItems = false
        openItem = NSMenuItem(title: "Open PROWL in Browser", action: #selector(openFromMenu), keyEquivalent: "o")
        openItem.target = self
        openItem.isEnabled = false
        fileMenu.addItem(openItem)
        let chooseItem = NSMenuItem(title: "Choose Database…", action: #selector(chooseFromMenu), keyEquivalent: "")
        chooseItem.target = self
        fileMenu.addItem(chooseItem)
        let logsItem = NSMenuItem(title: "Show Logs", action: #selector(logsFromMenu), keyEquivalent: "")
        logsItem.target = self
        fileMenu.addItem(logsItem)
        fileMenu.addItem(NSMenuItem.separator())
        dbItem = NSMenuItem(title: "Database:", action: nil, keyEquivalent: "")
        dbItem.isEnabled = false
        urlItem = NSMenuItem(title: "URL:", action: nil, keyEquivalent: "")
        urlItem.isEnabled = false
        attachedItem = NSMenuItem(title: "", action: nil, keyEquivalent: "")
        attachedItem.isEnabled = false
        attachedItem.isHidden = true
        fileMenu.addItem(dbItem)
        fileMenu.addItem(urlItem)
        fileMenu.addItem(attachedItem)
        fileItem.submenu = fileMenu
        main.addItem(fileItem)

        let editItem = NSMenuItem()
        let editMenu = NSMenu(title: "Edit")
        editMenu.addItem(withTitle: "Cut", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        editMenu.addItem(withTitle: "Copy", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        editMenu.addItem(withTitle: "Paste", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        editMenu.addItem(withTitle: "Select All", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        editItem.submenu = editMenu
        main.addItem(editItem)

        NSApp.mainMenu = main
    }

    @objc func openFromMenu() { openBrowser() }
    @objc func chooseFromMenu() { chooseDatabase(fromDialog: false) }
    @objc func logsFromMenu() { showLogs() }

    // MARK: alerts

    func runAlert(_ title: String, _ body: String, _ buttons: [String]) -> Int {
        let alert = NSAlert()
        alert.messageText = title
        alert.informativeText = body
        for b in buttons { alert.addButton(withTitle: b) }
        NSApp.activate(ignoringOtherApps: true)
        let raw = alert.runModal().rawValue
        return Int(raw) - Int(NSApplication.ModalResponse.alertFirstButtonReturn.rawValue)
    }

    // A fixed alert with Show Logs and Quit, then quit.
    func fatal(_ title: String, _ body: String) {
        let i = runAlert(title, body, ["Show Logs", "Quit"])
        if i == 0 { showLogs() }
        NSApp.terminate(nil)
    }

    func preflight() -> Bool {
        let fm = FileManager.default
        if !fm.fileExists(atPath: repo) {
            let parts = repo.split(separator: "/")
            if repo.hasPrefix("/Volumes/") && parts.count >= 2 {
                let root = "/" + parts[0] + "/" + parts[1]
                if !fm.fileExists(atPath: root) {
                    fatal(StubTitle.volume, "The volume \(parts[1]) is not mounted. Connect the drive and open PROWL again.")
                    return false
                }
            }
            fatal(StubTitle.bundle, "The PROWL checkout this app points to is missing. Run `make app` in the PROWL checkout to rebuild it.")
            return false
        }
        var st = stat()
        if stat(prowlPath, &st) != 0 {
            let code = errno
            if code == EPERM {
                fatal(StubTitle.privacy, "macOS denied access to \(prowlPath). Open System Settings > Privacy & Security > Files and Folders and allow PROWL to access the volume, or grant Full Disk Access.")
            } else {
                fatal(StubTitle.venv, "The PROWL command was not found. Run `make setup` in the PROWL checkout directory.")
            }
            return false
        }
        if access(prowlPath, X_OK) != 0 {
            fatal(StubTitle.venv, "The PROWL command cannot be run. Run `make setup` in the PROWL checkout directory.")
            return false
        }
        return true
    }

    // MARK: child process

    func spawn() {
        // WR-05: never replace a live child. A second spawn request (a dialog
        // button while a restart is already under way, or a picker that returned
        // during a modal) stops the running child and lets its terminationHandler
        // respawn with the pending db/port, so no orphaned server is left behind.
        if let c = child, c.isRunning {
            restartPending = true
            c.terminate()
            return
        }
        restartPending = false
        owned = false
        url = nil
        handledExit = false
        lastStderr = ""
        stdoutBuffer = Data()
        outPipe?.fileHandleForReading.readabilityHandler = nil
        errPipe?.fileHandleForReading.readabilityHandler = nil

        let p = Process()
        p.executableURL = URL(fileURLWithPath: prowlPath)
        var args = ["launch", "--static-dir", repo + "/frontend/dist", "--capture-root", repo + "/captures"]
        if let db = pendingDb { args += ["--db", db] }
        if let port = pendingPort { args += ["--port", String(port)] }
        p.arguments = args
        p.currentDirectoryURL = URL(fileURLWithPath: repo)

        let o = Pipe()
        let e = Pipe()
        p.standardOutput = o
        p.standardError = e
        o.fileHandleForReading.readabilityHandler = { [weak self] h in
            let data = h.availableData
            if data.isEmpty { h.readabilityHandler = nil; return }
            DispatchQueue.main.async { self?.consumeStdout(data) }
        }
        e.fileHandleForReading.readabilityHandler = { [weak self] h in
            let data = h.availableData
            if data.isEmpty { h.readabilityHandler = nil; return }
            DispatchQueue.main.async { self?.consumeStderr(data) }
        }
        p.terminationHandler = { [weak self] proc in
            DispatchQueue.main.async {
                guard let self = self else { return }
                guard proc === self.child else { return }
                self.outPipe?.fileHandleForReading.readabilityHandler = nil
                self.errPipe?.fileHandleForReading.readabilityHandler = nil
                if let ep = self.errPipe { self.consumeStderr(ep.fileHandleForReading.readDataToEndOfFile()) }
                if let op = self.outPipe { self.consumeStdout(op.fileHandleForReading.readDataToEndOfFile()) }
                guard proc === self.child else { return }
                self.child = nil
                if self.quitting {
                    NSApp.reply(toApplicationShouldTerminate: true)
                } else if self.restartPending {
                    self.restartPending = false
                    self.spawn()
                } else if self.handledExit {
                    return
                } else {
                    let body = self.lastStderr.isEmpty ? "(no output; see Show Logs)" : self.lastStderr
                    self.fatal(StubTitle.crashed, body)
                }
            }
        }

        do {
            try p.run()
        } catch {
            let ns = error as NSError
            var eperm = ns.domain == NSPOSIXErrorDomain && ns.code == Int(EPERM)
            if let under = ns.userInfo[NSUnderlyingErrorKey] as? NSError {
                if under.domain == NSPOSIXErrorDomain && under.code == Int(EPERM) { eperm = true }
            }
            if eperm {
                fatal(StubTitle.privacy, "macOS denied access to \(prowlPath). Open System Settings > Privacy & Security > Files and Folders and allow PROWL to access the volume, or grant Full Disk Access.")
            } else {
                fatal(StubTitle.venv, "The PROWL command could not be started. Run `make setup` in the PROWL checkout directory.")
            }
            return
        }
        child = p
        outPipe = o
        errPipe = e
    }

    func consumeStdout(_ data: Data) {
        stdoutBuffer.append(data)
        while let idx = stdoutBuffer.firstIndex(of: 10) {
            let line = stdoutBuffer.subdata(in: stdoutBuffer.startIndex..<idx)
            stdoutBuffer.removeSubrange(stdoutBuffer.startIndex...idx)
            if line.isEmpty { continue }
            if let obj = try? JSONSerialization.jsonObject(with: line),
               let ev = obj as? [String: Any] {
                handle(ev)
            }
        }
    }

    func consumeStderr(_ data: Data) {
        let text = String(decoding: data, as: UTF8.self)
        for piece in text.split(whereSeparator: { $0 == "\n" || $0 == "\r" }) {
            let trimmed = piece.trimmingCharacters(in: .whitespaces)
            if !trimmed.isEmpty { lastStderr = escapeLine(trimmed) }
        }
    }

    // MARK: events

    func handle(_ ev: [String: Any]) {
        guard let kind = ev["event"] as? String else { return }
        switch kind {
        case "ready":
            pendingDb = nil
            pendingPort = nil
            owned = true
            attachedPid = nil
            applyInfo(ev)
            attachedItem.isHidden = true
            openBrowser()
        case "attached":
            pendingDb = nil
            pendingPort = nil
            owned = false
            if let pid = ev["pid"] as? Int { attachedPid = Int32(pid) }
            applyInfo(ev)
            attachedItem.title = "Server started elsewhere (pid \(attachedPid ?? 0)): Quit leaves it running"
            attachedItem.isHidden = false
            handledExit = true
            openBrowser()
        case "dialog":
            if quitting { return }
            showDialog(ev)
        default:
            return
        }
    }

    func applyInfo(_ ev: [String: Any]) {
        url = ev["url"] as? String
        dbPath = ev["db"] as? String
        dbItem.title = "Database: " + escapeLine(dbPath ?? "")
        urlItem.title = "URL: " + escapeLine(url ?? "")
        openItem.isEnabled = url != nil
    }

    func showDialog(_ ev: [String: Any]) {
        handledExit = true
        let title = ev["title"] as? String ?? ""
        let body = ev["body"] as? String ?? ""
        let buttons = ev["buttons"] as? [String] ?? []
        let actions = ev["actions"] as? [String] ?? []
        let suggested = ev["suggested_port"] as? Int
        while true {
            let alert = NSAlert()
            alert.messageText = title
            alert.informativeText = body
            for b in buttons { alert.addButton(withTitle: b) }
            var field: NSTextField?
            if actions.contains("use_port") {
                let f = NSTextField(frame: NSRect(x: 0, y: 0, width: 220, height: 24))
                f.stringValue = suggested.map { String($0) } ?? ""
                alert.accessoryView = f
                field = f
            }
            NSApp.activate(ignoringOtherApps: true)
            let raw = alert.runModal().rawValue
            let idx = Int(raw) - Int(NSApplication.ModalResponse.alertFirstButtonReturn.rawValue)
            guard idx >= 0 && idx < actions.count else {
                NSApp.terminate(nil)
                return
            }
            switch actions[idx] {
            case "choose_db":
                chooseDatabase(fromDialog: true)
                return
            case "use_port":
                let text = (field?.stringValue ?? "").trimmingCharacters(in: .whitespaces)
                if let n = Int(text), n >= 1024 && n <= 65535 {
                    pendingPort = n
                    spawn()
                    return
                }
                continue
            case "show_logs":
                showLogs()
                NSApp.terminate(nil)
                return
            case "quit":
                NSApp.terminate(nil)
                return
            default:
                NSApp.terminate(nil)
                return
            }
        }
    }

    func chooseDatabase(fromDialog: Bool) {
        if let pid = attachedPid {
            // WR-06: refuse only while that server is still alive (EPERM means it
            // exists but belongs to another user). Once it is gone, leave attached
            // mode so the picker can start a server this app owns.
            if kill(pid, 0) == 0 || errno == EPERM {
                _ = runAlert(StubTitle.attached, "PROWL did not start the server on this port (pid \(pid)), so it cannot switch its database. Quit that server first (for example Ctrl-C in the terminal running prowl serve), then choose again.", ["OK"])
                return
            }
            attachedPid = nil
            attachedItem.isHidden = true
            url = nil
            openItem.isEnabled = false
        }
        let panel = NSOpenPanel()
        panel.canChooseFiles = true
        panel.canChooseDirectories = false
        panel.allowsMultipleSelection = false
        NSApp.activate(ignoringOtherApps: true)
        guard panel.runModal() == .OK, let picked = panel.url else {
            if fromDialog { NSApp.terminate(nil) }
            return
        }
        pendingDb = picked.path
        if let c = child, c.isRunning {
            restartPending = true
            c.terminate()
        } else {
            spawn()
        }
    }

    // MARK: helpers

    func openBrowser() {
        guard let u = url, u.hasPrefix("http://127.0.0.1:"), let target = URL(string: u) else { return }
        NSWorkspace.shared.open(target)
    }

    func showLogs() {
        let dir = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Logs/PROWL")
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        NSWorkspace.shared.open(dir)
    }

    // MARK: quit and reopen

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        if let c = child, c.isRunning {
            quitting = true
            let pid = c.processIdentifier
            c.terminate()
            DispatchQueue.main.asyncAfter(deadline: .now() + 10) { [weak self] in
                guard let self = self else { return }
                if self.child != nil && self.child?.processIdentifier == pid {
                    kill(pid, SIGKILL)
                }
            }
            return .terminateLater
        }
        return .terminateNow
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        openBrowser()
        return false
    }
}

let app = NSApplication.shared
app.setActivationPolicy(.regular)
let delegate = AppDelegate()
app.delegate = delegate
app.run()
