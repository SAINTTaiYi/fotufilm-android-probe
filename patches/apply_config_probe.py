#!/usr/bin/env python3
"""Dumps the kernel configuration from `spectral-probe`, one file per stock and medium.

Run **after** `apply_probe2.py`: that one rewrites `main.swift` wholesale, and the first attempt
here patched the file `apply_spectral_cli.py` wrote only for probe2 to replace it -- the run
reported "configs for negative: 0" with an empty stderr, which is what a block that was never
compiled in looks like.

Why the configuration at all: it *is* the medium's calibration. The exposure gain, the print's
mid points and the tone grid are solved for the sheet the frame lands on, which is why the app
ships one skeleton per (stock, medium). Measured on c200, `.negative` rendered through a Digital
Reference skeleton gives 128/95/76 where the engine gives 128/81/58, and turning the host's Auto
Levels off only makes it black.
"""
import io
import sys

ANCHOR = 'if let paperOutput = tables.paperOutput { dump(paperOutput, "paper.f32") }\n'

BLOCK = r'''
// **The kernel configuration.** The three tables are what a render reads; the configuration is
// what the medium is *calibrated* to. A medium with no print material has no other way to be
// measured, and these two time nothing, so what the invocation holds is the whole calibration.
var options = FotufilmEngine.Options()
options.paper = paper
// 675x900: the size the app's skeletons are baked at, so the `physio-<w>x<h>.txt` the host reads
// beside them is the one every stock already carries.
// `bindsFilmGrain: false` -- measured only; the grain population costs eighteen seconds a stock
// and writes nothing but the film-tile block (these media render with grain mode 0).
if let invocation = try? FilmEngineInvocation(validating: stock, options: options,
                                              width: 675, height: 900,
                                              bindsFilmGrain: false) {
    let handle = stock.name.replacingOccurrences(of: " ", with: "-")
        .replacingOccurrences(of: "/", with: "-")
    let stem = (outDir as NSString).appendingPathComponent("config-\(handle)-\(paper.id)")
    try? f32(invocation.configuration).write(to: URL(fileURLWithPath: stem + ".f32"))
    // The mask and the seed travel with it: the kernel's stage selection is not derivable from
    // the configuration, and a host that guesses it develops a different picture.
    try? "feature_mask=\(invocation.featureMask)\nseed=\(invocation.seed)\n"
        .write(toFile: stem + ".meta.txt", atomically: true, encoding: .utf8)
    print("config \(invocation.configuration.count) floats mask 0x\(String(invocation.featureMask, radix: 16))")
} else {
    FileHandle.standardError.write(Data("config: invocation failed\n".utf8))
}
'''


def main():
    repo = sys.argv[1] if len(sys.argv) > 1 else "."
    path = repo + "/Sources/spectral-probe/main.swift"
    source = io.open(path, encoding="utf-8").read()
    if "config-\\(handle)-\\(paper.id)" in source:
        print("config probe: already applied")
        return
    if source.count(ANCHOR) != 1:
        raise SystemExit("anchor count %d" % source.count(ANCHOR))
    io.open(path, "w", encoding="utf-8").write(source.replace(ANCHOR, ANCHOR + BLOCK, 1))
    print("config probe: applied")


main()