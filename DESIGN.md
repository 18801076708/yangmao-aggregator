---
version: alpha
name: Gummed Prattle
description: "A light, warm iOS style built from hand-cut coloured paper speech bubbles on a pale blue-grey page. Words are the pictures: quotes are set huge inside slightly crooked bubbles in tomato, butter, sky or pink, and the typeface itself changes with one attribute of the speaker, from fat rounded black to a calm serif. Navy #16234A handles all text and actions."
colors:
  primary: "#16234A"
  accent: "#E5432B"
  light:
    canvas: "#E8EFF4"
    ink: "#16234A"
    secondary: "#55618A"
    tomato: "#E5432B"
    butter: "#FFCB42"
    sky: "#93C8F2"
    pink: "#FFB3C6"
    tomato-lit: "#EB5B44"
    butter-lit: "#FFD15E"
    sky-lit: "#9ECEF4"
    pink-lit: "#FFBBCC"
    on-tomato: "#FFFFFF"
    on-ink: "#FFFFFF"
    grid: "#16234A1A"
    paper-shadow: "#16234A38"
    strip-shadow: "#16234A33"
typography:
  quote-full: { fontFamily: SF Pro Rounded, fontSize: 58px, fontWeight: 900, lineHeight: 1.19 }
  quote-hero: { fontFamily: SF Pro Rounded, fontSize: 46px, fontWeight: 900, lineHeight: 1.19 }
  voice-1: { fontFamily: SF Pro Rounded, fontSize: 34px, fontWeight: 900, lineHeight: 1.19 }
  voice-2: { fontFamily: SF Pro Rounded, fontSize: 25px, fontWeight: 700, lineHeight: 1.19 }
  voice-3: { fontFamily: SF Pro, fontSize: 23px, fontWeight: 600, lineHeight: 1.19 }
  voice-4: { fontFamily: New York, fontSize: 23px, fontWeight: 500, lineHeight: 1.19 }
  title: { fontFamily: SF Pro Rounded, fontSize: 28px, fontWeight: 800, lineHeight: 1.19 }
  section: { fontFamily: SF Pro Rounded, fontSize: 22px, fontWeight: 800, lineHeight: 1.19 }
  nav-title: { fontFamily: SF Pro, fontSize: 17px, fontWeight: 600, lineHeight: 1.2 }
  body: { fontFamily: SF Pro, fontSize: 17px, fontWeight: 400, lineHeight: 1.31 }
  button: { fontFamily: SF Pro, fontSize: 17px, fontWeight: 600, lineHeight: 1.0 }
  subtitle: { fontFamily: SF Pro, fontSize: 16px, fontWeight: 400, lineHeight: 1.2 }
  attribution: { fontFamily: SF Pro, fontSize: 15px, fontWeight: 400, lineHeight: 1.2 }
  strip-label: { fontFamily: SF Pro Rounded, fontSize: 15px, fontWeight: 900, lineHeight: 1.0 }
  bar-value: { fontFamily: SF Pro Rounded, fontSize: 14px, fontWeight: 700, lineHeight: 1.2 }
  annotation: { fontFamily: SF Pro, fontSize: 14px, fontWeight: 400, lineHeight: 1.2 }
  axis: { fontFamily: SF Pro, fontSize: 13px, fontWeight: 400, lineHeight: 1.2 }
rounded:
  bubble: 14px
  bubble-tail: 2px
  strip: 0px
  bar: 0px
  pill: 9999px
spacing:
  margin: 20px
  bubble-padding: 18px
  bubble-padding-vertical: 15px
  bubble-padding-hero: 24px
  bubble-gap: 12px
  corner-drift: 5px
  tail: 22px
  tail-hero: 34px
  tail-full: 42px
  strip-height: 28px
  strip-pitch: 36px
  bar-gap: 8px
  play-button: 46px
---

# Design System: Gummed Prattle (iOS)

All dimensions are iOS points (front matter writes `px`; 1px = 1pt). Reference device: iPhone 17 Pro, 402pt wide. Light mode is the only look. Translucent tokens are written as `#RRGGBBAA`.

## 1. Visual Theme & Atmosphere

Gummed Prattle is a scrapbook page where the clippings are sentences. The page is a cool, pale blue-grey (`#E8EFF4`). On it sit speech bubbles that look cut from coloured craft paper with real scissors: straight edges, none quite level, a sharp little tail, a hairline of shadow where the paper lifts.

There are no photos, avatars or illustrations. **The words are the picture**, so they are set very large, and a single short line can fill half a screen.

The signature idea is **lettering that carries meaning**. Pick one ordered attribute of whoever or whatever is speaking, such as age, skill level, seniority or how long ago it was, and split it into four steps. The first step is fat, round and loud; the last is a composed serif. A reader scrolling the list can feel the change before reading a label.

**Key Characteristics:**

- Pale blue-grey page `#E8EFF4` with flat cut-paper bubbles in tomato, butter, sky and pink
- Bubble corners drift 0–5pt off square; three fixed variants rotate through a list
- Four-step type ladder: rounded black → rounded bold → SF Pro semibold → New York serif medium
- Quotes at 23–58pt; everything else stays at 28pt or below
- Navy `#16234A` for text, icons and the one filled action; no coloured buttons
- Two contributors take opposite sides, as in a conversation
- Paper strips as timeline bars; a zigzag torn end means "still going"
- Shadows so tight (1.5pt) that paper lies on the page rather than floating

## 2. Color Palette & Roles

### Ink

- **Navy** `#16234A`: titles, text on butter, sky and pink, icons, the filled button, playback bars.
- **Slate blue** `#55618A`: attributions, subtitles, notes, axis labels.
- **White**: text on tomato and on navy only.

### Paper

- **Tomato** `#E5432B`: the featured quote. One per screen, always with white lettering of 46pt or more.
- **Butter** `#FFCB42` and **Sky** `#93C8F2`: the two standing identity colours, one per person or category. The same pair colours charts.
- **Pink** `#FFB3C6`: an occasional third paper for variety in long lists. It carries no meaning in charts.
- Each bubble has a faint sheen: colour + 10% white at the top-left corner, reaching the pure colour at the centre. Tomato `#EB5B44` → `#E5432B`, Butter `#FFD15E` → `#FFCB42`, Sky `#9ECEF4` → `#93C8F2`, Pink `#FFBBCC` → `#FFB3C6`. The full-screen quote is flat tomato.

### Lines and shadow

- **Grid**: navy at 10%, 1pt.
- **Bubble shadow**: navy at 22%, radius 1.5, y 1.5. **Strip shadow**: navy at 20%, radius 1, y 1. There are no other content shadows.

Contrast: Navy on Canvas 13.2:1; Slate blue on Canvas 5.2:1; Navy on Butter 10.1:1, on Pink 9.1:1, on Sky 8.6:1; White on Navy 15.3:1. White on Tomato is 4.1:1 (3.6:1 on the lightest corner), which passes for large type only, so never set small white text on tomato. Butter (1.3:1) and Sky (1.5:1) barely separate from the page, so use them as large fills with navy labels, never as text or thin lines.

## 3. Typography & Hierarchy

| Role | Font | Size | Weight | Tracking | Use |
|---|---|---|---|---|---|
| Quote, full | SF Pro Rounded | 58pt | 900 | 0 | Detail screen quote, about 69pt line pitch |
| Quote, hero | SF Pro Rounded | 46pt | 900 | 0 | Featured bubble, about 55pt line pitch |
| Voice 1 | SF Pro Rounded | 34pt | 900 | 0 | First step of the ladder, in lists |
| Voice 2 | SF Pro Rounded | 24–25pt | 700 | 0 | Second step |
| Voice 3 | SF Pro | 23pt | 600 | 0 | Third step |
| Voice 4 | New York | 23pt | 500 | 0 | Final step, the system serif |
| Title | SF Pro Rounded | 28pt | 800 | 0 | Screen headline, period headings in lists |
| Section | SF Pro Rounded | 22pt | 800 | 0 | Second chart, speaker name on detail |
| Nav title / button | SF Pro | 17pt | 600 | 0 | Inline bar title, action labels |
| Body | SF Pro | 17pt | 400 | 0 | Context paragraph, line spacing 2, Slate blue |
| Subtitle | SF Pro | 16pt | 400 | 0 | Line under a headline |
| Attribution | SF Pro | 15pt | 400 | 0 | Name and step under a bubble |
| Strip label | SF Pro Rounded | 15pt | 900 | 0 | Word printed on a timeline strip |
| Annotation / axis | SF Pro | 14pt / 13pt | 400 | 0 | Notes beside strips; axis numbers |

Principles: the ladder applies only to the quoted content; interface text never changes voice. When the step goes down in volume, the size goes down too. Leave natural leading. Use sentence case everywhere, no tracked capitals. Headlines are plain spoken sentences.

## 4. Component & Surface Craft

- **Cut bubble**: a polygon with four drifting corners rounded at 14pt and a tail with 2pt tips, filled as one shape. The tail grows from the bottom edge near the speaker's side. Measured from that side, its base spans 34–64pt and its tip lands at 24pt, 22pt below the body. Mirror it for the right-hand side.
- **Corner drift** (inset from the true corner, x / y, in pt). Rotate the variants so neighbours differ:

| Variant | Top left | Top right | Bottom right | Bottom left |
|---|---|---|---|---|
| A | 0 / 5 | 2 / 0 | 4 / 1 | 0 / 2 |
| B | 4 / 0 | 0 / 3 | 0 / 5 | 3 / 0 |
| C | 2 / 3 | 4 / 0 | 1 / 0 | 0 / 4 |

- **Bubble padding**: 18pt sides, 15pt top and bottom, plus the tail height below. The hero uses 24pt sides, 20pt vertical and a 34pt tail.
- **Attribution**: 15pt Slate blue, 3–5pt below the tail and 6pt in from the bubble edge. On the hero it tucks up beside the tail, indented 76pt.
- **Full-screen quote**: the same bubble scaled until its top and sides leave the screen (it overhangs each side by 6pt and starts above the top edge). Only its bottom edge and 42pt tail stay visible. Text sits on the 20pt margin with 66pt from the last line to the tail tip.
- **Timeline strip**: 28pt high, square corners, edges 1–1.5pt out of true, 9pt leading inset for the label. A finished strip has a straight right end. An ongoing one ends in four zigzag teeth, 6pt deep.
- **Playback row**: 46pt navy disc with a 17pt white glyph, then 3.5pt navy capsules 3.5pt apart and 3–28pt tall, then a monospaced duration at the right edge.
- **Bars**: standard system Liquid Glass. White glass groups secondary icons; one navy prominent glass pill holds the main action. Navy tint throughout, never a paper colour.

## 5. Layout, Spacing & Rhythm

- 20pt margin on every screen; bubbles hug their text and rarely reach full width.
- Home: 28pt headline, one hero bubble 14pt below it, then two smaller bubbles side by side, 12pt apart, the right one dropped 14pt so the pair looks placed by hand. The rest stays empty above the bottom bar.
- List: period headings at 28pt (10pt above, 8pt below), then bubbles 226–262pt wide, alternating left and right by contributor with matching tail direction. 8pt after each attribution. No dividers.
- Statistics: finding headline, one-line subtitle, strip timeline 16pt below, legend, then a second section after 26pt.
- Detail: quote fills roughly the top half. Below: 22pt name, short context, playback row 18pt later. Actions stay in the bottom bar.
- Navigation is a stack without a tab bar; the bottom toolbar changes with each screen.

## 6. Data, Media & Interactive States

- **Span chart**: one row per item at a 36pt pitch; x is an ordered scale such as age, week or version. The item name is printed on the strip. What it became, or its status, follows 8pt to the right in Slate blue on a canvas-coloured backing, so grid lines do not cross the words.
- **Grid**: vertical 1pt lines only, at whole units; labels below in 13pt, with the unit named only on the first.
- **Stacked columns**: square blocks, 2pt between the two identity colours, 8pt between columns. Totals above in 14pt rounded bold, categories below. No y axis.
- **Legend**: 18 × 12pt square swatch, 7pt from a 14pt medium label.
- **Filter**: text items in one glass capsule; the active one is semibold, the rest regular. No colour change.
- **Open versus finished**: always shown by the torn or straight end, never by opacity or a badge.
- **Media**: audio is welcome as a plain navy waveform. Photos and emoji are not part of the language.

## 7. Do's & Don'ts

**Do**

- Tie the four type voices to one real, ordered attribute and apply them without exception.
- Set quotes as large as the bubble allows and keep each one short.
- Let bubbles be crooked by a few points and vary the variant between neighbours.
- Keep butter and sky bound to the same person or category in lists and charts.
- Use navy for every action.

**Don't**

- Don't rotate whole bubbles or tilt the text; only the edges are uneven.
- Don't use perfect rounded rectangles, outlines or soft floating shadows.
- Don't put more than one tomato bubble on a screen, or set small white text on it.
- Don't mix voices inside one quote or use them for interface labels.
- Don't add avatars, photos, stickers or paper textures.
- Don't use a paper colour for buttons, links or selection.
