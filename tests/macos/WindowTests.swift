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

    @MainActor
    func testBatch() throws {
        continueAfterFailure = false
        let project = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
        let app = XCUIApplication(url: project.appendingPathComponent("Manager.app"))
        XCTAssertTrue(app.wait(for: .runningForeground, timeout: 12) ||
                      app.wait(for: .runningBackground, timeout: 3))
        app.activate()
        let window = app.windows.firstMatch
        XCTAssertTrue(window.waitForExistence(timeout: 8))
        let origin = try String(contentsOf: project.appendingPathComponent("origin.txt"), encoding: .utf8)
        func click(_ name: String) {
            let button = window.buttons[name].firstMatch
            XCTAssertTrue(button.waitForExistence(timeout: 12), "Missing button \(name)")
            if !button.isHittable { window.typeKey(.pageDown, modifierFlags: []) }
            XCTAssertTrue(button.wait(for: \.isHittable, toEqual: true, timeout: 4))
            button.click()
        }
        func enter(_ name: String, _ value: String) {
            let field = window.textFields[name]
            XCTAssertTrue(field.waitForExistence(timeout: 5))
            field.click()
            field.typeKey("a", modifierFlags: .command)
            field.typeText(value)
            XCTAssertEqual(field.value as? String, value)
        }

        click("Add links")
        let folder = try String(contentsOf: project.appendingPathComponent("folder.txt"), encoding: .utf8)
        enter("Destination folder", folder)
        click("Choose folder")
        let picker = app.dialogs.firstMatch
        XCTAssertTrue(picker.waitForExistence(timeout: 5))
        picker.typeKey(.return, modifierFlags: [])
        XCTAssertTrue(picker.waitForNonExistence(timeout: 5))
        enter("Link 1", origin + "/file")
        click("Another link")
        enter("Link 2", "invalid")
        click("Review links")
        XCTAssertFalse(window.buttons["Start downloads"].exists)
        enter("Link 2", origin + "/hold")
        click("Review links")
        click("Start downloads")
        click("Pause")
        click("Cancel")
        click("Delete partial data")
        click("Keep partial")
        click("Delete partial data")
        click("Confirm deletion")
        XCTAssertTrue(window.buttons["Delete partial data"].waitForNonExistence(timeout: 6))
        click("download-1.bin")
        click("Reveal file")
        let finder = XCUIApplication(bundleIdentifier: "com.apple.finder")
        XCTAssertTrue(finder.wait(for: .runningForeground, timeout: 6))
        // Constrain the query to the disposable fixture's uniquely named folder.
        let revealed = finder.windows["Downfyn Batch"]
        XCTAssertTrue(revealed.waitForExistence(timeout: 6))
        revealed.typeKey("w", modifierFlags: .command)
        app.activate()
        window.typeKey("q", modifierFlags: .command)
        XCTAssertTrue(app.wait(for: .notRunning, timeout: 15))
    }

    @MainActor
    func testIntegrity() throws {
        continueAfterFailure = false
        let project = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
        let app = XCUIApplication(url: project.appendingPathComponent("Manager.app"))
        XCTAssertTrue(app.wait(for: .runningForeground, timeout: 12) ||
                      app.wait(for: .runningBackground, timeout: 3))
        app.activate()
        let window = app.windows.firstMatch
        XCTAssertTrue(window.waitForExistence(timeout: 8))
        let origin = try String(contentsOf: project.appendingPathComponent("origin.txt"), encoding: .utf8)
        func enter(_ name: String, _ value: String) {
            let field = window.textFields[name]
            XCTAssertTrue(field.waitForExistence(timeout: 5))
            field.click()
            field.typeKey("a", modifierFlags: .command)
            field.typeText(value)
            XCTAssertEqual(field.value as? String, value)
        }
        window.buttons["Add links"].click()
        enter("Link 1", origin + "/interrupt")
        window.buttons["Options"].click()
        enter("Fallback mirror (memory only)", origin + "/file")
        window.buttons["Hide options"].click()
        window.buttons["Review links"].click()
        XCTAssertFalse(window.buttons["Start downloads"].exists)
        XCTAssertTrue(window.buttons["Hide options"].waitForExistence(timeout: 4))
        enter("Expected SHA-256", "91d3beb88a9b2f778a6c44a1c53b63d3c79931845a9aef84b3fb414610bd1938")
        window.buttons["Hide options"].click()
        window.buttons["Review links"].click()
        window.buttons["Start downloads"].click()
        XCTAssertTrue(window.buttons["Reveal file"].waitForExistence(timeout: 20))
        window.typeKey("q", modifierFlags: .command)
        XCTAssertTrue(app.wait(for: .notRunning, timeout: 15))
    }

    @MainActor
    func testManager() throws {
        continueAfterFailure = false
        let project = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
        let app = XCUIApplication(url: project.appendingPathComponent("Manager.app"))
        XCTAssertTrue(app.wait(for: .runningForeground, timeout: 12) ||
                      app.wait(for: .runningBackground, timeout: 3))
        app.activate()
        let window = app.windows.firstMatch
        XCTAssertTrue(window.waitForExistence(timeout: 8))
        let origin = try String(contentsOf: project.appendingPathComponent("origin.txt"), encoding: .utf8)
        func click(_ name: String, timeout: TimeInterval = 6) {
            let button = window.buttons[name].firstMatch
            XCTAssertTrue(button.waitForExistence(timeout: timeout), window.debugDescription)
            button.click()
        }
        window.typeKey("n", modifierFlags: .command)
        let link = window.textFields["Link 1"]
        XCTAssertTrue(link.waitForExistence(timeout: 4), window.debugDescription)
        window.typeText(origin + "/slow")
        XCTAssertEqual(link.value as? String, origin + "/slow")
        click("Review links")
        click("Start downloads")
        click("Pause", timeout: 12)
        click("Resume")
        click("Resume transfer")
        XCTAssertTrue(window.buttons["Reveal file"].waitForExistence(timeout: 22), window.debugDescription)
        let search = window.textFields["Search filenames"]
        XCTAssertTrue(search.waitForExistence(timeout: 4))
        search.click()
        search.typeText("missing")
        XCTAssertTrue(window.buttons["download-1.bin"].waitForNonExistence(timeout: 5))
        search.typeKey("a", modifierFlags: .command)
        search.typeKey(.delete, modifierFlags: [])
        click("Finished")
        click("download-1.bin")
        click("Clear finished history")
        XCTAssertTrue(window.buttons["download-1.bin"].waitForNonExistence(timeout: 5))

        // Sample the queue's outer margin, outside the smaller Settings window.
        func queueIsLight() throws -> Bool {
            let image = try XCTUnwrap(NSBitmapImageRep(data: app.windows["Downfyn"].screenshot().pngRepresentation))
            let pixel = try XCTUnwrap(image.colorAt(x: image.pixelsWide / 16, y: image.pixelsHigh / 2))
            return try XCTUnwrap(pixel.usingColorSpace(.sRGB)).brightnessComponent > 0.5
        }
        let systemLight = try queueIsLight()
        click("Settings")
        let settings = app.windows["Settings"]
        XCTAssertTrue(settings.waitForExistence(timeout: 5), app.debugDescription)
        for name in ["Light", "Dark", "System"] {
            let mode = settings.buttons[name]
            XCTAssertTrue(mode.waitForExistence(timeout: 3), settings.debugDescription)
            mode.click()
            XCTAssertTrue(mode.wait(for: \.isSelected, toEqual: true, timeout: 3), settings.debugDescription)
            XCTAssertEqual(try queueIsLight(), name == "System" ? systemLight : name == "Light")
        }
        let speed = settings.textFields["Bandwidth limit"]
        XCTAssertTrue(speed.waitForExistence(timeout: 3))
        speed.click()
        speed.typeKey("a", modifierFlags: .command)
        speed.typeText("1048577")
        speed.typeKey(.return, modifierFlags: [])
        let error = settings.staticTexts["Enter a whole number from 0 to 1,048,576 KiB/s."]
        XCTAssertTrue(error.waitForExistence(timeout: 4))
        speed.click()
        speed.typeKey("a", modifierFlags: .command)
        speed.typeText("4096")
        speed.typeKey(.return, modifierFlags: [])
        XCTAssertTrue(error.waitForNonExistence(timeout: 4))
        settings.typeKey("w", modifierFlags: .command)
        XCTAssertTrue(settings.waitForNonExistence(timeout: 4))
        window.typeKey(",", modifierFlags: .command)
        XCTAssertTrue(settings.waitForExistence(timeout: 4))
        XCTAssertEqual(speed.value as? String, "4096")
        settings.typeKey("w", modifierFlags: .command)
        XCTAssertTrue(settings.waitForNonExistence(timeout: 4))
        window.typeKey("n", modifierFlags: .command)
        XCTAssertTrue(link.waitForExistence(timeout: 5))
        link.click()
        link.typeText(origin + "/empty")
        // Clearing the history keeps the file. Check the next suggestion, then
        // deliberately use the occupied name to exercise correction in place.
        let filename = window.textFields["Filename 1"]
        XCTAssertEqual(filename.value as? String, "download-2.bin")
        filename.click()
        filename.typeKey("a", modifierFlags: .command)
        filename.typeText("download-1.bin")
        click("Review links")
        click("Add paused")
        XCTAssertTrue(filename.waitForExistence(timeout: 5))
        filename.click()
        filename.typeKey("a", modifierFlags: .command)
        filename.typeText("second.bin")
        click("Review links")
        click("Add paused")
        XCTAssertTrue(window.buttons["Resume"].waitForExistence(timeout: 5))
        window.typeKey("q", modifierFlags: .command)
        click("Stay open")
        click("Cancel")
        XCTAssertTrue(window.buttons["Cancel"].waitForNonExistence(timeout: 5))
        window.typeKey("q", modifierFlags: .command)
        XCTAssertTrue(app.wait(for: .notRunning, timeout: 15))
    }

    @MainActor
    func testInstalledUpgrade() throws {
        continueAfterFailure = false
        let project = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
        let marker = project.appendingPathComponent("upgrade-path.txt")
        try XCTSkipUnless(FileManager.default.fileExists(atPath: marker.path),
                          "Requires both the retained baseline and the current DMG")
        let path = try String(contentsOf: marker, encoding: .utf8)
        for version in 0...2 {
            let bundle = URL(fileURLWithPath: path)
            let installed = bundle.deletingLastPathComponent().appendingPathComponent("installed\(version)")
            let ready = XCTNSPredicateExpectation(predicate: NSPredicate { _, _ in
                FileManager.default.fileExists(atPath: installed.path)
            }, object: nil)
            wait(for: [ready], timeout: 10)
            let app = XCUIApplication(url: bundle)
            XCTAssertTrue(app.wait(for: .runningForeground, timeout: 15) ||
                          app.wait(for: .runningBackground, timeout: 3))
            app.activate()
            let window = app.windows.firstMatch
            XCTAssertTrue(window.waitForExistence(timeout: 8))
            if version == 0 {
                window.buttons["Add links"].click()
                let link = window.textFields["Link 1"]
                XCTAssertTrue(link.waitForExistence(timeout: 5))
                link.click()
                link.typeText("http://127.0.0.1:49152/never-start")
                window.buttons["Review links"].click()
                window.buttons["Add paused"].click()
                XCTAssertTrue(window.buttons["Resume"].waitForExistence(timeout: 6), window.debugDescription)
                window.typeKey("q", modifierFlags: .command)
                window.buttons["Quit Downfyn"].click()
            } else {
                XCTAssertTrue(window.buttons["download-1.bin"].waitForExistence(timeout: 8))
                XCTAssertTrue(window.buttons["Start over"].exists)
                XCTAssertFalse(window.buttons["Resume"].exists)
                window.typeKey("q", modifierFlags: .command)
            }
            XCTAssertTrue(app.wait(for: .notRunning, timeout: 15))
        }
    }
}
