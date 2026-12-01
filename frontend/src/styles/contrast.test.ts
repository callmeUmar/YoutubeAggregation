/// <reference types="node" />
/** Guards the WCAG AA contrast decisions recorded in tokens.css. */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';

// Read from disk: the test config disables CSS processing, so CSS imports are empty here.
const read = (path: string) => readFileSync(resolve(process.cwd(), path), 'utf8');
const css = read('src/styles/tokens.css');
const components = read('src/components/components.css');

const rootBlock = css.slice(0, css.indexOf('}'));

function token(name: string): { light: string; dark: string } {
  const match = rootBlock.match(new RegExp(`--${name}:\\s*([^;]+);`));
  if (!match) throw new Error(`--${name} not found in the first :root block`);
  const value = match[1]!.trim();
  const pair = value.match(/^light-dark\(\s*(#[0-9a-f]{6})\s*,\s*(#[0-9a-f]{6})\s*\)$/i);
  if (pair) return { light: pair[1]!, dark: pair[2]! };
  if (/^#[0-9a-f]{6}$/i.test(value)) return { light: value, dark: value };
  throw new Error(`--${name}: unsupported value ${value}`);
}

function luminance(hex: string): number {
  const channel = (i: number) => {
    const c = parseInt(hex.slice(i, i + 2), 16) / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * channel(1) + 0.7152 * channel(3) + 0.0722 * channel(5);
}

function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x) as [number, number];
  return (hi + 0.05) / (lo + 0.05);
}

const PAIRS: ReadonlyArray<[text: string, fill: string, minimum: number, why: string]> = [
  ['on-good', 'good', 4.5, '"Loved it" pill text'],
  ['on-meh', 'meh', 4.5, '"Meh" pill text'],
  ['on-bad', 'bad', 4.5, '"Not a fan" pill text'],
  ['on-redink', 'redink', 4.5, 'smaller red buttons (16px label)'],
  ['on-red', 'red', 3, 'the 19px bold "Start analyzing" CTA (large text)'],
  ['good-text', 'chip', 4.5, 'figure-tile change text (good)'],
  ['bad-text', 'chip', 4.5, 'figure-tile change text (bad)'],
  ['mute', 'bg', 4.5, 'muted text'],
  ['mute', 'chip', 4.5, 'tile labels'],
  ['redink', 'bg', 4.5, 'Edit links and step errors'],
];

describe('token contrast (WCAG AA)', () => {
  it.each(PAIRS)('--%s on --%s ≥ %s:1 (%s)', (text, fill, minimum) => {
    for (const theme of ['light', 'dark'] as const) {
      expect(contrast(token(text)[theme], token(fill)[theme]), `${theme} theme`).toBeGreaterThanOrEqual(minimum);
    }
  });

  it('keeps the CTA label large enough for the 3:1 rule (19px bold)', () => {
    expect(components).toMatch(/\.btn--cta\s*\{[^}]*font-size:\s*19px/);
    expect(components).toMatch(/\.btn\s*\{[^}]*font-weight:\s*700/);
  });
});
