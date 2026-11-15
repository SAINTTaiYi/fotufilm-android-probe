#!/usr/bin/env python3
"""Adds a CLI that dumps the spectral tables, so a host can be checked without a device.

The Android engine only builds for aarch64-bionic, which no CI runner is. The tables
themselves are pure Swift: `FotufilmCore` guards every Metal, Android and CryptoKit import with
`#if canImport`, so the same source builds for x86_64 Linux. That makes a table comparison a
five-minute job on a stock runner instead of a 25-minute cross-build plus a phone.
"""
import io
import os
import sys

MAIN = r'''import Foundation
import FotufilmCore

// Dumps the three tables a render needs, in the same RGBA-interleaved f32 layout the bake hook
// writes, so a C++ host can be compared cell for cell on any machine with a Swift toolchain.
//
//   spectral-probe <stock-id> <paper-id> <out-dir>
//
// The stock pack resolves through `FilmStockPack.searchPaths`, which honours FOTUFILM_STOCKS and
// falls back to the bundle SwiftPM builds beside the executable.

let args = CommandLine.arguments
guard args.count >= 4 else {
    FileHandle.standardError.write(Data("usage: spectral-probe <stock> <paper> <out-dir>\n".utf8))
    exit(2)
}
let stockID = args[1]
let paperID = args[2]
let outDir = args[3]

guard let stock = FilmStock.named(stockID) else {
    FileHandle.standardError.write(Data("no stock \(stockID)\n".utf8))
    exit(1)
}
guard let paper = PrintPaper.preset(id: paperID) else {
    FileHandle.standardError.write(Data("no paper \(paperID)\n".utf8))
    exit(1)
}

try? FileManager.default.createDirectory(atPath: outDir, withIntermediateDirectories: true)

func dump(_ lut: SpectralLUT, _ name: String) {
    let url = URL(fileURLWithPath: outDir).appendingPathComponent(name)
    let data = lut.values.withUnsafeBytes { Data($0) }
    do {
        try data.write(to: url)
    } catch {
        FileHandle.standardError.write(Data("could not write \(url.path): \(error)\n".utf8))
        exit(1)
    }
}

// Resolving takes a cache lookup; building is what writes the probe file the patch beside this
// one installs into `buildTables`.
let tables = SpectralRuntime.tables(for: stock, paper: paper)
dump(tables.exposure, "exposure.f32")
dump(tables.filmOutput, "film.f32")
if let paperOutput = tables.paperOutput {
    dump(paperOutput, "paper.f32")
}

// **The kernel configuration.** The three tables are what a render reads; the configuration is
// what the medium is *calibrated* to -- exposure gain, mid points, tone grid -- and a medium with
// no print material has no other way to be measured: `.negative` on a Digital Reference skeleton
// renders 128/95/76 where the engine gives 128/81/58. Written here rather than at render time
// because these two media time nothing: what the invocation holds is the whole calibration.
var options = FotufilmEngine.Options()
options.paper = paper
// Measured only: `bindsFilmGrain: false` skips the eighteen-second grain population, which writes
// nothing but the film-tile block (the app renders these media with grain mode 0).
// **675x900, the size the app's skeletons are baked at.** The configuration carries the frame's
// pixel slots, and the host resolves them against a `physio-<w>x<h>.txt` that must match the size
// the configuration was built for; baking at another size would need a physics file no medium has.
if let invocation = try? FilmEngineInvocation(validating: stock, options: options,
                                              width: 675, height: 900,
                                              bindsFilmGrain: false) {
    let handle = stock.name.replacingOccurrences(of: " ", with: "-")
        .replacingOccurrences(of: "/", with: "-")
    let stem = (outDir as NSString).appendingPathComponent("config-\(handle)-\(paper.id)")
    var bytes = [UInt8]()
    bytes.reserveCapacity(invocation.configuration.count * 4)
    for value in invocation.configuration {
        var bits = value.bitPattern.littleEndian
        withUnsafeBytes(of: &bits) { bytes.append(contentsOf: $0) }
    }
    try? Data(bytes).write(to: URL(fileURLWithPath: stem + ".f32"))
    // The mask and the seed travel with it: the kernel's stage selection is not derivable from
    // the configuration, and a host that guesses it develops a different picture.
    try? "feature_mask=\(invocation.featureMask)\nseed=\(invocation.seed)\n"
        .write(toFile: stem + ".meta.txt", atomically: true, encoding: .utf8)
    print("config \(invocation.configuration.count) floats, mask 0x\(String(invocation.featureMask, radix: 16))")
} else {
    FileHandle.standardError.write(Data("config: invocation failed\n".utf8))
}

print("""
stock=\(stock.name) id=\(stockID) paper=\(paperID) dim=\(tables.exposure.dimension) \
exposure=\(tables.exposure.values.count) film=\(tables.filmOutput.values.count) \
paper=\(tables.paperOutput?.values.count ?? 0)
""")
'''


def patch_package(path):
    source = io.open(path, encoding="utf-8").read()
    if "spectral-probe" in source:
        print("package: already patched")
        return
    anchor = '        .target(name: "FotufilmUpdate"),\n'
    if source.count(anchor) != 1:
        raise SystemExit("package anchor count %d" % source.count(anchor))
    addition = (
        '        // Dumps the spectral tables on any platform the Swift toolchain runs on, so a\n'
        '        // host can be checked against them without a device.\n'
        '        .executableTarget(name: "spectral-probe", dependencies: ["FotufilmCore"]),\n')
    io.open(path, "w", encoding="utf-8").write(source.replace(anchor, anchor + addition, 1))
    print("package: added spectral-probe")


def publicize(path):
    source = io.open(path, encoding="utf-8").read()
    pairs = [
        ("    static var allPresetIDs: [String] {",
         "    public static var allPresetIDs: [String] {"),
        ("    static func named(_ id: String) -> FilmStock? {",
         "    public static func named(_ id: String) -> FilmStock? {"),
    ]
    changed = 0
    for old, new in pairs:
        if old in source:
            source = source.replace(old, new, 1)
            changed += 1
    io.open(path, "w", encoding="utf-8").write(source)
    print("stocks: %d accessors made public" % changed)


def write_main(repo):
    # SwiftPM derives the source directory from the target name, hyphen and all.
    directory = os.path.join(repo, "Sources", "spectral-probe")
    os.makedirs(directory, exist_ok=True)
    path = os.path.join(directory, "main.swift")
    io.open(path, "w", encoding="utf-8").write(MAIN)
    print("wrote", path)


def main():
    repo = sys.argv[1] if len(sys.argv) > 1 else "."
    patch_package(os.path.join(repo, "Package.swift"))
    publicize(os.path.join(repo, "Sources", "FotufilmCore", "FilmStockPack.swift"))
    write_main(repo)


main()