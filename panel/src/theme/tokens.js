// Elora colour tokens: the single source for the MUI theme (Mui.js) and, through CSS custom
// properties injected there, for plain CSS in index.css.
//
// Strategy (operations panel): a quiet neutral canvas, with the brand purple reserved for action,
// focus and the current selection. Status colours carry meaning only.

export const tokens = {
  // Brand
  primary: '#7635DC', // on white 6.1:1; white text on it 6.1:1
  primaryDark: '#5B23B5', // hover/pressed
  primarySoft: '#B99BEF', // second data series; never text
  primaryTint: '#F1EBFC', // selected rows, quiet fills

  // Surfaces
  canvas: '#F7F6FA', // page background, a breath of the brand hue
  surface: '#FFFFFF', // cards, drawer, menus
  subtle: '#F1F0F5', // unselected pill track, inactive fills
  border: '#E6E4EC',

  // Text
  ink: '#1C1530', // primary text, 17:1 on white
  inkMuted: '#637381', // secondary text and nav labels, 4.9:1 on white

  // Status (text-safe on white)
  error: '#C62828', // 5.6:1
  errorStrong: '#B71D18', // 6.2:1, small text
  success: '#118D57', // 4.6:1
  warning: '#B76E00', // 4.5:1
  info: '#006C9C' // 5.6:1
};

// Mirrored as CSS custom properties so index.css never repeats a hex value.
export const cssVars = {
  '--elora-primary': tokens.primary,
  '--elora-primary-dark': tokens.primaryDark,
  '--elora-primary-tint': tokens.primaryTint,
  '--elora-canvas': tokens.canvas,
  '--elora-surface': tokens.surface,
  '--elora-subtle': tokens.subtle,
  '--elora-border': tokens.border,
  '--elora-ink': tokens.ink,
  '--elora-ink-muted': tokens.inkMuted
};
