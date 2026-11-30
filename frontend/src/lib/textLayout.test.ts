import { describe, expect, it } from 'vitest'
import fixture from './__fixtures__/layout.json'
import { Measurer, layoutText } from './textLayout'
import { formatCertNumber, substitute, tokensIn } from './fields'

describe('text layout parity with the PDF renderer (backend/app/textlayout.py)', () => {
  for (const [i, c] of (fixture as any[]).entries()) {
    it(`case ${i}: ${c.text.slice(0, 30)}`, () => {
      const lay = layoutText(c.el, c.text, new Measurer(c.metrics))
      expect(lay.fontSize).toBeCloseTo(c.expected.fontSize, 6)
      expect(lay.overflow).toBe(c.expected.overflow)
      expect(lay.lines.map((l) => l.text)).toEqual(c.expected.lines.map((l: any) => l.text))
      lay.lines.forEach((l, j) => {
        expect(l.x).toBeCloseTo(c.expected.lines[j].x, 6)
        expect(l.baseline).toBeCloseTo(c.expected.lines[j].baseline, 6)
        expect(l.gap).toBeCloseTo(c.expected.lines[j].gap, 6)
      })
    })
  }
})

describe('fields', () => {
  it('finds and normalises tokens', () => {
    expect(tokensIn('Hi {name}, IC {IC_NUMBER} {Course Name}')).toEqual(['NAME', 'ID_NUMBER', 'COURSE_NAME'])
  })
  it('substitutes and reports missing', () => {
    const missing: string[] = []
    expect(substitute('{NAME} – {VENUE}', { NAME: 'ALI' }, missing)).toBe('ALI – ')
    expect(missing).toEqual(['VENUE'])
  })
  it('formats certificate numbers', () => {
    expect(formatCertNumber('CYTRON-WS-{YYYY}-{SEQ}', 7, 3, 2026)).toBe('CYTRON-WS-2026-007')
    expect(formatCertNumber('{PREFIX}{SEQ}-{YY}', 12, 4, 2026, 'IRIV-')).toBe('IRIV-0012-26')
  })
})

import { parseFirstCertId } from './fields'
describe('certificate ID parsing', () => {
  it('derives pattern, start and digits from the first ID', () => {
    expect(parseFirstCertId('CERT-2026-0042')).toEqual({ format: 'CERT-2026-{SEQ}', start: 42, digits: 4 })
    expect(parseFirstCertId('A/2026/015-B')).toEqual({ format: 'A/2026/{SEQ}-B', start: 15, digits: 3 })
    expect(parseFirstCertId('101')).toEqual({ format: '{SEQ}', start: 101, digits: 3 })
    expect(parseFirstCertId('NO-DIGITS')).toBeNull()
  })
})
