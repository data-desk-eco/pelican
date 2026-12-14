import SwiftUI
import UniformTypeIdentifiers

typealias P = SIMD2<Double>
typealias Show = @Sendable (Shot) async -> Void

let N = 1024, R = 6378137.0, C = 2 * Double.pi * R
let version = "0.1.1"
let env = ProcessInfo.processInfo.environment
let endpoint = env["PELICAN_URL"] ?? "http://127.0.0.1:9964"
let home = FileManager.default.homeDirectoryForCurrentUser
let live = home.appending(path: ".cache/pelican/live.json")
let binary = Bundle.main.executableURL!.resolvingSymlinksInPath()
let guide = try! String(contentsOf: binary.deletingLastPathComponent()
    .appending(path: "../Resources/guide.txt"), encoding: .utf8)
    .replacing("The centre is", with: "The cyan ring is")
let none = "M 500 500 H 500 V 500 Z"
let marks = ["flare": "flare location", "plume": "methane plume origin"]
let size = ["compressor_station": 1000.0, "oil_gas_facility": 1000,
            "well_pad": 1000, "pump_station": 1150, "processing_plant": 2200,
            "lng_terminal": 2400, "coal_terminal": 3150, "landfill": 4400,
            "power_plant": 4400, "oil_terminal": 6000, "chemical_plant": 9000,
            "coal_mine": 9000, "refinery": 9000, "steel_plant": 9000]
let flags = ["--port", "9964", "--ctx-size", "65536", "--no-mtp", "--kv-quant",
             "8", "--qwen-gdn", "16", "--max-concurrent", "1", "--vision-bf16",
             "--ban-script", "off", "--prefix-cache-disk", "off",
             "--prefix-cache-mem", "1GB"]
let usage = """
    Pelican
      pelican serve PACK
      pelican draw IMAGE KIND
      pelican batch SITES.csv OUTPUT.geojson
    """

struct Shot: Codable {
    var kind: String, points: [[Double]], done: Bool, jpeg: Data
}

struct Fail: LocalizedError {
    var errorDescription: String?
    init(_ text: String) { errorDescription = text }
}

struct G {
    var w: Int, h: Int, a: [Double]
    subscript(x: Int, y: Int) -> Double {
        get { a[y * w + x] }
        set { a[y * w + x] = newValue }
    }
}

func dot(_ a: P, _ b: P) -> Double { (a * b).sum() }
func cross(_ a: P, _ b: P) -> Double { a.x * b.y - a.y * b.x }
func norm(_ a: P) -> Double { dot(a, a).squareRoot() }
func even(_ v: Double) -> Int { Int(v.rounded(.toNearestOrEven)) }
func refl(_ i: Int, _ n: Int) -> Int {
    i < 0 ? -i - 1 : i < n ? i : 2 * n - i - 1
}
func argmax(_ a: [Double]) -> Int {
    a.indices.reduce(0) { a[$1] > a[$0] ? $1 : $0 }
}
func span(_ p: [P]) -> Double {
    let lo = p.reduce(p[0]) { pointwiseMin($0, $1) }
    return (p.reduce(p[0]) { pointwiseMax($0, $1) } - lo).max()
}
func around(_ p: [P]) -> Double {
    p.indices.reduce(0) { $0 + norm(p[($1 + 1) % p.count] - p[$1]) }
}
func area(_ p: [P]) -> Double {
    p.indices.reduce(0) { $0 + cross(p[$1], p[($1 + 1) % p.count]) } / 2
}
func json(_ value: Any) -> String {
    String(decoding: try! JSONSerialization.data(withJSONObject: value),
           as: UTF8.self)
}

func canvas(_ n: Int, _ draw: (CGContext) -> Void) -> CGContext {
    let c = CGContext(data: nil, width: n, height: n, bitsPerComponent: 8,
                      bytesPerRow: n * 4, space: CGColorSpaceCreateDeviceRGB(),
                      bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue)!
    draw(c)
    return c
}

func planes(_ im: CGImage) -> [G] {
    let n = im.width, all = CGRect(x: 0, y: 0, width: n, height: n)
    let c = canvas(n) { $0.draw(im, in: all) }
    let d = c.data!.assumingMemoryBound(to: UInt8.self)
    return withExtendedLifetime(c) {
        (0..<3).map { k in
            G(w: n, h: n, a: (0..<n * n).map { Double(d[$0 * 4 + k]) })
        }
    }
}

func picture(_ p: [G]) -> CGImage {
    let c = canvas(p[0].w) { _ in }
    let d = c.data!.assumingMemoryBound(to: UInt8.self)
    for i in p[0].a.indices {
        for k in 0..<3 { d[i * 4 + k] = UInt8(p[k].a[i]) }
    }
    return c.makeImage()!
}

func luma(_ p: [G]) -> G {
    G(w: p[0].w, h: p[0].h, a: p[0].a.indices.map {
        let v = p[0].a[$0] * 19595 + p[1].a[$0] * 38470 + p[2].a[$0] * 7471
        return ((v + 32768) / 65536).rounded(.down)
    })
}

func decode(_ data: Data) -> CGImage? {
    CGImageSourceCreateWithData(data as CFData, nil)
        .flatMap { CGImageSourceCreateImageAtIndex($0, 0, nil) }
        .map { $0.copy(colorSpace: CGColorSpaceCreateDeviceRGB()) ?? $0 }
}

func encode(_ im: CGImage, _ type: UTType = .jpeg) -> Data {
    let d = NSMutableData()
    let t = CGImageDestinationCreateWithData(
        d, type.identifier as CFString, 1, nil)!
    CGImageDestinationAddImage(t, im, [
        kCGImageDestinationLossyCompressionQuality: 0.9] as CFDictionary)
    CGImageDestinationFinalize(t)
    return d as Data
}

@inline(__always)
func filt(_ g: G, _ n: Int, _ zero: Double,
          along: [(Int, Int)] = [(1, 0), (0, 1)],
          edge: (Int, Int) -> Int = refl,
          _ f: (Double, Double, Int) -> Double) -> G {
    var s = g
    for (dx, dy) in along {
        let a = s.a
        for y in 0..<g.h {
            for x in 0..<g.w {
                var t = zero
                for i in 0..<n {
                    let k = i - n / 2
                    t = f(t, a[edge(y + k * dy, g.h) * g.w
                               + edge(x + k * dx, g.w)], i)
                }
                s.a[y * g.w + x] = t
            }
        }
    }
    return s
}

func kernel(_ sigma: Double) -> [Double] {
    let r = Int(4 * sigma + 0.5)
    let k = (-r...r).map { exp(-0.5 * Double($0 * $0) / (sigma * sigma)) }
    return k.map { $0 / k.reduce(0, +) }
}

func gauss(_ g: G, _ sigma: Double) -> G {
    let k = kernel(sigma)
    return filt(g, k.count, 0) { $0 + k[$2] * $1 }
}

func soften(_ g: G) -> G {
    let w = Int(Float(1 << 24) / (Float(27) / 26 * 2 + 1))
    let far = Double((1 << 24 - 3 * w) / 2), k = [far, Double(w), Double(w)]
    let x = (1, 0), y = (0, 1)
    return filt(g, 5, 0, along: [x, x, x, y, y, y],
                edge: { min($1 - 1, max(0, $0)) }) { t, v, i in
        let sum = t + k[min(i, 4 - i)] * v
        return i < 4 ? sum : ((sum + 8388608) / 16777216).rounded(.down)
    }
}

func box(_ g: G, _ n: Int) -> G {
    filt(g, n, 0) { t, v, _ in t + v / Double(n) }
}

func resample(_ g: G, _ dx: Int, _ n: Int, _ lo: Double, _ hi: Double,
              _ reach: Double, _ f: (Double) -> Double) -> G {
    let dy = 1 - dx, size = dx * g.w + dy * g.h
    let scale = (hi - lo) / Double(n), wide = max(scale, 1) * reach
    let taps = (0..<n).map { i -> (Int, [Int]) in
        let c = lo + (Double(i) + 0.5) * scale
        let a = max(0, Int(c - wide + 0.5)), b = min(size, Int(c + wide + 0.5))
        let w = (a..<b).map { f((Double($0) - c + 0.5) * reach / wide) }
        let total = w.reduce(0, +)
        return (a, w.map { Int(($0 / total * 4194304).rounded()) })
    }
    var out = G(w: dx * n + dy * g.w, h: dy * n + dx * g.h, a: [])
    out.a = (0..<out.w * out.h).map { q -> Double in
        let x = q % out.w, y = q / out.w, (a, k) = taps[dx * x + dy * y]
        var sum = 1 << 21
        for (j, v) in k.enumerated() {
            sum += v * Int(g[dx * (a + j) + dy * x, dy * (a + j) + dx * y])
        }
        return Double(min(255, max(0, sum >> 22)))
    }
    return out
}

func resize(_ p: [G], _ n: Int, _ x: Double = 0, _ y: Double = 0,
            _ side: Double? = nil, cubic: Bool = false) -> [G] {
    let s = side ?? Double(p[0].w)
    func f(_ t: Double) -> Double {
        let v = abs(t)
        if cubic {
            return v < 1 ? (1.5 * v - 2.5) * v * v + 1
                : v < 2 ? (((v - 5) * v + 8) * v - 4) * -0.5 : 0
        }
        return v == 0 ? 1 : v < 3
            ? 3 * sin(.pi * v) * sin(.pi * v / 3) / (.pi * .pi * v * v) : 0
    }
    return p.map {
        resample(resample($0, 1, n, x, x + s, cubic ? 2 : 3, f),
                 0, n, y, y + s, cubic ? 2 : 3, f)
    }
}

func turn(_ g: G, _ degrees: Double) -> G {
    let t = -degrees * .pi / 180, c = Double(g.w) / 2, off = (g.w - N) / 2
    func cubic(_ a: Double, _ b: Double, _ c: Double, _ e: Double,
               _ d: Double) -> Double {
        b + d * (c - a + d * (2 * (a - b) + c - e + d * (b - a - c + e)))
    }
    var out = G(w: N, h: N, a: [Double](repeating: 0, count: N * N))
    for y in 0..<N {
        for x in 0..<N {
            let u = Double(x + off) + 0.5 - c, v = Double(y + off) + 0.5 - c
            let h = cos(t) * u + sin(t) * v + c, k = cos(t) * v - sin(t) * u + c
            guard h >= 0, k >= 0, h < c * 2, k < c * 2 else { continue }
            let i = Int((h - 0.5).rounded(.down))
            let j = Int((k - 0.5).rounded(.down))
            func row(_ r: Int) -> Double {
                let y = min(g.h - 1, max(0, j + r))
                func at(_ q: Int) -> Double {
                    g[min(g.w - 1, max(0, i + q)), y]
                }
                return cubic(at(-1), at(0), at(1), at(2), h - 0.5 - Double(i))
            }
            let v4 = cubic(row(-1), row(0), row(1), row(2), k - 0.5 - Double(j))
            out[x, y] = min(255, max(0, (v4 + 0.5).rounded(.down)))
        }
    }
    return out
}

func grad(_ g: G) -> (G, G) {
    var gx = g, gy = g
    for y in 0..<g.h {
        for x in 0..<g.w {
            let l = max(x - 1, 0), r = min(x + 1, g.w - 1)
            let u = max(y - 1, 0), d = min(y + 1, g.h - 1)
            gx[x, y] = (g[r, y] - g[l, y]) / Double(r - l)
            gy[x, y] = (g[x, d] - g[x, u]) / Double(d - u)
        }
    }
    return (gx, gy)
}

func vertices(_ text: String) -> [P] {
    var p = [P](), x = 0.0, y = 0.0
    for m in text.matches(of: #/([MHVL]) ?(\d+)(?: (\d+))?(?= [HVLZ])/#) {
        let a = Double(m.2)!
        (x, y) = m.1 == "H" ? (a, y) : m.1 == "V" ? (x, a)
            : (a, m.3.flatMap { Double($0) } ?? y)
        p.append(P(x, y))
    }
    return p
}

func parse(_ text: String) -> [P] {
    let n = "(?:0|[1-9][0-9]{0,2}|1000)"
    let whole = try! Regex("M ?\(n) \(n)(?: [HV] \(n)| L \(n) \(n)){2,63} Z")
    let p = text.wholeMatch(of: whole) == nil ? [] : vertices(text)
    return p.count < 64 && Set(p).count > 2 ? p : []
}

func ask(_ kind: String, _ source: String?) -> String {
    "The hollow cyan ring marks an approximate "
    + (marks[source ?? ""] ?? "catalogue location") + " at a "
    + kind.replacing("_", with: " ")
    + ". Trace the entire site that point belongs to. Ignore the ring "
    + "when tracing the boundary. First locate its outer fence, perimeter"
    + " roads or edge of worked ground. Then check all four sides for "
    + "omitted yards, storage and utilities. Where a road divides the "
    + "works, look for pipe racks, gantries or conveyors linking the "
    + "blocks within that perimeter. Include both sides of internal "
    + "roads. Follow the actual boundary around separately enclosed "
    + "neighbours and unused land. Plan 4 to 8 main corners around the "
    + "whole site before drawing. Cover all four sides. Skip minor jogs. "
    + "Use a single straight L for each slope. Return only one clockwise "
    + "SVG path from the upper left, absolute coordinates 0 to 1000 on "
    + "both axes. M x y, H x, V y, L x y, Z."
}

func merc(_ lon: Double, _ lat: Double) -> P {
    P(lon * .pi / 180, log(tan(.pi / 4 + lat * .pi / 360))) * R
}

func ll(_ p: P, _ v: [Double]) -> [Double] {
    let a = v[3] * .pi / 180, u = (p - 512) * v[2] / 1024
    let x = v[0] + u.x * cos(a) - u.y * sin(a)
    let y = v[1] - u.x * sin(a) - u.y * cos(a)
    return [x / R * 180 / .pi, 2 * atan(exp(y / R)) * 180 / .pi - 90]
}

func tile(_ z: Int, _ i: Int, _ j: Int) async throws -> Data {
    let name = "\(z)/\(i)/\(j).jpg", fm = FileManager.default
    let file = home.appending(path: ".cache/pelican/" + name)
    if let d = fm.contents(atPath: (env["TILES"] ?? "tiles") + "/" + name)
        ?? fm.contents(atPath: file.path) { return d }
    let url = URL(string: "https://services.arcgisonline.com/arcgis/rest/"
                  + "services/World_Imagery/MapServer/tile/\(z)/\(j)/\(i)")!
    for attempt in 0... {
        do {
            let (d, r) = try await URLSession.shared.data(from: url)
            guard (r as? HTTPURLResponse)?.statusCode == 200 else {
                throw URLError(.badServerResponse)
            }
            try fm.createDirectory(at: file.deletingLastPathComponent(),
                                   withIntermediateDirectories: true)
            try d.write(to: file, options: .atomic)
            return d
        } catch {
            if attempt == 3 { throw error }
            try await Task.sleep(for: .seconds(1 << attempt))
        }
    }
    fatalError()
}

func square(_ c: P, _ s: Double, _ n: Int) async throws -> [G] {
    var z = min(19, Int(ceil(log2(Double(n) * C / s / 256))))
    while true {
        let k = 256 * pow(2, Double(z)) / C
        let l = (c.x + C / 2 - s / 2) * k, t = (C / 2 - c.y - s / 2) * k
        let w = s * k, i = Int(l / 256), j = Int(t / 256), m = Int(w / 256) + 2
        let tiles = try await withThrowingTaskGroup(of: (Int, Data).self) { g in
            for q in 0..<m * m {
                g.addTask { (q, try await tile(z, i + q / m, j + q % m)) }
            }
            var all = [Data](repeating: Data(), count: m * m)
            for try await (q, d) in g { all[q] = d }
            return all
        }
        guard Set(tiles).count > 1 || z < 9 else { z -= 1; continue }
        let whole = canvas(m * 256) { c in
            for (q, d) in tiles.enumerated() {
                guard let im = decode(d) else { continue }
                c.draw(im, in: CGRect(x: q / m * 256, y: (m - 1 - q % m) * 256,
                                      width: 256, height: 256))
            }
        }.makeImage()!
        return resize(planes(whole), n, l - Double(i * 256),
                      t - Double(j * 256), w)
    }
}

func frame(_ c: P, _ s: Double) async throws -> ([G], Double) {
    let big = try await square(c, s * 1.5, N * 3 / 2)
    let (gx, gy) = grad(gauss(luma(big.map { turn($0, 0) }), 2))
    var re = 0.0, im = 0.0
    for y in 0..<N {
        for x in 0..<N {
            let u = 2 * Double(x) / Double(N - 1) - 1
            let v = 2 * Double(y) / Double(N - 1) - 1
            let a = gx[x, y], b = gy[x, y], t = 4 * atan2(b, a)
            let m = (a * a + b * b) * exp(-8 * (u * u + v * v))
            re += m * cos(t)
            im += m * sin(t)
        }
    }
    let a = (atan2(im, re) * 450 / .pi).rounded() / 10
    return (big.map { turn($0, a) }, a)
}

func mask(_ points: [P]) -> [Bool] {
    var m = [Bool](repeating: false, count: N * N)
    let p = points.map { $0.rounded(.towardZero) }
    func fill(_ y: Int, _ a: Double, _ b: Double) {
        let lo = max(0, Int(a.rounded())), hi = min(N - 1, Int(b.rounded()))
        if lo <= hi { for x in lo...hi { m[y * N + x] = true } }
    }
    for y in 0..<N {
        let v = Double(y)
        var xs = [Double]()
        for (i, a) in p.enumerated() {
            let b = p[(i + 1) % p.count], low = a.y > b.y ? a : b
            if low.y == v {
                let flat = a.y == b.y ? a.x : low.x
                fill(y, min(flat, low.x), max(flat, low.x))
            }
            if (a.y <= v) != (b.y <= v) {
                xs.append(a.x + (v - a.y) * (b.x - a.x) / (b.y - a.y))
            }
        }
        xs.sort()
        for k in stride(from: 0, to: xs.count - 1, by: 2) {
            fill(y, xs[k], xs[k + 1])
        }
    }
    return m
}

func morph(_ mask: [Bool], _ w: Int, _ n: Int, _ grow: Bool) -> [Bool] {
    var m = mask
    for _ in 0..<n {
        let s = m
        for y in 0..<w {
            for x in 0..<w {
                let i = y * w + x
                let l = x > 0 && s[i - 1], r = x < w - 1 && s[i + 1]
                let u = y > 0 && s[i - w], d = y < w - 1 && s[i + w]
                m[i] = grow ? s[i] || l || r || u || d
                    : s[i] && l && r && u && d
            }
        }
    }
    return m
}

func simplify(_ c: [P], _ tolerance: Double) -> [P] {
    var keep = Set([0, c.count - 1])
    func split(_ s: Int, _ e: Int) {
        guard e > s + 1 else { return }
        let v = c[e] - c[s]
        let d = (s + 1..<e).map { i -> Double in
            let a = c[i] - c[s], b = c[i] - c[e]
            return dot(a, v) > 0 && dot(b, v) < 0 ? abs(cross(a, v)) / norm(v)
                : min(norm(a), norm(b))
        }
        let m = argmax(d)
        if d[m] > tolerance {
            keep.insert(s + 1 + m)
            split(s, s + 1 + m)
            split(s + 1 + m, e)
        }
    }
    split(0, c.count - 1)
    return keep.sorted().map { c[$0] }
}

func hull(_ p: [P]) -> [Int] {
    let ids = p.indices.sorted { (p[$0].x, p[$0].y) < (p[$1].x, p[$1].y) }
    func half(_ ids: [Int]) -> [Int] {
        var h = [Int]()
        for i in ids {
            while h.count > 1, cross(p[h[h.count - 1]] - p[h[h.count - 2]],
                                     p[i] - p[h[h.count - 1]]) <= 0 {
                h.removeLast()
            }
            h.append(i)
        }
        return h.dropLast()
    }
    return (half(ids) + half(ids.reversed())).sorted()
}

func contours(_ g: G) -> [[P]] {
    typealias Q = SIMD2<Int>
    func on(_ x: Int, _ y: Int) -> Bool {
        x >= 0 && y >= 0 && x < g.w && y < g.h && g[x, y] > 0.5
    }
    var next = [Q: [Q]]()
    func link(_ a: Q, _ b: Q) {
        next[a, default: []].append(b)
        next[b, default: []].append(a)
    }
    for y in -1..<g.h {
        for x in -1..<g.w {
            let a = on(x, y), b = on(x + 1, y), c = on(x, y + 1)
            let d = on(x + 1, y + 1)
            if a == b && b == c && c == d { continue }
            let top = Q(2 * x + 1, 2 * y), low = Q(2 * x + 1, 2 * y + 2)
            let left = Q(2 * x, 2 * y + 1), right = Q(2 * x + 2, 2 * y + 1)
            let s = [(a != b, top), (b != d, right), (c != d, low),
                     (a != c, left)].filter { $0.0 }.map { $0.1 }
            if s.count == 2 { link(s[0], s[1]) } else {
                link(top, a ? left : right)
                link(low, a ? right : left)
            }
        }
    }
    var seen = Set<Q>(), rings = [[P]]()
    for s in next.keys.sorted(by: { ($0.y, $0.x) < ($1.y, $1.x) })
    where !seen.contains(s) {
        var ring = [P](), q = s
        while seen.insert(q).inserted {
            ring.append(P(Double(q.x), Double(q.y)) / 2)
            q = next[q]!.first { !seen.contains($0) } ?? q
        }
        rings.append(ring)
    }
    return rings
}

func trim(_ p: [P]) -> [P] {
    guard p.count > 7 else { return p }
    let w = max(3, Int(span(p) * 0.045) | 1), m = mask(p)
    let g = G(w: N, h: N, a: m.map { $0 ? 1 : 0 })
    let open = filt(filt(g, w, 1) { t, v, _ in min(t, v) }, w, 0) { t, v, _ in
        max(t, v)
    }
    guard open.a.reduce(0, +) >= 0.9 * g.a.reduce(0, +) else { return p }
    let rings = contours(open)
    guard rings.count == 1 else { return p }
    let r = Array(simplify(rings[0] + [rings[0][0]], 2).dropLast())
    return around(r) > 0.83 * around(p) ? p : r
}

func straighten(_ points: [P], _ im: [G], _ gentle: Bool) -> [P] {
    guard points.count > 2 else { return [] }
    let points = gentle ? trim(points) : points
    var p = [P]()
    for q in points where !p.contains(q) { p.append(q) }
    let shell = hull(p), n = p.count, reach = span(p)
    guard shell.count > 2 else { return [] }
    let jagged = !gentle && around(p) > 1.2 * around(shell.map { p[$0] })
    var keep = [Bool](repeating: true, count: n)
    for (k, i) in shell.enumerated() {
        let j = k + 1 < shell.count ? shell[k + 1] : shell[0] + n
        guard j > i + 1 else { continue }
        let e = p[j % n] - p[i]
        let depth = (i + 1..<j).map { abs(cross(p[$0 % n] - p[i], e)) }.max()!
        if depth / norm(e) < min(reach * (gentle ? 0.025 : 0.17),
                                 norm(e) * (jagged ? 0.55 : 0.26)) {
            for q in i + 1..<j { keep[q % n] = false }
        }
    }
    p = p.indices.filter { keep[$0] }.map { p[$0] }
    let mean = p.reduce(P(), +) / Double(p.count)
    let first = argmax(p.map { norm($0 - mean) })
    p = Array(p[first...] + p[..<first])
    p = simplify(p + [p[0]], reach * (gentle ? 0.014 : jagged ? 0.045 : 0.07))
        .dropLast()
    guard p.count > 2 else { return points }
    let (gx, gy) = grad(soften(luma(im)))
    var lines = [(P, Double)]()
    for (i, a) in p.enumerated() {
        let b = p[(i + 1) % p.count], mid = (a + b) / 2, length = norm(b - a)
        let theta = atan2(b.y - a.y, b.x - a.x)
        var best = (-Double.infinity, P(), 0.0)
        for k in -12...12 {
            let t = theta + Double(k) * .pi / 180
            let along = P(cos(t), sin(t)), n = P(-sin(t), cos(t))
            for d in -36...36 {
                var sum = 0.0
                for s in 0..<80 {
                    let q = mid + n * Double(d)
                        + along * (0.88 * Double(s) / 79 - 0.44) * length
                    let x = min(N - 1, max(0, even(q.x)))
                    let y = min(N - 1, max(0, even(q.y)))
                    sum += min(abs(gx[x, y] * n.x + gy[x, y] * n.y), 10)
                }
                let score = sum / 80
                    - (gentle ? 0.075 : 0.043) * Double(abs(d))
                    - (gentle ? 0.1 : 0.065) * Double(abs(k))
                if score > best.0 { best = (score, n, dot(mid, n) + Double(d)) }
            }
        }
        lines.append((best.1, best.2))
    }
    var result = p
    for (i, a) in p.enumerated() {
        let (m, r) = lines[(i + p.count - 1) % p.count], (n, s) = lines[i]
        let det = cross(m, n)
        guard abs(det) >= 0.35 else { continue }
        let v = P(r * n.y - s * m.y, m.x * s - n.x * r) / det
        let near = min(norm(a - p[(i + p.count - 1) % p.count]),
                       norm(a - p[(i + 1) % p.count]))
        if norm(v - a) < min(65, 0.55 * near) { result[i] = v }
    }
    return result
}

func simple(_ p: [P]) -> Bool {
    let n = p.count
    guard n > 2, abs(area(p)) >= 1 else { return false }
    let q = p.indices.map { p[($0 + 1) % n] }
    let e = p.indices.map { q[$0] - p[$0] }
    func hit(_ i: Int, _ k: Int) -> Bool {
        cross(e[i], p[k] - p[i]) * cross(e[i], q[k] - p[i]) <= 0
            && all(pointwiseMin(p[i], q[i]) .<= pointwiseMax(p[k], q[k]))
    }
    for i in 0..<n {
        let v = e[(i + n - 1) % n]
        if abs(cross(v, e[i])) < 1e-8 && dot(v, e[i]) <= 0 { return false }
        for j in stride(from: i + 2, to: n, by: 1) where j - i < n - 1 {
            if hit(i, j) && hit(j, i) { return false }
        }
    }
    return true
}

func likelihood(_ im: [G], _ p: [P]) -> G {
    let w = N / 2, all = 0..<w * w, c = resize(im, w, cubic: true).map { $0.a }
    let gray = G(w: w, h: w, a: all.map {
        (c[0][$0] + c[1][$0] + c[2][$0]) / 3
    })
    let mean = box(gray, 11)
    let square = box(G(w: w, h: w, a: gray.a.map { $0 * $0 }), 11)
    let green = box(G(w: w, h: w, a: all.map { c[1][$0] - c[0][$0] }), 7)
    func bin(_ v: Double, _ lo: Double, _ hi: Double) -> Int {
        Int(min(15, max(0, (v - lo) * 16 / (hi - lo))))
    }
    let bins = all.map { i -> Int in
        let texture = max(square.a[i] - mean.a[i] * mean.a[i], 0).squareRoot()
        return bin(mean.a[i], 0, 256) * 256 + bin(texture, 0, 64) * 16
            + bin(green.a[i], -50, 50)
    }
    let solid = mask(p), m = all.map { solid[$0 / w * 2 * N + $0 % w * 2] }
    let inside = morph(m, w, 6, false), near = morph(m, w, 6, true)
    let far = morph(near, w, 42, true), k = kernel(0.85)
    func density(_ zone: (Int) -> Bool) -> [Double] {
        var counts = [Double](repeating: 0, count: 4096), total = 0.0
        for i in all where zone(i) { counts[bins[i]] += 1; total += 1 }
        for step in [256, 16, 1] {
            let s = counts
            for i in 0..<4096 {
                let q = i / step % 16
                counts[i] = k.indices.reduce(0) {
                    $0 + k[$1] * s[i + (refl(q + $1 - 3, 16) - q) * step]
                }
            }
        }
        return counts.map { $0 / max(total, 1) }
    }
    let a = density { inside[$0] }, b = density { far[$0] && !near[$0] }
    return box(G(w: w, h: w, a: bins.map {
        (a[$0] - b[$0]) / (a[$0] + b[$0] + 0.0001)
    }), 6)
}

func cycle(_ weights: [[Double]]) -> [Int] {
    var cost = weights[0], back = [[Int]]()
    for w in weights.dropFirst() {
        var best = [Double](repeating: -.infinity, count: 625)
        var from = [Int](repeating: 0, count: 625)
        for s in 0..<25 {
            for k in 0..<25 {
                for m in 0..<25 where cost[s * 25 + k] + w[k * 25 + m]
                    > best[s * 25 + m] {
                    best[s * 25 + m] = cost[s * 25 + k] + w[k * 25 + m]
                    from[s * 25 + m] = k
                }
            }
        }
        (cost, back) = (best, back + [from])
    }
    let start = argmax((0..<25).map { cost[$0 * 26] })
    var j = start, ids = [Int]()
    for b in back.reversed() {
        j = b[start * 25 + j]
        ids.append(j)
    }
    return [start] + ids.reversed()
}

func align(_ points: [P], _ im: [G]) -> [P] {
    guard simple(points) else { return [] }
    var base = [P]()
    for (i, a) in points.enumerated() {
        let b = points[(i + 1) % points.count]
        let k = max(1, even(norm(b - a) / 100))
        for t in 0..<k { base.append(a + (b - a) * Double(t) / Double(k)) }
    }
    let n = base.count
    let lengths = base.indices.map { norm(base[($0 + 1) % n] - base[$0]) }
    guard lengths.min()! >= 2 else { return points }
    var p = base
    let gray = luma(im), field = likelihood(im, p), whole = area(p)
    let sign = whole < 0 ? -1.0 : 1.0
    let grid = (0..<25).map { i -> P in
        let x: Int = i / 5 - 2, y: Int = i % 5 - 2
        return P(Double(x), Double(y))
    }
    func fair(_ c: [P]) -> Bool {
        simple(c) && area(c) / whole > 0.7 && area(c) / whole < 1.35
    }
    for (step, sigma) in [(16.0, 4.0), (7, 2.5), (3, 1.6), (1, 1)] {
        let (gx, gy) = grad(gauss(gray, sigma))
        let options = p.map { q in
            grid.map {
                (q + $0 * step).clamped(lowerBound: P(),
                                        upperBound: P(1023, 1023))
            }
        }
        let delta = options.indices.map { i in
            options[i].map { norm($0 - base[i]) }
        }
        let weights = (0..<n).map { i -> [Double] in
            let j = (i + 1) % n, long = lengths[i], along = base[j] - base[i]
            var value = [Double](repeating: -.infinity, count: 625)
            for (ai, a) in options[i].enumerated() {
                for (bi, b) in options[j].enumerated() {
                    let e = b - a, length = max(norm(e), 1), d = e / length
                    let cosine = dot(e, along) / (length * long)
                    if length < 0.4 * long || length > 1.75 * long
                        || cosine < 0.48 { continue }
                    var total = 0.0, net = 0.0, region = 0.0
                    for t in 0..<40 {
                        let q = a + e * (0.025 + 0.95 * Double(t) / 39)
                        let x = even(q.x), y = even(q.y)
                        let g = min(15, max(-15, (gx[x, y] * d.y
                                                  - gy[x, y] * d.x) * sigma))
                        total += abs(g)
                        net += g
                        guard t % 4 == 0 else { continue }
                        func side(_ o: Double) -> Double {
                            let u = Int((Double(x) - d.y * sign * o) / 2)
                            let v = Int((Double(y) + d.x * sign * o) / 2)
                            return field[min(511, max(0, u)),
                                         min(511, max(0, v))]
                        }
                        region += side(16) - side(-16)
                    }
                    let da = delta[i][ai], db = delta[j][bi]
                    value[ai * 25 + bi] = (total * 0.0175 + abs(net) * 0.0075
                        + region / 5 - 0.0014 * (da * da + db * db)
                        - 8 * (1 - cosine)) * long - 1.7 * length
                }
            }
            return value
        }
        let moved = cycle(weights).enumerated().map { options[$0][$1] }
        if fair(moved) { p = moved }
    }
    let short = Array(simplify(p + [p[0]], 7).dropLast())
    return fair(short) ? short : p
}

func fitted(_ points: [P], _ im: [G]) -> [P] {
    let d = points.map { $0 * 1.024 }
    guard d.count > 2 else { return d }
    let slopes = d.indices.filter {
        let e = d[($0 + 1) % d.count] - d[$0]
        return e.x != 0 && e.y != 0
    }.count
    let f = align(straighten(d, im, slopes * 4 > d.count), im)
    return f.isEmpty ? d : f
}

func request(_ route: String, _ body: [String: Any]? = nil) -> URLRequest {
    var r = URLRequest(url: URL(string: endpoint + route)!,
                       cachePolicy: .reloadIgnoringLocalCacheData,
                       timeoutInterval: body == nil ? 2 : 900)
    if let body {
        r.httpMethod = "POST"
        r.httpBody = try! JSONSerialization.data(withJSONObject: body)
        r.setValue("application/json", forHTTPHeaderField: "Content-Type")
    }
    return r
}

func fetch(_ r: URLRequest) async throws -> [String: Any] {
    let (d, _) = try await URLSession.shared.data(for: r)
    guard let v = try JSONSerialization.jsonObject(with: d) as? [String: Any]
    else { throw URLError(.cannotParseResponse) }
    return v
}

func loaded() async throws -> String {
    let all = try await fetch(request("/v1/models"))["data"] as? [[String: Any]]
    let model = all?.first { $0["loaded"] as? Bool == true } ?? all?.first
    return model?["id"] as? String ?? ""
}

nonisolated(unsafe) var primed = env["PELICAN_PRIME"] == nil

func draw(_ im: [G], _ kind: String, _ source: String?, _ at: P,
          _ show: Show) async throws
    -> (String, [P]) {
    let clean = picture(resize(im, 768)), all = CGRect(x: 0, y: 0, width: 768,
                                                       height: 768)
    let small = encode(canvas(768) { c in
        c.draw(clean, in: all)
        let o = at * 0.75, ring = CGRect(x: o.x - 10.5, y: 757.5 - o.y,
                                         width: 21, height: 21)
        let cyan = CGColor(red: 0, green: 1, blue: 1, alpha: 1)
        for (width, shade) in [(4.5, CGColor.black), (3, cyan)] {
            c.setLineWidth(width)
            c.setStrokeColor(shade)
            c.strokeEllipse(in: ring)
        }
    }.makeImage()!)
    let image = small.base64EncodedString()
    let photo: [String: Any] = ["type": "image_url", "image_url": [
        "url": "data:image/jpeg;base64," + image]]
    let template = try await fetch(request("/apply-template", [
        "messages": [["role": "system", "content": guide],
                     ["role": "user", "content": [
                        photo, ["type": "text", "text": ask(kind, source)]]]],
        "reasoning_effort": "off",
        "chat_template_kwargs": ["enable_thinking": false]]))
    guard let raw = template["prompt"] as? String else {
        throw URLError(.cannotParseResponse)
    }
    let prompt = raw.replacing(#/<__media_\d+__>/#, with: "<__media__>") + "M"
    if !primed, let cut = prompt.firstRange(of: "<__media__>") {
        _ = try await fetch(request("/completion", [
            "prompt": String(prompt[..<cut.lowerBound]), "n_predict": 1,
            "cache_prompt": true, "temperature": 0]))
        primed = true
    }
    var path = "M"
    func shot(_ points: [P], _ done: Bool) -> Shot {
        Shot(kind: kind, points: points.map { [$0.x, $0.y] }, done: done,
             jpeg: small)
    }
    await show(shot([], false))
    let (lines, response) = try await URLSession.shared.bytes(for: request(
        "/completion", [
            "prompt": ["prompt_string": prompt, "multimodal_data": [image]],
            "cache_prompt": true, "temperature": 0, "n_predict": 800,
            "stream": true, "stop": ["Z"]]))
    guard (response as? HTTPURLResponse)?.statusCode == 200 else {
        throw Fail("The server refused the drawing request.")
    }
    for try await line in lines.lines where line.hasPrefix("data: {") {
        let event = try JSONSerialization.jsonObject(
            with: Data(line.dropFirst(6).utf8)) as? [String: Any]
        guard let token = event?["content"] as? String else { continue }
        path += token
        if "HVL".contains(token.trimmingCharacters(in: .whitespaces)) {
            await show(shot(vertices(path), false))
        }
    }
    path = path.split(separator: "Z", omittingEmptySubsequences: false)[0]
        .trimmingCharacters(in: .whitespaces) + " Z"
    await show(shot(parse(path), true))
    return (path, parse(path))
}

func touches(_ p: [P]) -> Bool {
    p.contains { pointwiseMin($0, 1000 - $0).min() < 25 }
}

func turned(_ p: P, _ degrees: Double) -> P {
    let a = degrees * .pi / 180
    return P(p.x * cos(a) - p.y * sin(a), -p.x * sin(a) - p.y * cos(a))
}

func pixel(_ m: P, _ v: [Double]) -> P {
    let a = v[3] * .pi / 180, e = m.x - v[0], s = v[1] - m.y
    return P(e * cos(a) + s * sin(a), s * cos(a) - e * sin(a)) * 1024 / v[2]
        + 512
}

func reframe(_ p: [P], _ v: [Double], _ point: P, _ past: [Double],
             _ least: Double) -> (P, Double)? {
    let centre = P(v[0], v[1]), w = v[2]
    if Set(p).count < 3 {
        return past.count == 1 && w > 2 * least
            ? (centre, max(w / 3, 2 * least)) : nil
    }
    if touches(p) {
        return past.allSatisfy { $0 <= w } ? (centre, w * 2) : nil
    }
    let q = p.map { centre + turned(($0 * 1.024 - 512) * w / 1024, v[3]) }
    let lo = q.reduce(q[0], pointwiseMin), hi = q.reduce(q[0], pointwiseMax)
    let mid = (lo + hi) / 2, reach = (hi - lo).max()
    let away = norm(pointwiseMax(pointwiseMax(lo - point, point - hi), .zero))
    let next = max(2.2 * reach, 2.6 * norm(point - mid), least)
    return away <= max(50, reach / 2) && next < 0.6 * w ? (mid, next) : nil
}

func feature(_ row: [String: String], _ model: String, _ show: Show)
    async throws -> [String: Any] {
    guard let lat = row["lat"].flatMap(Double.init),
          let lon = row["lon"].flatMap(Double.init),
          let kind = row["kind"], let id = row["id"] else {
        throw Fail("Each site needs id, kind, lat and lon.")
    }
    let point = merc(lon, lat), scale = 1 / cos(lat * .pi / 180)
    var centre = point, width = (size[kind] ?? 3000) * scale, view = [Double]()
    var im = [G](), angle = 0.0, path = "", p = [P](), widths = [Double]()
    for step in 0..<3 {
        (im, angle) = try await frame(centre, width)
        view = [centre.x, centre.y, width, angle]
        (path, p) = try await draw(im, kind, row["source"],
                                 pixel(point, view), show)
        widths.append(width)
        guard step < 2, let next = reframe(p, view, point, widths,
                                           500 * scale) else { break }
        (centre, width) = next
    }
    let edge = touches(p)
    let ring = fitted(p, im)
    let ok = simple(ring)
    return ["type": "Feature", "properties": [
        "id": id, "kind": kind, "lat": lat, "lon": lon, "pack": model,
        "model": "pelican-qwen4-" + version,
        "drawn": Date().formatted(.iso8601.year().month().day()),
        "path": path, "edge": edge, "draws": widths.count,
        "width": (width / scale).rounded(),
        "outcome": ok ? edge ? "clipped" : "candidate"
            : path == none ? "abstained" : "invalid"],
            "geometry": ok ? ["type": "Polygon", "coordinates": [
                (ring + [ring[0]]).map { ll($0, view) }]] : NSNull()]
}

func rows(_ text: String) -> [[String: String]] {
    var all = [[String]](), row = [String](), cell = ""
    var quoted = false, closed = false
    for c in text.trimmingPrefix("\u{FEFF}") + "\n" {
        if c == "\"" {
            if closed { cell.append(c) }
            quoted.toggle()
            closed = !quoted
            continue
        }
        closed = false
        if quoted || c != "," && !c.isNewline { cell.append(c) } else {
            row.append(cell)
            cell = ""
            if c != "," {
                if row != [""] { all.append(row) }
                row = []
            }
        }
    }
    return all.dropFirst().map { Dictionary(zip(all[0], $0)) { a, _ in a } }
}

func batch(_ source: URL, _ target: URL, _ show: Show,
           _ note: @MainActor (Int, Int, [String: Any]) -> Void) async throws {
    let sites = rows(try String(contentsOf: source, encoding: .utf8))
    let model = try await loaded()
    var features = [[String: Any]]()
    for (i, site) in sites.enumerated() {
        features.append(try await feature(site, model, show))
        try JSONSerialization.data(withJSONObject: [
            "type": "FeatureCollection", "features": features])
            .write(to: target, options: .atomic)
        await note(i + 1, sites.count,
                   features[i]["properties"] as! [String: Any])
    }
}

func command(_ a: [String]) async throws {
    let fm = FileManager.default
    let publish: Show = {
        guard env["PELICAN_PREVIEW"] != "0" else { return }
        try? FileManager.default.createDirectory(
            at: live.deletingLastPathComponent(),
            withIntermediateDirectories: true)
        try? JSONEncoder().encode($0).write(to: live, options: .atomic)
    }
    switch (a.first, a.count) {
    case ("serve", 2):
        guard fm.fileExists(atPath: a[1] + "/trunk-stq.safetensors") else {
            throw Fail("Choose the merged Pelican model directory.")
        }
        let sushi = [env["SUSHI"] ?? "sushi", "serve", "--model", a[1]] + flags
        execvp(sushi[0], sushi.map { strdup($0) } + [nil])
        throw Fail("Could not start Sushi.")
    case ("draw", 3), ("fit", 3):
        guard let im = fm.contents(atPath: a[1]).flatMap(decode) else {
            throw Fail("Input file missing.")
        }
        guard im.width == im.height else { throw Fail("Use a square image.") }
        let big = resize(planes(im), N)
        let (path, p) = a[0] == "fit" ? (a[2], parse(a[2]))
            : try await draw(big, a[2], nil, P(512, 512), publish)
        print(json(["path": path,
                    "polygon": fitted(p, big).map { [$0.x, $0.y] }]))
    case ("batch", 3):
        guard fm.fileExists(atPath: a[1]) else {
            throw Fail("Input file missing.")
        }
        guard !fm.fileExists(atPath: a[2]) else {
            throw Fail("Choose a new output file.")
        }
        try await batch(URL(fileURLWithPath: a[1]), URL(fileURLWithPath: a[2]),
                        publish) { _, _, p in print(p["id"]!, p["outcome"]!) }
    default:
        print(usage)
        if !a.isEmpty && a[0] != "--help" { exit(2) }
    }
}

@MainActor final class Runner: ObservableObject {
    @Published var server: Process?
    @Published var job: Task<Void, Never>?
    @Published var status = ""
    @Published var activity = "Checking Sushi…"
    @Published var model = ""
    @Published var place = ""
    @Published var kind = "refinery"
    @Published var active = false
    @Published var connected = false
    @Published var shot: Shot?
    @Published var image: NSImage?
    var last = Date.distantPast
    let log = FileManager.default.temporaryDirectory.appending(
        path: "pelican-\(UUID().uuidString).log")

    init() {
        Task {
            for tick in 0... {
                await poll(tick % 5 == 0)
                try? await Task.sleep(for: .seconds(1))
            }
        }
    }

    func poll(_ refresh: Bool) async {
        if refresh || !connected {
            guard let id = try? await loaded() else {
                (connected, active, model) = (false, false, "")
                activity = server == nil ? "Server offline"
                    : "Starting Sushi…"
                return
            }
            (connected, model) = (true, id)
        }
        guard let gauges = try? await fetch(request("/metrics.json"))["gauges"]
                as? [String: Any],
              let count = gauges["requests_running"] as? Int else {
            (active, activity) = (false, "Activity unavailable")
            return
        }
        let waiting = gauges["requests_waiting"] as? Int ?? 0
        active = count + waiting > 0
        activity = count == 0 ? "Idle"
            : (gauges["requests_prefilling"] as? Int ?? 0) > 0 ? "Reading input"
            : "Generating"
        if count > 1 { activity += ", \(count) active" }
        if waiting > 0 { activity += ", \(waiting) queued" }
    }

    func show(_ next: Shot) {
        if next.jpeg != shot?.jpeg { image = NSImage(data: next.jpeg) }
        (shot, last) = (next, .now)
    }

    func watch() {
        guard let date = try? FileManager.default.attributesOfItem(
                atPath: live.path)[.modificationDate] as? Date, date > last,
              let next = try? JSONDecoder().decode(
                Shot.self, from: Data(contentsOf: live)) else { return }
        show(next)
    }

    func start(_ label: String,
               _ work: @escaping @MainActor () async throws -> String) {
        status = label
        job = Task {
            do { status = try await work() } catch {
                status = Task.isCancelled ? "Stopped"
                    : error.localizedDescription
            }
            job = nil
        }
    }

    func one() {
        let row = ["id": place, "kind": kind].merging(zip(
            ["lat", "lon"], place.split { ", ".contains($0) }.map(String.init))
        ) { a, _ in a }
        start("Drawing " + place) { [model] in
            let f = try await feature(row, model) { await self.show($0) }
            NSPasteboard.general.clearContents()
            NSPasteboard.general.setString(json(f), forType: .string)
            let outcome = (f["properties"] as! [String: Any])["outcome"]!
            return "Copied GeoJSON, \(outcome)"
        }
    }

    func bulk() {
        NSApp.activate(ignoringOtherApps: true)
        let pick = NSOpenPanel(), save = NSSavePanel()
        pick.allowedContentTypes = [.commaSeparatedText]
        save.nameFieldStringValue = "pelican.geojson"
        guard pick.runModal() == .OK, let source = pick.url,
              save.runModal() == .OK, let target = save.url else { return }
        start("Drawing " + source.lastPathComponent) {
            try await batch(source, target, { await self.show($0) }) {
                self.status = "Drew \($0) of \($1) in "
                    + source.lastPathComponent
                _ = $2
            }
            return "Finished " + target.lastPathComponent
        }
    }

    func serve() {
        NSApp.activate(ignoringOtherApps: true)
        let pick = NSOpenPanel(), p = Process()
        pick.canChooseDirectories = true
        pick.canChooseFiles = false
        guard pick.runModal() == .OK, let pack = pick.url else { return }
        p.executableURL = binary
        p.arguments = ["serve", pack.path]
        p.environment = env.merging(["PATH": NSHomeDirectory()
            + "/.local/bin:/opt/homebrew/bin:/usr/local/bin:"
            + (env["PATH"] ?? "/usr/bin:/bin")]) { $1 }
        FileManager.default.createFile(atPath: log.path, contents: nil)
        p.standardOutput = try? FileHandle(forWritingTo: log)
        p.standardError = p.standardOutput
        p.terminationHandler = { p in
            Task { @MainActor in
                self.server = nil
                self.status = p.terminationStatus == 0 ? ""
                    : "Server stopped. See log."
            }
        }
        do { try p.run(); (server, status) = (p, "") } catch {
            status = error.localizedDescription
        }
    }
}

struct Panel: View {
    @ObservedObject var runner: Runner
    var popover = true
    @Environment(\.openWindow) var openWindow

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack(spacing: 5) {
                if !popover { Keep().frame(width: 52, height: 0) }
                Image(nsImage: NSImage(contentsOf: Bundle.main.url(
                    forResource: "PelicanMono", withExtension: "png")!)!)
                    .resizable().frame(width: popover ? 32 : 22,
                                       height: popover ? 32 : 22)
                Text("PELICAN").font(.system(size: popover ? 17 : 14,
                                             weight: .bold).italic())
                    .kerning(-0.5)
                Spacer()
                Text(runner.activity).font(.callout.monospacedDigit())
                if popover {
                    Button {
                        openWindow(id: "window")
                        NSApp.activate(ignoringOtherApps: true)
                    } label: { Image(systemName: "macwindow") }
                        .buttonStyle(.plain).help("Open in a window")
                }
            }.frame(height: 32)
            if !runner.model.isEmpty {
                Text(runner.model).font(.caption).lineLimit(1)
                    .truncationMode(.middle).help(runner.model)
            }
            Color.black.aspectRatio(1, contentMode: .fit).overlay {
                if let image = runner.image, let shot = runner.shot {
                    Image(nsImage: image).resizable()
                    Canvas { context, size in
                        var line = Path()
                        line.addLines(shot.points.filter { $0.count == 2 }.map {
                            CGPoint(x: $0[0] * size.width / 1000,
                                    y: $0[1] * size.height / 1000)
                        })
                        if shot.done { line.closeSubpath() }
                        context.stroke(line, with: .color(.black.opacity(0.6)),
                                       lineWidth: 4)
                        context.stroke(line, with: .color(.cyan), lineWidth: 2)
                    }
                } else {
                    Image(nsImage: NSApp.applicationIconImage).resizable()
                        .frame(width: 120, height: 120)
                }
            }.clipShape(RoundedRectangle(cornerRadius: 12))
            if let shot = runner.shot {
                HStack {
                    Text(runner.active && !shot.done
                         && runner.last.timeIntervalSinceNow > -10
                         ? "Drawing" : "Last preview")
                    Spacer()
                    Text(shot.kind.replacing("_", with: " "))
                        .foregroundStyle(.secondary)
                }.font(.callout)
            }
            if !runner.status.isEmpty { Text(runner.status).font(.callout) }
            HStack {
                TextField("lat, lon", text: $runner.place)
                    .onSubmit(runner.one)
                Picker("", selection: $runner.kind) {
                    ForEach(size.keys.sorted(), id: \.self) {
                        Text($0.replacing("_", with: " "))
                    }
                }.labelsHidden().fixedSize()
                Button("Draw", action: runner.one)
            }.disabled(runner.job != nil || !runner.connected)
            HStack {
                Button(runner.job == nil ? "Load CSV" : "Stop") {
                    runner.job.map { $0.cancel() } ?? runner.bulk()
                }
                Button(runner.server != nil ? "Stop server"
                       : runner.connected ? "External server"
                       : "Start server…") {
                    if let server = runner.server { server.terminate() } else {
                        runner.serve()
                    }
                }.disabled(runner.job != nil || runner.active
                           || runner.connected && runner.server == nil)
                Spacer()
                Button("Log") { NSWorkspace.shared.open(runner.log) }
                    .disabled(!FileManager.default.fileExists(
                        atPath: runner.log.path))
                Button("Quit") { NSApp.terminate(nil) }
                    .disabled(runner.job != nil || runner.server != nil)
            }
        }.padding([.horizontal, .bottom], 16).padding(.top, popover ? 16 : -32)
            .fixedSize(horizontal: false, vertical: true)
            .frame(minWidth: popover ? 352 : 400, idealWidth: 400,
                   maxWidth: popover ? 352 : .infinity)
            .task {
                while !Task.isCancelled {
                    runner.watch()
                    try? await Task.sleep(for: .milliseconds(180))
                }
            }
    }
}

final class Keeper: NSView, NSWindowDelegate {
    weak var next: NSWindowDelegate?

    override func viewDidMoveToWindow() {
        guard let window, window.delegate !== self else { return }
        next = window.delegate
        window.delegate = self
    }

    func extra(_ w: NSWindow) -> CGFloat {
        let s = w.contentView?.fittingSize ?? w.frame.size
        return s.height - s.width
    }

    func windowWillResize(_ w: NSWindow, to s: NSSize) -> NSSize {
        NSSize(width: s.width, height: s.width + extra(w))
    }

    func windowWillUseStandardFrame(_ w: NSWindow,
                                    defaultFrame f: NSRect) -> NSRect {
        let side = min(f.width, f.height - extra(w))
        return NSRect(x: f.midX - side / 2, y: f.maxY - side - extra(w),
                      width: side, height: side + extra(w))
    }

    override func responds(to s: Selector!) -> Bool {
        super.responds(to: s) || next?.responds(to: s) == true
    }

    override func forwardingTarget(for s: Selector!) -> Any? { next }
}

struct Keep: NSViewRepresentable {
    func makeNSView(context: Context) -> Keeper { Keeper() }
    func updateNSView(_ view: Keeper, context: Context) {}
}

struct Pelican: App {
    @StateObject var runner = Runner()
    let icons = [0.35, 1].map { alpha in
        let source = NSImage(contentsOf: Bundle.main.url(
            forResource: "Menu", withExtension: "png")!)!
        let icon = NSImage(size: NSSize(width: 18, height: 18),
                           flipped: false) {
            source.draw(in: $0, from: .zero, operation: .sourceOver,
                        fraction: alpha)
            return true
        }
        icon.isTemplate = true
        return icon
    }

    var body: some Scene {
        MenuBarExtra { Panel(runner: runner) } label: {
            Image(nsImage: icons[runner.active ? 1 : 0])
        }.menuBarExtraStyle(.window)
        Window("Pelican", id: "window") {
            Panel(runner: runner, popover: false)
        }.defaultLaunchBehavior(.suppressed)
            .windowResizability(.contentMinSize)
            .windowStyle(.hiddenTitleBar)
            .defaultSize(width: 400, height: 400)
    }
}

@main enum Main {
    @MainActor static func main() {
        let a = Array(CommandLine.arguments.dropFirst())
        let app = Bundle.main.bundleIdentifier != nil
        guard !app || !a.isEmpty && !a[0].hasPrefix("-") else {
            return Pelican.main()
        }
        setlinebuf(stdout)
        Task.detached {
            do { try await command(a) } catch {
                fputs(error.localizedDescription + "\n", stderr)
                exit(error is Fail ? 2 : 1)
            }
            exit(0)
        }
        dispatchMain()
    }
}
