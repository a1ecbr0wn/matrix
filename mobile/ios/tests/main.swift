// Uses the library from Swift against the stand-in board whose URL is the only argument. Exits with 1 at the first
// thing that is not as expected.

import Foundation

/// Print `message` as passed when `condition` holds, or as failed and stop the program.
func check(_ condition: Bool, _ message: String) {
    if !condition {
        print("FAILED: \(message)")
        exit(1)
    }
    print("ok: \(message)")
}

/// The error of type `E` that `body` throws, or nil when it throws none. Any other error is thrown on.
func caught<E: Error, T>(_ type: E.Type, _ body: () throws -> T) throws -> E? {
    do {
        _ = try body()
        return nil
    } catch let error as E {
        return error
    }
}

let url = CommandLine.arguments[1]
let refused = try caught(BoardError.self) { try BoardClient.connect(url: url, token: "wrong") }
check(refused == .Unauthorized, "a wrong token is a typed error")

let board = try BoardClient.connect(url: url, token: "stub-token-0123456789")
check(try board.status().currentApp == "london", "the status is read")
let pasted = try BoardClient.connect(url: " \(url) ", token: "stub-token-0123456789\n")
check(try pasted.status().currentApp == "london", "space around a pasted URL and token is ignored")

let draft = try board.loadDraft()
check(try draft.get(path: "control_api.token") == "\"<hidden>\"", "secrets are masked")
let missing = try caught(BoardError.self) { try draft.get(path: "display.brightness") }
check(missing == .Path(problem: .noKey(key: "display", at: "")), "a path error says where")
let notJson = try caught(BoardError.self) { try draft.set(path: "hostname", json: "x") }
check(notJson == .NotJson(line: 1, column: 1), "text that is not JSON is a typed error")
let noText = try caught(BoardError.self) { try draft.set(path: "hostname", json: "") }
check(noText == .NotJson(line: 1, column: 0), "empty text is not JSON")

try draft.addApp(kind: "no-such-type", name: "new", options: "{}")
let problems = try board.checkDraft(draft: draft)
check(problems == [ApiError(path: "app.london.type", message: "unknown app type")], "problems have paths")
try draft.removeApp(position: 1)

try draft.addApp(kind: "date", name: "today", options: "{}")
try draft.moveApp(from: 1, to: 0)
check(try draft.apps().map(\.name) == ["today", "london"], "apps are added and moved")
check(try board.saveDraft(draft: draft, cancel: CancelToken()) == "ok", "a draft is saved")
check(try board.loadDraft().apps().count == 2, "the board has the saved draft")

let stale = try caught(SaveError.self) { try board.saveDraft(draft: draft, cancel: CancelToken()) }
check(stale == .Failed(reason: .Changed, saved: .no), "a stale draft is not saved")

let token = CancelToken()
DispatchQueue.global().asyncAfter(deadline: .now() + 0.3) { token.cancel() }
let started = Date()
let cancelled = try caught(BoardError.self) { try board.reload(cancel: token) }
check(cancelled == .Cancelled(sent: true), "another thread cancels a wait")
check(Date().timeIntervalSince(started) < 5, "a cancelled wait ends at once")

let log = try board.followLog(lines: 2)
check(log.page.lines.map(\.text) == ["boot", "wifi up"], "the log is read")
if case .lines = try log.follower.poll() {
    check(true, "the log is followed")
} else {
    check(false, "the log is followed")
}
