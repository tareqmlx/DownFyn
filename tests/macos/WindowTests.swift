import XCTest
import CoreGraphics
import AppKit

final class WindowTests: XCTestCase {
    @MainActor
    func testChecklist() {
        continueAfterFailure = false
        let project = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
        let app = XCUIApplication(url: project.appendingPathComponent("Checklist.app"))
        app.launch()
        defer { app.terminate() }
        let window = app.windows.firstMatch
        XCTAssertTrue(window.waitForExistence(timeout: 8))
        let docs = window.checkBoxes["Docs reviewed"]
        XCTAssertTrue(docs.waitForExistence(timeout: 4), window.debugDescription)
        docs.click()
        XCTAssertTrue(window.buttons["Publish"].wait(for: \.isEnabled, toEqual: true, timeout: 4))
    }

    @MainActor
    private func openProof() -> XCUIApplication {
        continueAfterFailure = false
        // The fixture controller owns the process and its stdin/stdout bridge.
        let project = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
        let proof = project.deletingLastPathComponent().appendingPathComponent("Downfyn Proof 測試")
        let app = XCUIApplication(url: proof.appendingPathComponent("Downfyn.app"))
        XCTAssertTrue(app.wait(for: .runningForeground, timeout: 10) ||
                      app.wait(for: .runningBackground, timeout: 3))
        app.activate()
        let window = app.windows.firstMatch
        XCTAssertTrue(window.waitForExistence(timeout: 8))
        return app
    }

    @MainActor
    func testCloseWhilePending() throws {
        let app = openProof()
        let window = app.windows.firstMatch
        let add = window.buttons["Add download"]
        XCTAssertTrue(add.waitForExistence(timeout: 4))
        add.click()
        // typeKey can wait for the event loop until the worker exits. Inspect
        // this process's visible window independently during the six-second hold.
        let clients = NSRunningApplication.runningApplications(withBundleIdentifier: "org.downfyn.proof")
        guard let pid = clients.first(where: { $0.isActive })?.processIdentifier else {
            return XCTFail("Downfyn proof is not active")
        }
        XCTAssertEqual(Self.hasWindow(pid), true)
        let closed = expectation(description: "Window hidden before worker reply")
        DispatchQueue.global().asyncAfter(deadline: .now() + 2) {
            XCTAssertEqual(Self.hasWindow(pid), false)
            closed.fulfill()
        }
        window.typeKey(.escape, modifierFlags: [])
        wait(for: [closed], timeout: 4)
        XCTAssertTrue(app.wait(for: .notRunning, timeout: 10))
    }

    private static func hasWindow(_ pid: pid_t) -> Bool? {
        let windows = CGWindowListCopyWindowInfo(.optionOnScreenOnly, kCGNullWindowID)
        return (windows as? [[String: Any]])?.contains {
            $0[kCGWindowOwnerPID as String] as? pid_t == pid &&
            $0[kCGWindowLayer as String] as? Int == 0
        }
    }

    @MainActor
    func testResizeAndScroll() {
        let app = openProof()
        let window = app.windows.firstMatch
        let field = window.textFields.firstMatch
        XCTAssertTrue(field.waitForExistence(timeout: 4))
        let height = window.frame.height
        let bottom = window.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 1))
            .withOffset(CGVector(dx: 0, dy: -2))
        bottom.click(forDuration: 0.2, thenDragTo: bottom.withOffset(CGVector(dx: 0, dy: -150)))
        XCTAssertLessThan(window.frame.height, height - 90)
        XCTAssertGreaterThan(field.frame.minY, window.frame.maxY)
        window.typeKey(.pageDown, modifierFlags: [])
        XCTAssertTrue(field.wait(for: \.isHittable, toEqual: true, timeout: 4), window.debugDescription)
        field.click()
        field.typeText("after resize")
        XCTAssertEqual(field.value as? String, "after resize")
        window.typeKey(.pageUp, modifierFlags: [])
        XCTAssertTrue(field.wait(for: \.isHittable, toEqual: false, timeout: 4))
        window.typeKey(.escape, modifierFlags: [])
        XCTAssertTrue(app.wait(for: .notRunning, timeout: 6))
    }

    @MainActor
    func testDownload() throws {
        let app = openProof()
        let window = app.windows.firstMatch
        let add = window.buttons["Add download"]
        XCTAssertTrue(add.waitForExistence(timeout: 4), window.debugDescription)
        add.click()
        let stall = window.buttons["Stall"]
        XCTAssertTrue(stall.waitForExistence(timeout: 5))
        stall.click()
        XCTAssertTrue(window.buttons["Release"].waitForExistence(timeout: 4))
        let field = window.textFields.firstMatch
        XCTAssertTrue(field.waitForExistence(timeout: 3), window.debugDescription)
        field.click()
        field.typeText("still responsive")
        XCTAssertEqual(field.value as? String, "still responsive")
        window.buttons["Stop helper"].click()
        let retry = window.buttons["Retry"]
        XCTAssertTrue(retry.waitForExistence(timeout: 5))
        retry.click()
        let pause = window.buttons["Pause"]
        XCTAssertTrue(pause.waitForExistence(timeout: 4))
        pause.click()
        let resume = window.buttons["Resume"]
        XCTAssertTrue(resume.waitForExistence(timeout: 4))
        XCTAssertEqual(field.value as? String, "still responsive")
        resume.click()
        XCTAssertTrue(window.buttons["Download again"].waitForExistence(timeout: 20))
        window.typeKey(.escape, modifierFlags: [])
        XCTAssertTrue(app.wait(for: .notRunning, timeout: 6))
    }
}
