---
name: "portal-page-look"
description: "Use before drawing or building any new page, prototype or mock-up for the atomic HR client portal, so it looks like the Opportunity Brief, candidate profile and prep guide, and feels clickable."
---

# Portal page look

Tania has had to repeat this many times: a new page must look like the Opportunity Brief (OB), the candidate profile and the interview prep guide, and it must feel interactive, clickable and easy to understand. Never static, never a generic dashboard.

## 1. Read the real styles first

Before drawing anything, open the real files in `atomic-client-portal` and copy from them. Do not work from memory.

- `app/templates/public/brief/styles.html` (the OB)
- `app/templates/public/_prep_css.html` (the prep guide)
- the candidate profile templates and the design tokens they load

If the page lives on the team side, it may load League Spartan and Outfit on top of the team fonts, as `internal/role_insights.html` does.

## 2. State the job first

Write one sentence: who opens this page and what they decide or do there. Structure the page around that job (decisions, not data). If a block does not help the job, cut it. Show this sentence with the first picture.

## 3. The look

- White page. Black and white with Purple `#9140B0` and Yellow `#F2C050` as accents.
- Headings in League Spartan 800, tight letter spacing (about -0.025em). Body in Outfit, 16px, line height 1.55.
- Small uppercase eyebrow above each section, starting with a purple ✳.
- A heading is a full sentence with ONE purple word or phrase and a period. Example: "Only 1 of 77 shows everything."
- Yellow marker underline for the one phrase to stress in body text.
- Lilac callout (`#f1e6f6`, radius 24 to 28) with a large faint ✳ watermark, for the "So what" line.
- One black hero card (radius 28) for the things to decide or do.
- Cards with a 1px `#dddde1` border and radius 16.
- Each box gets its own icon in a tinted circle (green, blue, pink, amber tints). Line icons, never emojis.
- Black pill buttons. Sentence case everywhere.

## 4. It must be clickable

- Every number opens or changes something: a switch, a slider, a card that opens a pane, a dot that names what is behind it.
- Let the reader try a change and see the result at once (switch a requirement off, drag a budget).
- Lead each block with the insight in one sentence. Details sit underneath, opened on a tap.
- Hover and pressed states on everything that can be pressed.
- Build the first version as a clickable prototype Artifact, not a flat picture, unless she asks for a picture.

## 5. Never

- Stripes, grey divider lines, large empty space, sparkles, ALL CAPS text, chat bubbles, off-brand blue, pastel fills as decoration, saturated colour blocks.
- Emojis as icons.
- The same information twice, extra clicks, tabs that hide things, walls of text.
- Fake or generic example content. Use real numbers from a real search, and say where each number comes from.
- A layout copied from another product. Take the idea, then do better.
- English level codes such as C1 or C2 on anything a client sees.
- Names, employers, contact details or quotes tied to a person on a client page. Totals only.

## 6. Words

- Plain words and full sentences. No em-dashes, no arrow chains, no jargon.
- Page parts must be general, so they work for any role. Nothing specific to one role or one candidate in the structure.
- Frameworks used to think (for example a psychology model) stay behind the scenes. The page shows plain names.
- Contractors never see the word "benefits".

## 7. Checks before showing her

1. Render at 1280 and 390 wide, in the real styles, and look at both pictures yourself.
2. No script errors on the page.
3. Put it next to the OB or prep guide: same fonts, same heading shape, same callout, same pills?
4. Can each block be pressed, and does something useful happen?
5. Does the first screen say what the reader has to decide?
6. Send one short post with the link. One picture set, not several.
