---
name: Smart Hardware Utility System
colors:
  surface: '#faf9f6'
  surface-dim: '#dbdad7'
  surface-bright: '#faf9f6'
  surface-container-lowest: '#ffffff'
  surface-container-low: '#f4f3f0'
  surface-container: '#efeeeb'
  surface-container-high: '#e9e8e5'
  surface-container-highest: '#e3e2df'
  on-surface: '#1b1c1a'
  on-surface-variant: '#594237'
  inverse-surface: '#2f312f'
  inverse-on-surface: '#f2f1ee'
  outline: '#8d7165'
  outline-variant: '#e1c0b2'
  surface-tint: '#a14000'
  primary: '#a14000'
  on-primary: '#ffffff'
  primary-container: '#f26a1b'
  on-primary-container: '#501c00'
  inverse-primary: '#ffb694'
  secondary: '#555f6b'
  on-secondary: '#ffffff'
  secondary-container: '#d9e3f1'
  on-secondary-container: '#5b6571'
  tertiary: '#52606d'
  on-tertiary: '#ffffff'
  tertiary-container: '#8795a3'
  on-tertiary-container: '#202e39'
  error: '#ba1a1a'
  on-error: '#ffffff'
  error-container: '#ffdad6'
  on-error-container: '#93000a'
  primary-fixed: '#ffdbcc'
  primary-fixed-dim: '#ffb694'
  on-primary-fixed: '#351000'
  on-primary-fixed-variant: '#7b2f00'
  secondary-fixed: '#d9e3f1'
  secondary-fixed-dim: '#bdc7d5'
  on-secondary-fixed: '#121d26'
  on-secondary-fixed-variant: '#3e4853'
  tertiary-fixed: '#d5e4f4'
  tertiary-fixed-dim: '#bac8d7'
  on-tertiary-fixed: '#0f1d28'
  on-tertiary-fixed-variant: '#3a4855'
  background: '#faf9f6'
  on-background: '#1b1c1a'
  surface-variant: '#e3e2df'
typography:
  display-hero:
    fontFamily: Plus Jakarta Sans
    fontSize: 48px
    fontWeight: '800'
    lineHeight: 56px
    letterSpacing: -0.02em
  display-hero-mobile:
    fontFamily: Plus Jakarta Sans
    fontSize: 32px
    fontWeight: '800'
    lineHeight: 40px
    letterSpacing: -0.02em
  headline-xl:
    fontFamily: Plus Jakarta Sans
    fontSize: 36px
    fontWeight: '700'
    lineHeight: 44px
    letterSpacing: -0.02em
  headline-xl-mobile:
    fontFamily: Plus Jakarta Sans
    fontSize: 28px
    fontWeight: '700'
    lineHeight: 36px
    letterSpacing: -0.015em
  headline-lg:
    fontFamily: Plus Jakarta Sans
    fontSize: 28px
    fontWeight: '700'
    lineHeight: 36px
    letterSpacing: -0.015em
  headline-md:
    fontFamily: Plus Jakarta Sans
    fontSize: 22px
    fontWeight: '600'
    lineHeight: 30px
    letterSpacing: -0.01em
  headline-sm:
    fontFamily: Plus Jakarta Sans
    fontSize: 18px
    fontWeight: '600'
    lineHeight: 26px
    letterSpacing: -0.005em
  title-md:
    fontFamily: Plus Jakarta Sans
    fontSize: 16px
    fontWeight: '600'
    lineHeight: 24px
  body-lg:
    fontFamily: Inter
    fontSize: 18px
    fontWeight: '400'
    lineHeight: 28px
  body-md:
    fontFamily: Inter
    fontSize: 15px
    fontWeight: '400'
    lineHeight: 22px
  body-sm:
    fontFamily: Inter
    fontSize: 13px
    fontWeight: '400'
    lineHeight: 18px
  label-lg:
    fontFamily: Inter
    fontSize: 14px
    fontWeight: '600'
    lineHeight: 20px
    letterSpacing: 0.01em
  label-md:
    fontFamily: Inter
    fontSize: 12px
    fontWeight: '500'
    lineHeight: 16px
    letterSpacing: 0.02em
  label-mono-sku:
    fontFamily: Inter
    fontSize: 12px
    fontWeight: '600'
    lineHeight: 16px
    letterSpacing: 0.04em
rounded:
  sm: 0.25rem
  DEFAULT: 0.5rem
  md: 0.75rem
  lg: 1rem
  xl: 1.5rem
  full: 9999px
spacing:
  gutter: 1.25rem
  gutter-desktop: 1.5rem
  margin: 1rem
  margin-tablet: 1.5rem
  margin-desktop: 2.5rem
  space-2xs: 0.25rem
  space-xs: 0.5rem
  space-sm: 0.75rem
  space-md: 1rem
  space-lg: 1.5rem
  space-xl: 2rem
  space-2xl: 3rem
---

## Brand & Style

This design system serves a modern multi-faceted commerce and operations engine built specifically for small-to-medium hardware supply merchants, contractors, tradespeople, and retail homeowners. It bridges high-velocity inventory management (bulk SKUs, technical specifications, plumbing/electrical dimensions) with consumer-facing discovery.

### Design Movement & Aesthetic
- **Tactile Modern Industrial:** Functional utility blended with digital precision. The interface avoids cold corporate minimalism and decorative trends; instead, it relies on structured density, deliberate color accents, and crisp material feedback reminiscent of physical trade tools.
- **Tone & Mood:** Authoritative, dependable, safety-conscious, and approachable. It projects durability and immediate legibility on bright showroom floors, warehouse tablets, or outdoor job sites.
- **Accessibility Anchor:** Rigid WCAG AA compliance across all surfaces. High foreground-to-background contrast ratios ensure legibility under direct sunlight and high-glare environments.

## Colors

The palette draws directly from industrial safety signaling and architectural raw materials: high-visibility safety orange against deep structural charcoal and calibrated neutral foundations.

### Palette Architecture
- **Primary Safety Orange (`#F26A1B`):** The primary focus driver. Used for high-priority calls to action, active tab indicators, key conversion triggers, and promotional badges.
  - *Primary Hover:* `#D95A12` (darkened for pressed and interactive hover states).
  - *Primary Soft Tint:* `#FEEDE3` (surface fill for highlighted items, active navigation backgrounds, and subtle badges).
- **Secondary Charcoal (`#1F2933`):** High-density architectural dark tone. Used for dominant headings, critical data values, dark-themed administrative headers, and primary inverse containers.
- **Slate Text (`#52606D`):** Primary reading color for body copy, specifications, and form labels, balancing strong contrast against white and warm-white surfaces without visual vibration.
- **Muted Text (`#9AA5B1`):** Subordinate metadata, placeholder text, SKU indicators, breadcrumbs, and disabled states.
- **Structural Border (`#E4E7EB`):** Subtle, clean edge definition across all cards, table grids, inputs, and segment dividers.
- **Page Background (`#F7F6F3`):** Warm concrete-tinted canvas that reduces eye strain in high-usage inventory workflows while distinguishing raised white cards.
- **Surface White (`#FFFFFF`):** High-clarity background for editable forms, active data grids, cards, and modal sheets.

### Semantic Tones
- **Success (`#16A34A` / Light `#DCFCE7`):** Stock in-hand, completed orders, online gateway active.
- **Warning (`#F59E0B` / Light `#FEF3C7`):** Low inventory thresholds, partial payment, backorder alerts.
- **Danger (`#DC2626` / Light `#FEE2E2`):** Out of stock, hazardous material indicators, failed transactions, delete actions.
- **Info (`#2563EB` / Light `#DBEAFE`):** Spec sheets, technical blueprints, shipping updates, documentation.

## Typography

Typography pairs geometric approachability with clean data rendering:

- **Display & Headings (Plus Jakarta Sans):** Brings contemporary warmth and geometry to product titles, storefront hero banners, and CRM section headers. Tight letter-spacing prevents visual drift in large names.
- **Body & Data Tables (Inter):** Highly legible tabular numerals and neutral grotesk proportions ideal for technical specifications (e.g., `220V / 16A`, `1/2" NPT`, `150 PSI`), catalog descriptions, CRM order logs, and POS calculations.
- **Data Rendering Rules:** All SKU codes, serial numbers, stock quantities, and dimensional specs must activate tabular figures (`font-variant-numeric: tabular-nums`) to ensure vertical alignment across inventory grids.

## Layout & Spacing

The layout is built on an adaptable 8pt vertical cadence paired with a 12-column responsive grid.

### Layout Mechanics
- **Storefront Experience:** Fixed maximum container width of `1280px` on desktop with centered balance, allowing breathing room for high-volume catalog discovery.
- **Admin CRM & POS:** Full-width fluid dashboard canvas with a persistent 260px collapsible sidebar, allowing maximum data density for complex tables, order pipelines, and warehouse picking lists.
- **Column Architecture:**
  - **Mobile (< 640px):** 4 columns, `margin: 1rem`, `gutter: 1rem`. Bottom action sheets and sticky mobile checkout bars anchor touch workflows.
  - **Tablet (640px – 1024px):** 8 columns, `margin: 1.5rem`, `gutter: 1.25rem`. Sidebar folds to an icon rail; dual-column product cards.
  - **Desktop (> 1024px):** 12 columns, `margin: 2.5rem`, `gutter: 1.5rem`. Full specification matrices, filter sidebars, and split CRM panels.

## Elevation & Depth

Visual hierarchy emphasizes flat structural clarity over heavy drop shadows to preserve performance and prevent eye fatigue during prolonged POS use.

### Elevation Layers
- **Ground (`0px`):** `#F7F6F3` page background canvas.
- **Level 1 (Default Surfaces & Cards):** `#FFFFFF` surface bordered by a crisp `1px solid #E4E7EB`. Used for product tiles, list rows, form containers, and data widgets. Shadow is omitted or feather-weight: `0 1px 2px rgba(31, 41, 51, 0.04)`.
- **Level 2 (Hover & Popovers):** Used when hovering catalog cards or opening light dropdown menus: `0 4px 12px -2px rgba(31, 41, 51, 0.08)`, border changes to `#D2D6DC`.
- **Level 3 (Sticky Nav & Drawers):** Cart drawer, warehouse picking sheets, side panels: `0 8px 24px -4px rgba(31, 41, 51, 0.12)`.
- **Level 4 (Modals & Alerts):** System dialogs, dangerous action alerts, image zooms: `0 16px 36px -6px rgba(31, 41, 51, 0.18)` over a dim backdrop of `#1F2933` with `40%` opacity.

## Shapes

The geometric framework balances utilitarian precision with accessible ergonomics:

- **Interactive Components (Buttons, Form Inputs, Dropdowns):** `8px` (`0.5rem`). Conveys sturdy, industrial solidity without sharp, aggressive corners.
- **Containers & Structural Cards:** `12px` (`0.75rem`). Creates distinct, friendly boundaries for product listings and data widgets without wasting whitespace.
- **Overlays (Modals, Slide-over Drawers):** `16px` (`1rem`). Provides smooth, modern containment for elevated user contexts.
- **Status Indicators & Badges:** Full pill (`9999px`). Provides maximum visual separation between structural product shapes and variable metadata tags (e.g., "In Stock", "12V Cordless", "Free Shipping").

## Components

### Buttons
- **Primary:** Solid `#F26A1B` with white text (`label-lg`), height `42px`, border radius `8px`, horizontal padding `20px`. Hover state: `#D95A12`. Focus ring: `3px solid #FEEDE3`, offset by `1px solid #F26A1B`. Active/pressed: `#B9490C`.
- **Secondary:** Charcoal `#1F2933` surface with white text for critical admin actions or alternate CTAs. Hover: `#12181F`.
- **Outline / Utility:** White background, `1px solid #E4E7EB`, text `#1F2933`. Hover: background `#F7F6F3`, border `#9AA5B1`. Used for filters, bulk downloads, and secondary catalog triggers.
- **Ghost:** Transparent background with `#52606D` text. Hover: `#FEEDE3` background with `#F26A1B` text.

### Inputs & Selects
- Height `40px`, border radius `8px`, background `#FFFFFF`, border `1px solid #E4E7EB`.
- Text styled in `body-md` (`#1F2933`), placeholder in `#9AA5B1`.
- Focused state: border `#F26A1B` with box-shadow ring `0 0 0 3px #FEEDE3`.
- Technical variant includes monospaced numeric spinners and unit labels (e.g., `mm`, `kW`, `gauge`) locked in the right field edge with a muted `#9AA5B1` background.

### Cards
- **Product Storefront Card:** Surface `#FFFFFF`, border `1px solid #E4E7EB`, border radius `12px`, padding `16px`. Displays an aspect-ratio-locked `1:1` product thumbnail, uppercase category label (`label-mono-sku`), title in `title-md`, prominent bold price in `#1F2933`, and stock badge. Hover initiates a transition to Level 2 elevation with a subtle border tint to `#D2D6DC`.
- **Admin Stat Card:** High-contrast key metric (`display-hero-mobile`) paired with a pill badge for percentage changes, set inside a `12px` rounded card with `20px` internal padding.

### Chips & Badges
- **Status Pills:** Pill radius (`9999px`), padding `4px 10px`, font size `12px`, font weight `600`.
  - *In Stock:* Background `#DCFCE7`, text `#16A34A`.
  - *Low Stock / Backorder:* Background `#FEF3C7`, text `#B45309`.
  - *Out of Stock:* Background `#FEE2E2`, text `#DC2626`.
- **Specification Chips:** Background `#F7F6F3`, border `1px solid #E4E7EB`, text `#52606D`. Hoverable for quick filter toggling.

### Checkboxes & Radios
- Size `18px`, border `1.5px solid #9AA5B1`, border radius `4px` (checkbox) or `9999px` (radio).
- Checked state: background `#F26A1B`, border `#F26A1B` with white checkmark icon or center dot. Focus ring: `#FEEDE3`.

### Data Tables (CRM & Inventory)
- Header row: background `#F7F6F3`, text `label-md` (`#52606D`), uppercase, border bottom `1px solid #E4E7EB`.
- Row height: `48px` (standard) or `36px` (dense stock mode). Alternate rows keep `#FFFFFF` with hover color `#FBFBFA`.
- Numerical specifications (SKU, quantity, cost) must always align right; product titles and statuses align left.