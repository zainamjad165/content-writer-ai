---
name: "Content Writer AI"
description: "Modern, uncluttered light-mode SaaS design system with deep teal primary accents, crisp neutral borders, and clear two-column workspace hierarchy."
---

## Overview

Content Writer AI is a focused, modern SaaS workspace for marketers, creators, and small-business owners turning product briefs and URLs into ready-to-publish copy and vertical videos. The interface pairs crisp white cards and subtle cool-gray surfaces with a single authoritative deep teal primary accent, replacing long vertical forms with scannable, grouped controls and progressive disclosure.

- **Design Style:** Corporate / Modern — flat, structured, high-clarity SaaS interface using subtle 1px hairline borders, generous whitespace, and clear typographic hierarchy without decorative gradients or heavy shadows.
- **Theme Polarity:** Light mode primary, matching the existing product's bright, high-legibility workspace.

## Colors

A single primary deep teal (`#005C55` / `#0F766E`) anchors all primary actions, active format selections, and focus states. Surfaces step cleanly from cool off-white (`#F7FAF8`) to pure white (`#FFFFFF`) cards and muted slate-tinted containers (`#F1F4F3` / `#EBEFED`) for raw text previews and collapsible drawers.

```yaml
colors:
  brand-indigo: "#4F46E5"
  brand-violet: "#7C3AED"
  brand-cyan: "#06B6D4"
  brand-indigo-deep: "#312E81"
  light:
    primary: "#4F46E5"
    on-primary: "#FFFFFF"
    primary-container: "#4338CA"
    on-primary-container: "#E0E7FF"
    secondary: "#466460"
    on-secondary: "#FFFFFF"
    secondary-container: "#C5E6E1"
    on-secondary-container: "#4A6864"
    tertiary: "#7F4025"
    on-tertiary: "#FFFFFF"
    tertiary-container: "#9C573A"
    on-tertiary-container: "#FFE5DB"
    error: "#BA1A1A"
    on-error: "#FFFFFF"
    error-container: "#FFDAD6"
    on-error-container: "#93000A"
    background: "#F7FAF8"
    on-background: "#181C1C"
    surface: "#F7FAF8"
    surface-dim: "#D7DBD9"
    surface-bright: "#F7FAF8"
    surface-container-lowest: "#FFFFFF"
    surface-container-low: "#F1F4F3"
    surface-container: "#EBEFED"
    surface-container-high: "#E5E9E7"
    surface-container-highest: "#E0E3E1"
    on-surface: "#181C1C"
    surface-variant: "#EEF2FF"
    on-surface-variant: "#3E4947"
    outline: "#6E7977"
    outline-variant: "#BDC9C6"
    inverse-surface: "#2D3130"
    inverse-on-surface: "#EEF1F0"
    inverse-primary: "#80D5CB"
  dark:
    primary: "#80D5CB"
    on-primary: "#003733"
    primary-container: "#0F766E"
    on-primary-container: "#A3FAEF"
    secondary: "#ACCDC8"
    on-secondary: "#173532"
    secondary-container: "#304E4B"
    on-secondary-container: "#9EBFBA"
    tertiary: "#FFB598"
    on-tertiary: "#552007"
    tertiary-container: "#9C573A"
    on-tertiary-container: "#FFE5DB"
    error: "#FFB4AB"
    on-error: "#690005"
    error-container: "#93000A"
    on-error-container: "#FFDAD6"
    background: "#101414"
    on-background: "#E0E3E1"
    surface: "#101414"
    surface-dim: "#101414"
    surface-bright: "#363A39"
    surface-container-lowest: "#0B0F0E"
    surface-container-low: "#181C1C"
    surface-container: "#1C2020"
    surface-container-high: "#262B2A"
    surface-container-highest: "#313635"
    on-surface: "#E0E3E1"
    surface-variant: "#3E4947"
    on-surface-variant: "#BDC9C6"
    outline: "#889391"
    outline-variant: "#3E4947"
    inverse-surface: "#E0E3E1"
    inverse-on-surface: "#2D3130"
    inverse-primary: "#006A63"
```

## Typography

**Alata** gives headings a crisp, geometric SaaS presence, paired with **Instrument Sans** for highly legible form labels, inputs, and platform previews, and **Source Code Pro** for raw copy output, timestamps, and CSV/script blocks.

```yaml
typography:
  display-md:
    fontFamily: "Alata"
    fontSize: 36px
    fontWeight: 400
    lineHeight: 44px
    letterSpacing: -0.5px
  display-md-mobile:
    fontFamily: "Alata"
    fontSize: 28px
    fontWeight: 400
    lineHeight: 34px
    letterSpacing: -0.25px
  headline-lg:
    fontFamily: "Alata"
    fontSize: 24px
    fontWeight: 400
    lineHeight: 32px
    letterSpacing: -0.2px
  headline-md:
    fontFamily: "Alata"
    fontSize: 18px
    fontWeight: 400
    lineHeight: 26px
    letterSpacing: 0px
  headline-sm:
    fontFamily: "Alata"
    fontSize: 16px
    fontWeight: 400
    lineHeight: 22px
    letterSpacing: 0px
  body-lg:
    fontFamily: "Instrument Sans"
    fontSize: 15px
    fontWeight: 400
    lineHeight: 24px
    letterSpacing: 0px
  body-md:
    fontFamily: "Instrument Sans"
    fontSize: 14px
    fontWeight: 400
    lineHeight: 21px
    letterSpacing: 0px
  body-sm:
    fontFamily: "Instrument Sans"
    fontSize: 12px
    fontWeight: 400
    lineHeight: 18px
    letterSpacing: 0.1px
  label-lg:
    fontFamily: "Instrument Sans"
    fontSize: 14px
    fontWeight: 600
    lineHeight: 20px
    letterSpacing: 0px
  label-md:
    fontFamily: "Instrument Sans"
    fontSize: 12px
    fontWeight: 600
    lineHeight: 16px
    letterSpacing: 0.1px
  label-sm:
    fontFamily: "Instrument Sans"
    fontSize: 11px
    fontWeight: 500
    lineHeight: 14px
    letterSpacing: 0.2px
  mono-md:
    fontFamily: "Source Code Pro"
    fontSize: 13px
    fontWeight: 400
    lineHeight: 21px
    letterSpacing: 0px
```

## Layout & Spacing

Desktop workspace uses a **Two-Column Split Grid** inside a max-width `1360px` container (`24px` outer padding, `24px` column gap), keeping the brief builder on the left (`~44%`) and the live output & video builder on the right (`~56%`). Auth views center a single `440px` card over the `surface` canvas. Spacing follows a strict `4px` / `8px` rhythm.

```yaml
spacing:
  gutter-xs: 4px
  gutter-sm: 8px
  gutter-md: 12px
  gutter-lg: 16px
  gutter-xl: 24px
  section: 32px
  page-margin: 24px
```

## Elevation & Depth

Hierarchy relies on **tonal surface stepping** (`surface` → `surface-container-lowest` cards → `surface-container-low` nested sections) and crisp `1px` `outline-variant` borders. Drop shadows are avoided on cards; only floating popovers or active toggles use minimal elevation.

## Shapes

Clean, approachable SaaS corners: `8px` default for inputs, buttons, and format pills; `12px` for grouped cards and preview frames; `9999px` for status pills and account badges.

```yaml
rounded:
  sm: 6px
  DEFAULT: 8px
  md: 12px
  lg: 16px
  full: 9999px
```

## Motion & Micro-interaction

Transitions are crisp and functional: `120ms` ease-out for button hover, tab switches, and border highlights; `200ms` cubic-bezier for collapsible drawers ("More details", "Video Builder"). Nothing loops or animates purely for decoration.

```yaml
motion:
  state-change:
    duration: 120ms
    delay: 0ms
    timingFunction: ease-out
  drawer-toggle:
    duration: 200ms
    delay: 0ms
    timingFunction: cubic-bezier(0.2, 0, 0, 1)
```

## Voice & Content Strategy

- **Tone of voice:** Direct, practical, and plain-spoken. Avoid marketing buzzwords ("Elevate", "Reimagine", "Seamlessly").
- **Capitalisation:** Sentence case for all form labels, helper text, and navigation; Title Case only for proper product/format names ("Video Script", "Full Campaign Pack", "Video Builder").
- **Button and action labels:** Action-oriented verb phrases ("Create Video Script", "Auto-Fill", "Send to Video Builder", "Make the video", "Download the video (.mp4)").

## Components

Component implementations live as individual HTML sticker sheet files in
`components/`. Each file contains the canonical, styled HTML components with
`<!-- COMPONENT: name -->` comment markers. Read each file before use.

- **Button** → `@components/button.html` — `button-primary`, `button-icon`, `button-with-icon`
- **Card** → `@components/card.html` — `card-elevated`, `card-action`, `card-interactive`, `card-interactive-2`
- **Input Field** → `@components/input-field.html` — `input-field-text`, `input-field-icon`
- **Tabs** → `@components/tabs.html` — `tabs-horizontal`, `tabs-with-icon`
- **Typography** → `@components/typography.html` — `typography-display`, `typography-body`, `typography-label`
