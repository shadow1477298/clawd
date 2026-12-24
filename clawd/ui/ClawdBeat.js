.pragma library
// Finds the beat of a song in cava's bars, for Clawd to dance to (ClawdPet.qml).
// Hits (bars that jump up) are kept for six seconds. Twice a second it looks how far apart they repeat, and where the
// beat falls; in between it counts on, so he keeps time through a quiet passage.
var STEP = 20, KEEP = 300                   // one slot = 20 ms

function start() { return { last: null, hits: [], first: 0, looked: 0, period: 0, rival: 0, next: 0, heard: 0 } }

// one line of bars at `now` (ms). Returns when the next beat comes (ms), 0 while there is none.
function feed(s, bars, now) {
  let hit = 0, loud = 0
  for (let i = 0; i < bars.length; i++) {
    const v = Math.log(1 + bars[i] / 40)
    loud += bars[i]
    if (s.last) hit += Math.max(0, v - s.last[i]) * (i < 3 ? 2 : 1)       // the drums are low
    if (s.last) s.last[i] = v
  }
  if (!s.last) { s.last = bars.map(v => Math.log(1 + v / 40)); s.first = now }
  if (loud > 0) s.heard = now
  if (now - s.heard > 1500) { const heard = s.heard; Object.assign(s, start()); s.heard = heard; return 0 }
  const slot = Math.floor((now - s.first) / STEP)
  while (s.hits.length <= slot) s.hits.push(0)
  s.hits[slot] = Math.max(s.hits[slot], hit)
  if (s.hits.length > KEEP) { const cut = s.hits.length - KEEP; s.hits.splice(0, cut); s.first += cut * STEP }
  if (s.hits.length >= 125 && now - s.looked > 500) { s.looked = now; look(s, now) }
  if (!s.period) return 0
  while (s.next < now) s.next += s.period
  return s.next
}

function look(s, now) {
  const n = s.hits.length, mean = s.hits.reduce((a, b) => a + b, 0) / n
  const h = s.hits.map((v, i) => ((s.hits[i - 1] || 0) + 2 * v + (s.hits[i + 1] || 0)) / 4 - mean)
  const same = lag => {
    const l = Math.floor(lag), f = lag - l
    let sum = 0
    for (let i = l + 1; i < n; i++) sum += h[i] * (h[i - l] * (1 - f) + h[i - l - 1] * f)
    return sum / (n - l - 1)
  }
  // 75 to 170 a minute, best near 115: what feels like dancing. Two and four beats must repeat as well.
  let best = 0, period = 0
  const score = p => (same(p) + same(2 * p) + (4 * p < n * 0.7 ? same(4 * p) : 0)) * Math.exp(-0.5 * Math.pow(Math.log2(p * STEP / 520) / 0.7, 2))
  for (let p = 17.6; p <= 40; p += 0.1) { const v = score(p); if (v > best) { best = v; period = p * STEP } }
  if (!period) return
  // one odd look doesn't change his step
  if (s.period && Math.abs(period / s.period - 1) > 0.05 && Math.abs(period / s.rival - 1) > 0.05) { s.rival = period; period = s.period }
  else s.rival = period
  // where the beat falls: the offset whose slots hold the most, the latest ones counting most
  let top = -Infinity, at = 0
  const step = period / STEP
  for (let o = 0; o < step; o += 0.5) {
    let sum = 0
    for (let i = n - 1 - o, w = 1; i >= 0; i -= step, w *= 0.93) sum += w * h[Math.round(i)]
    if (sum > top) { top = sum; at = o }
  }
  const beat = s.first + (n - 1 - at + 0.5) * STEP
  let next = beat + Math.ceil((now - beat) / period) * period
  if (s.next) {                                  // drift towards it, unless it is far off
    const off = ((next - s.next) % period + 1.5 * period) % period - period / 2
    if (Math.abs(off) < period * 0.2) next = s.next + off * 0.5
  }
  s.period = period; s.next = next
}
