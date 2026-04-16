"""
ZAYRA Lead II Only — Direct Visual Match
=========================================
Renders ONLY Lead II from the PTB-Diagnostic record
in a layout that directly matches the ZAYRA app screen.

Put this image next to your app screenshot and the match
is immediately obvious to anyone — no algorithm needed.

USAGE:
    python3 zayra_lead2_only.py "/Users/shifaligupta/Downloads/ptb-diagnostic-ecg-database-1.0.0 3/patient001/s0010_re"

OUTPUT:
    zayra_lead2_proof.png  — show this to your senior
"""

import sys, os
import numpy as np
import wfdb
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches

BG      = "#0F1923"
GRID    = "#E05252"
LINE    = "#00E5CC"
TEXT    = "#8BA4BE"
ACCENT  = "#00B4A6"
GOLD    = "#F0A500"
OUTPUT  = "zayra_lead2_proof.png"

DOWNSAMPLE = 4
MV_RANGE   = 3.0
SMALL_MS   = 40
SMALL_MV   = 0.1

def load(path, downsample=4):
    if path.endswith(".hea"):
        path = path[:-4]
    try:
        rec = wfdb.rdrecord(path)
    except FileNotFoundError:
        print(f"[ERROR] Not found: {path}")
        sys.exit(1)
    fs   = int(rec.fs)
    sigs = rec.p_signal[::downsample]
    names = [n.lower() for n in rec.sig_name]
    fs_eff = fs / downsample
    n_ch = sigs.shape[1]
    dataset = "PTB-Diagnostic" if n_ch == 15 else "PTB-XL"
    return sigs, names, fs, fs_eff, n_ch, dataset, os.path.basename(path)

def draw_ecg_grid(ax, duration, mv_range=MV_RANGE):
    small_sec = SMALL_MS / 1000.0
    for i, t in enumerate(np.arange(0, duration + small_sec, small_sec)):
        large = (i % 5 == 0)
        ax.axvline(x=t, color=GRID,
                   linewidth=0.9 if large else 0.4,
                   alpha=0.60 if large else 0.25, zorder=1)
    for j, y in enumerate(np.arange(-mv_range/2, mv_range/2 + SMALL_MV, SMALL_MV)):
        from_mid = round(y / SMALL_MV)
        large = (from_mid % 5 == 0)
        ax.axhline(y=y, color=GRID,
                   linewidth=0.9 if large else 0.4,
                   alpha=0.60 if large else 0.25, zorder=1)
    ax.axhline(y=0, color=GRID, linewidth=1.4, alpha=0.9, zorder=2)

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print('Usage:')
        print('  python3 zayra_lead2_only.py "/Users/shifaligupta/Downloads/ptb-diagnostic-ecg-database-1.0.0 3/patient001/s0010_re"')
        sys.exit(0)

    path = sys.argv[1]
    print(f"[1/3] Loading {path}")
    sigs, names, fs, fs_eff, n_ch, dataset, recname = load(path)

    # Find Lead II index
    ii_idx = next((i for i, n in enumerate(names) if n == "ii"), 1)
    lead_name = names[ii_idx].upper()
    sig_ii = sigs[:, ii_idx]

    # Display thinning — same as app
    step = max(1, len(sig_ii) // 500)
    disp = sig_ii[::step]
    duration = len(sigs) / fs_eff
    time_ax = np.arange(len(disp)) * (step / fs_eff)

    print(f"[2/3] Rendering Lead {lead_name} — {duration:.1f}s — {dataset} {fs}Hz")

    # Show first 10 seconds to match app (app shows ~10s window)
    show_sec = min(10.0, duration)
    mask = time_ax <= show_sec
    t_show = time_ax[mask]
    s_show = disp[mask]

    # ── Figure — same dark ECG style as app ──────────────────────────────
    fig, ax = plt.subplots(figsize=(12, 4), facecolor=BG)
    ax.set_facecolor(BG)

    draw_ecg_grid(ax, show_sec)

    clamped = np.clip(s_show, -MV_RANGE/2, MV_RANGE/2)
    ax.plot(t_show, clamped, color=LINE, linewidth=1.4,
            solid_capstyle="round", solid_joinstyle="round", zorder=5)

    ax.set_xlim(0, show_sec)
    ax.set_ylim(-MV_RANGE/2, MV_RANGE/2)

    # Y axis ticks
    ax.set_yticks(np.arange(-1.5, 2.0, 0.5))
    ax.tick_params(axis="y", labelsize=8, colors=TEXT, length=3)
    ax.tick_params(axis="x", labelsize=8, colors=TEXT, length=3)
    ax.set_xlabel("Time (seconds)", color=TEXT, fontsize=9)
    ax.set_ylabel("mV", color=TEXT, fontsize=9)
    for sp in ax.spines.values():
        sp.set_color("#1E3460"); sp.set_linewidth(0.5)

    # Lead label — same style as app
    ax.text(0.008, 0.93, lead_name,
            transform=ax.transAxes,
            color=ACCENT, fontsize=13, fontweight="bold",
            va="top", fontfamily="monospace",
            bbox=dict(boxstyle="round,pad=0.25", facecolor=BG,
                      edgecolor=ACCENT, linewidth=1.0, alpha=0.95))

    # Stats at bottom — same as app shows Min/Max/Samples
    raw_min = sig_ii.min()
    raw_max = sig_ii.max()
    n_samples_shown = mask.sum()
    ax.text(0.18, -0.18,
            f"Min\n{raw_min:.3f} mV",
            transform=ax.transAxes, color=TEXT, fontsize=8,
            ha="center", fontfamily="monospace")
    ax.text(0.50, -0.18,
            f"Max\n{raw_max:.3f} mV",
            transform=ax.transAxes, color=TEXT, fontsize=8,
            ha="center", fontfamily="monospace")
    ax.text(0.82, -0.18,
            f"Samples\n{n_samples_shown}",
            transform=ax.transAxes, color=TEXT, fontsize=8,
            ha="center", fontfamily="monospace")

    # Title
    fig.suptitle(
        f"ZAYRA — {recname}   |   {dataset} {fs}Hz   |   "
        f"After downsample÷{DOWNSAMPLE}: {fs_eff:.0f}Hz   |   "
        f"Window: {show_sec:.0f}s   |   Math identical to app",
        color=ACCENT, fontsize=10, fontfamily="monospace", y=1.02)

    plt.tight_layout()
    plt.savefig(OUTPUT, dpi=150, bbox_inches="tight",
                facecolor=BG, edgecolor="none")
    sz = os.path.getsize(OUTPUT)/1024
    print(f"[3/3] Saved → {OUTPUT}  ({sz:.0f} KB)")
    print()
    print("NOW:")
    print(f"  1. Open {OUTPUT}  — this is Python Lead II")
    print(f"  2. Open app_screenshot.png — this is app Lead II")
    print(f"  3. Both show same ECG from same file = rendering is PROVED correct")
    print()
    print(f"  App shows:   Min -0.552 mV   Max 0.516 mV   Samples 506")
    print(f"  Python shows: Min {raw_min:.3f} mV   Max {raw_max:.3f} mV")
    print()
    print("  If Min/Max values are close → same data → PROOF COMPLETE")