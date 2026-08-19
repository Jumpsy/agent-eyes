# Reading a design system

Everything in `design.json` is measured from the live page — `getComputedStyle`
for what rendered, the CSSOM for what was declared. Nothing is inferred from
pixels, so the values are exact rather than approximate.

## Colours

```json
"colors": {
  "all":        [{"value": "#533afd", "count": 87, "roles": ["background", "border"], "sample": "button.Button"}],
  "background": [...], "text": [...], "border": [...]
}
```

Ranked by how many elements use them, so the top entries are the actual brand
palette, not one-off accents. `roles` tells you whether a colour is used as a
surface, as type, or as a border — the same hex often plays several parts, and
copying it into the wrong role is the most common way a clone looks off.

Colours with transparency appear as `#ffffff@0.08`. That is a real value in the
design — an overlay, not a solid — and flattening it to `#ffffff` will visibly
change the result.

**Never eyedrop a screenshot.** JPEG compression and anti-aliasing shift the
values. Use these numbers.

## Typography

`families` is ranked, so the first entry is the body face. `sizes` is the type
scale. `fontFaces` carries the declared families with their weights and source
URLs, and the binaries themselves are downloaded into `assets/fonts/` — that is
how you find out a site uses "Inter Variable" rather than the "Inter" it falls
back to.

## Spacing

`spacing` is the frequency-ranked scale — the handful of steps the design is
genuinely built on (typically something like 4, 8, 12, 16, 24, 32, 48). Sub-pixel
values from rem arithmetic are snapped and merged, and rare one-offs are dropped.

`spacingRaw` keeps every value that was measured, unfiltered, if you need to
prove where a specific number came from.

## Declared tokens

`customProperties` is the site's own CSS variables — `--color-primary`,
`--space-4`, `--radius-lg`. This is the closest you will get to reading their
design file, and it is the most valuable thing in the capture when it exists.

These are recovered even when stylesheets are cross-origin: the browser refuses
`sheet.cssRules` for a CDN-hosted stylesheet, so those files are fetched
separately and parsed. Check `diagnostics.stylesheetsRecovered` to see how much
came back that way. In-page values always win over out-of-band ones, because
they are resolved against the live cascade.

## Cloning a UI faithfully

1. Open the readable full-page slices. Understand the structure first.
2. Open `components/` crops for the pieces you are rebuilding.
3. Take colours, sizes, spacing, and radii from `design.json` — exact values.
4. If `customProperties` exists, mirror their token names. Their system, their
   naming; your clone stays maintainable and obviously faithful.
5. Check `states/` for hover and focus. A clone without them feels dead.
6. Check the mobile shot before you commit to a layout. What looks like a grid
   at 1440 is often a stack at 390, and the breakpoint queries are in
   `design.json → breakpoints`.
7. Use the real assets in `assets/` — their logo, their icons — rather than
   approximating them.
