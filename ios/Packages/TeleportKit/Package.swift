// swift-tools-version: 5.10
// Gói SwiftPM phân tầng 4 lõi cho ZCL Teleport iOS:
// TeleportCore (sans-IO) <- TeleportTrust <- TeleportNet <- TeleportApp

import PackageDescription

let package = Package(
    name: "TeleportKit",
    defaultLocalization: "vi",
    platforms: [
        .iOS(.v16),
        .macOS(.v13),
    ],
    products: [
        .library(name: "TeleportCore", targets: ["TeleportCore"]),
        .library(name: "TeleportTrust", targets: ["TeleportTrust"]),
        .library(name: "TeleportNet", targets: ["TeleportNet"]),
        .library(name: "TeleportApp", targets: ["TeleportApp"]),
    ],
    dependencies: [
        // Apache-2.0 — tương thích GPL-3.0-or-later, dùng để tạo & kiểm chứng chỉ X.509 v3 năm 9999.
        .package(url: "https://github.com/apple/swift-certificates.git", from: "1.6.0"),
        .package(url: "https://github.com/apple/swift-asn1.git", from: "1.3.0"),
    ],
    targets: [
        .target(
            name: "TeleportCore",
            dependencies: [],
            swiftSettings: [
                .enableUpcomingFeature("StrictConcurrency"),
            ]
        ),
        .target(
            name: "TeleportTrust",
            dependencies: [
                "TeleportCore",
                .product(name: "X509", package: "swift-certificates"),
                .product(name: "SwiftASN1", package: "swift-asn1"),
            ],
            swiftSettings: [
                .enableUpcomingFeature("StrictConcurrency"),
            ]
        ),
        .target(
            name: "TeleportNet",
            dependencies: [
                "TeleportCore",
                "TeleportTrust",
            ],
            swiftSettings: [
                .enableUpcomingFeature("StrictConcurrency"),
            ]
        ),
        .target(
            name: "TeleportApp",
            dependencies: [
                "TeleportCore",
                "TeleportTrust",
                "TeleportNet",
            ],
            swiftSettings: [
                .enableUpcomingFeature("StrictConcurrency"),
            ]
        ),
        .testTarget(
            name: "TeleportCoreTests",
            dependencies: ["TeleportCore"]
        ),
        .testTarget(
            name: "TeleportTrustTests",
            dependencies: ["TeleportCore", "TeleportTrust"]
        ),
        .testTarget(
            name: "TeleportNetTests",
            dependencies: ["TeleportCore", "TeleportTrust", "TeleportNet"]
        ),
        .testTarget(
            name: "TeleportAppTests",
            dependencies: ["TeleportCore", "TeleportTrust", "TeleportNet", "TeleportApp"]
        ),
    ]
)
