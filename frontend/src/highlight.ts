export interface Segment {
  text: string
  line: number | null
}

/** Splits the message where each order line was read from, so the two can be linked on screen. */
export function segments(source: string, lines: { source_text: string }[]): Segment[] {
  const found: { start: number; end: number; line: number }[] = []
  lines.forEach(({ source_text }, line) => {
    if (!source_text) return
    let start = source.indexOf(source_text)
    // Skip places another line already uses: "2 azeite" can appear twice.
    while (start >= 0 && found.some((f) => start < f.end && f.start < start + source_text.length)) {
      start = source.indexOf(source_text, start + 1)
    }
    if (start >= 0) found.push({ start, end: start + source_text.length, line })
  })
  found.sort((a, b) => a.start - b.start)

  const result: Segment[] = []
  let position = 0
  for (const { start, end, line } of found) {
    if (start > position) result.push({ text: source.slice(position, start), line: null })
    result.push({ text: source.slice(start, end), line })
    position = end
  }
  if (position < source.length) result.push({ text: source.slice(position), line: null })
  return result
}
