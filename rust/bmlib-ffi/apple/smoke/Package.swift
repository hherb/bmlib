// swift-tools-version: 5.9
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

import Foundation
import PackageDescription

// The finished package under test: scripts/smoke-swift.sh sets the folder.
// SwiftPM names a local package after its folder.
let folder = ProcessInfo.processInfo.environment["BMLIB_PACKAGE_DIR"] ?? "../BmlibSwift"

let package = Package(
    name: "smoke",
    platforms: [.iOS(.v17), .macOS(.v14)],
    dependencies: [.package(path: folder)],
    targets: [
        .testTarget(
            name: "SmokeTests",
            dependencies: [
                .product(name: "Bmlib", package: URL(fileURLWithPath: folder).lastPathComponent)
            ]
        )
    ]
)
