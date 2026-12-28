import XCTest

final class WindowTests: XCTestCase {
    @MainActor
    func testDownload() throws {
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
        resume.click()
        XCTAssertTrue(window.buttons["Download again"].waitForExistence(timeout: 20))
        window.typeKey(.escape, modifierFlags: [])
        XCTAssertTrue(app.wait(for: .notRunning, timeout: 6))
    }
}
