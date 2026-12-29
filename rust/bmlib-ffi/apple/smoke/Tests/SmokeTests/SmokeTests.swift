// bmlib — shared library for biomedical literature tools
// Copyright (C) 2024-2026 Dr Horst Herb
//
// This program is free software: you can redistribute it and/or modify
// it under the terms of the GNU Affero General Public License as published by
// the Free Software Foundation, either version 3 of the License, or
// (at your option) any later version.
//
// This program is distributed in the hope that it will be useful,
// but WITHOUT ANY WARRANTY; without even the implied warranty of
// MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
// GNU Affero General Public License for more details.
//
// You should have received a copy of the GNU Affero General Public License
// along with this program.  If not, see <https://www.gnu.org/licenses/>.

import Bmlib
import XCTest

/// What an app gets from the finished package: the right build, a parsed
/// article and an error in bmlib's words.
final class SmokeTests: XCTestCase {
    private func expected(_ name: String) throws -> String {
        try XCTUnwrap(ProcessInfo.processInfo.environment[name], "\(name) is not set")
    }

    func testTheBuildIsTheOneExpected() throws {
        let info = bmlibBuildInfo()
        XCTAssertEqual(info.version, try expected("BMLIB_EXPECT_VERSION"))
        XCTAssertEqual(info.commit, try expected("BMLIB_EXPECT_COMMIT"))
        XCTAssertFalse(info.dirty, "built from uncommitted changes under rust/")
    }

    func testParsesAnArticle() throws {
        let article = """
            <?xml version="1.0" encoding="UTF-8"?>
            <article><front><article-meta><title-group>
            <article-title>A smoke test: 5 &lt; 6 µg</article-title>
            </title-group></article-meta></front></article>
            """
        XCTAssertEqual(
            try parseJatsBytes(xml: Data(article.utf8)).title, "A smoke test: 5 < 6 µg")
    }

    func testALibraryErrorReadsAsBmlibsText() {
        XCTAssertThrowsError(try PaperLibrary.open(root: "/no/such/folder")) { error in
            XCTAssertTrue(error is LibraryError)
            XCTAssertTrue(
                error.localizedDescription.contains("/no/such/folder"), error.localizedDescription)
            XCTAssertFalse(
                error.localizedDescription.contains("LibraryError"), error.localizedDescription)
        }
    }
}
