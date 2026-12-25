# SnapSlide
A tool useful for presentations. Created with help of Gemini
@'
# GestureDeck

Webcam hand-gesture and audio-snap controller for presentations, PDFs, and desktop navigation.

## Features
- **SLIDES mode:** Palm swipe right (Next), palm swipe left (Prev), pinch (Next), and high-pass filtered mic snaps (2500 Hz: 1 snap = Next, 2 snaps = Prev).
- **ZOOM mode:** Smooth, ~1/5th-intensity zoom in/out using the thumb (`lm[4]`) and index (`lm[8]`) gap.
- **SCROLL mode:** Hold-to-scroll up/down (Level 1/2 speed) with neutral-center and release stop.
- **MOVE mode:** Adaptive One-Euro cursor steering with spike clamping; quick pinch = click, 1.0s pinch hold = double-click to open.
- **Lock & Mode Cycle:** Hold a closed fist for 3.0s to toggle lock (no auto-unlock); hold thumb-to-pinky for 3.0s (or press `m`) to cycle modes.

## Setup
1. Install dependencies:
   ```bash
   pip install -r requirements.txt
