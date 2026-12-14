# Frontend dependencies

Static copies allow the browser to load the interface, motion and Markdown renderer from the same origin. Each library retains its original notices.

- GSAP 3.15.1 includes core, ScrollTrigger and DrawSVGPlugin. The files match the versions bundled with PSStats.
- Marked 15.0.12 comes from the existing pinned jsDelivr distribution. The script tag verifies the same SHA-384 integrity digest.
- Fontsource variable @fontsource-variable/hanken-grotesk 5.3.1 and @fontsource-variable/noto-sans-sc 5.3.2 supply the existing Hanken Grotesk and Noto Sans SC families. Each folder contains the published index.css, normal weight-axis WOFF2 slices and SIL Open Font License. The browser requests the ranges it needs. The custom Shuei title artwork remains in static/assets.
