#!/usr/bin/env python3
"""Writes the kernel configuration beside a bake, one file per stock and medium.

The configuration *is* the medium's calibration: the exposure gain, the print's mid points and
the tone grid are solved for the sheet the frame lands on. That is why the app ships one skeleton
per (stock, medium) and why a medium cannot borrow another's -- measured on c200, `.negative` on
a Digital Reference skeleton rendered 128/95/76 where the engine gives 128/81/58, and turning the
host's Auto Levels off only made it black.

Dumped inside `FilmEngineInvocation.init` rather than at render time, because a host skeleton is
the invocation's own configuration: a medium that times nothing (`.negative`) or delivers code
values (`.cineon-log`) carries no frame's measurement, so what init produces is the whole thing.
"""
import io
import sys

ANCHOR = "        self.configuration = configuration\n"

DUMP = r'''        if let directory = ProcessInfo.processInfo.environment["FOTUFILM_BAKE_DIR"] {
            // One file per stock and medium. `stock.name` is the engine's own product name and
            // is unique across the pack; `printMedium.id` is the medium this request resolved to,
            // which may differ from the one asked for.
            let handle = stock.name.replacingOccurrences(of: " ", with: "-")
                .replacingOccurrences(of: "/", with: "-")
            let path = (directory as NSString)
                .appendingPathComponent("config-\(handle)-\(printMedium.id).f32")
            var bytes = [UInt8]()
            bytes.reserveCapacity(configuration.count * 4)
            for value in configuration {
                var bits = value.bitPattern.littleEndian
                withUnsafeBytes(of: &bits) { bytes.append(contentsOf: $0) }
            }
            try? Data(bytes).write(to: URL(fileURLWithPath: path))
            // The mask and the seed travel with it: the kernel's stage selection is not derivable
            // from the configuration, and a host that guesses it develops a different picture.
            let meta = "feature_mask=\(featureMask)\nseed=\(seed)\n"
            try? meta.write(toFile: path + ".meta.txt", atomically: true, encoding: .utf8)
        }
'''


def main():
    path = sys.argv[1]
    source = io.open(path, encoding="utf-8").read()
    if "config-\\(handle)-\\(printMedium.id).f32" in source:
        print("config dump: already applied")
        return
    if source.count(ANCHOR) != 1:
        raise SystemExit("anchor count %d" % source.count(ANCHOR))
    source = source.replace(ANCHOR, ANCHOR + DUMP, 1)
    io.open(path, "w", encoding="utf-8").write(source)
    print("config dump: applied")


main()