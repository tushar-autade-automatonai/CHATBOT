// Coordinates are projected Leaflet points so tests follow the displayed straight edges.
const cross = ([x, y], [u, v], [a, b]) => (u - x) * (b - y) - (v - y) * (a - x)
const onEdge = (a, b, p) => Math.abs(cross(a, b, p)) < 1e-7 &&
  p.every((v, i) => v >= Math.min(a[i], b[i]) && v <= Math.max(a[i], b[i]))

export function validFence(points) {
  const n = points.length
  if (n < 3 || new Set(points.map(String)).size !== n) return false
  for (let i = 0; i < n; i++) {
    const a = points[i], b = points[(i + 1) % n]
    if (onEdge(a, b, points[(i + 2) % n]) || onEdge(a, b, points[(i + n - 1) % n])) return false
    for (let j = i + 2; j < n; j++) {
      if (i === 0 && j === n - 1) continue
      const c = points[j], d = points[(j + 1) % n]
      if (onEdge(a, b, c) || onEdge(a, b, d) || onEdge(c, d, a) || onEdge(c, d, b)) return false
      if (cross(a, b, c) * cross(a, b, d) < 0 && cross(c, d, a) * cross(c, d, b) < 0) return false
    }
  }
  return true
}

export function insideFence(points, p) {
  let inside = false
  for (let i = 0; i < points.length; i++) {
    const a = points[i], b = points[(i + 1) % points.length]
    if (onEdge(a, b, p)) return true
    if ((a[1] > p[1]) !== (b[1] > p[1]) && (cross(a, b, p) > 0) === (b[1] > a[1])) inside = !inside
  }
  return inside
}
