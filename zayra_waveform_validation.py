import wfdb
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from matplotlib.gridspec import GridSpec
import os, sys

DOWNSAMPLE    = 4
MV_RANGE      = 3.0
WAVEFORM_H_PX = 200
DISPLAY_STEP_TARGET = 500
SMALL_BOX_MS  = 40
LARGE_BOX_MS  = 200
SMALL_BOX_MV  = 0.1
LARGE_BOX_MV  = 0.5

BG_COLOR     = "#0F1923"
GRID_COLOR   = "#E05252"
LINE_COLOR   = "#00E5CC"
TEXT_COLOR   = "#8BA4BE"
ACCENT_COLOR = "#00B4A6"
GOLD_COLOR   = "#F0A500"

OUTPUT_FILE  = "zayra_validation_output.png"

def load_signal(record_path, downsample=4):
    try:
        record = wfdb.rdrecord(record_path)
    except FileNotFoundError:
        print(f"\n[ERROR] File not found: {record_path}.hea")
        print(f"\nExample correct command:")
        print(f'  python3 zayra_waveform_validation.py "/Users/shifaligupta/Downloads/ptb-diagnostic-ecg-database-1.0.0 3/patient001/s0010_re"')
        sys.exit(1)

    fs_orig        = int(record.fs)
    signals_raw    = record.p_signal
    channel_names  = record.sig_name
    units          = record.units
    num_samples    = signals_raw.shape[0]
    n_channels     = signals_raw.shape[1]
    duration_sec   = num_samples / fs_orig

    signals_ds     = signals_raw[::downsample]
    fs_eff         = fs_orig / downsample
    signals_final  = np.round(signals_ds.astype(float), 4)

    # CORRECT detection: PTB-Diagnostic always has 15 channels (includes Frank leads vx/vy/vz)
    # PTB-XL always has exactly 12 channels
    if n_channels == 15:
        dataset = f"PTB-Diagnostic ({fs_orig}Hz)"
    elif fs_orig >= 500:
        dataset = "PTB-XL (500Hz hr)"
    elif fs_orig == 100:
        dataset = "PTB-XL (100Hz lr)"
    else:
        dataset = f"PTB-Diagnostic ({fs_orig}Hz)"

    return {
        "signals":        signals_final,
        "fs_orig":        fs_orig,
        "fs_eff":         fs_eff,
        "channel_names":  channel_names,
        "units":          units,
        "num_orig":       num_samples,
        "num_ds":         signals_ds.shape[0],
        "duration":       duration_sec,
        "n_channels":     n_channels,
        "dataset":        dataset,
        "record_name":    os.path.basename(record_path),
    }

def thin_for_display(signal_1d):
    step = max(1, len(signal_1d) // DISPLAY_STEP_TARGET)
    return signal_1d[::step], step

def draw_grid(ax, duration_sec):
    small_sec = SMALL_BOX_MS / 1000.0
    t_ticks = np.arange(0, duration_sec + small_sec, small_sec)
    for i, t in enumerate(t_ticks):
        large = (i % 5 == 0)
        ax.axvline(x=t, color=GRID_COLOR, linewidth=0.8 if large else 0.35, alpha=0.55 if large else 0.22, zorder=1)
    y_start = -(MV_RANGE / 2)
    y_end   =  (MV_RANGE / 2)
    h_ticks = np.arange(y_start, y_end + SMALL_BOX_MV, SMALL_BOX_MV)
    for j, y in enumerate(h_ticks):
        from_mid = round(y / SMALL_BOX_MV)
        large = (from_mid % 5 == 0)
        ax.axhline(y=y, color=GRID_COLOR, linewidth=0.8 if large else 0.35, alpha=0.55 if large else 0.22, zorder=1)
    ax.axhline(y=0, color=GRID_COLOR, linewidth=1.3, alpha=0.9, zorder=2)

def render(data, record_path):
    ch_names   = data["channel_names"]
    signals    = data["signals"]
    fs_eff     = data["fs_eff"]
    duration   = data["duration"]
    n_ch       = data["n_channels"]

    priority   = ["ii", "i", "iii", "avr", "avl", "avf", "v1", "v2", "v3", "v4", "v5", "v6", "vx", "vy", "vz"]
    ch_lower   = [c.lower() for c in ch_names]
    order = []
    for lead in priority:
        for j, n in enumerate(ch_lower):
            if n == lead and j not in order:
                order.append(j)
    for j in range(n_ch):
        if j not in order:
            order.append(j)
    order = order[:min(n_ch, 15)]

    n_display = len(order)
    n_rows    = (n_display + 1) // 2
    n_cols    = 2

    fig_h = max(10, n_rows * 2.0 + 3)
    fig   = plt.figure(figsize=(22, fig_h), facecolor=BG_COLOR)
    fig.patch.set_facecolor(BG_COLOR)

    ta = fig.add_axes([0, 0.965, 1, 0.035])
    ta.set_facecolor(BG_COLOR); ta.axis("off")
    ta.text(0.5, 0.6, "ZAYRA Cardio AI — Waveform Validation Output", color=ACCENT_COLOR, fontsize=16, fontweight="bold", ha="center", va="center", fontfamily="monospace")

    sa = fig.add_axes([0, 0.935, 1, 0.03])
    sa.set_facecolor(BG_COLOR); sa.axis("off")
    sa.text(0.5, 0.5,
        f"Record: {data['record_name']}   |   Dataset: {data['dataset']}   |   "
        f"Original {data['fs_orig']}Hz → after downsample÷{DOWNSAMPLE}: {fs_eff:.0f}Hz   |   "
        f"Samples: {data['num_orig']} → {data['num_ds']}   |   Duration: {duration:.1f}s   |   Channels: {n_ch}",
        color=TEXT_COLOR, fontsize=10, ha="center", va="center", fontfamily="monospace")

    pa = fig.add_axes([0.01, 0.895, 0.98, 0.038])
    pa.set_facecolor("#0D1B3E"); pa.axis("off")
    pa.add_patch(mpatches.FancyBboxPatch((0,0),1,1,boxstyle="round,pad=0.02",facecolor="#0D1B3E",edgecolor=ACCENT_COLOR,linewidth=1.2,transform=pa.transAxes,clip_on=False))
    pa.text(0.01, 0.72, f"APP MATH (PatientMyECGScreen.tsx):  mvRange={MV_RANGE}  |  pxPerMv={WAVEFORM_H_PX}/{MV_RANGE}={WAVEFORM_H_PX/MV_RANGE:.1f}  |  midY={WAVEFORM_H_PX/2:.0f}px  |  clamp(mV, ±{MV_RANGE/2})  |  y = midY − clamped × pxPerMv  |  display_step=max(1,floor(len/500))", color=LINE_COLOR, fontsize=8.5, va="center", fontfamily="monospace")
    pa.text(0.01, 0.22, f"GRID (Django API):  paper_speed=25mm/s  |  amplitude=10mm/mV  |  small_box=40ms×0.1mV  |  large_box=200ms×0.5mV", color=TEXT_COLOR, fontsize=8.5, va="center", fontfamily="monospace")

    top    = 0.89
    bottom = 0.055
    gs = GridSpec(n_rows, n_cols, left=0.055, right=0.995, top=top, bottom=bottom, hspace=0.06, wspace=0.05)
    time_full = np.arange(signals.shape[0]) / fs_eff

    for plot_idx, ch_idx in enumerate(order):
        row = plot_idx % n_rows
        col = plot_idx // n_rows
        ax = fig.add_subplot(gs[row, col])
        ax.set_facecolor(BG_COLOR)
        raw   = signals[:, ch_idx]
        name  = ch_names[ch_idx]
        disp_sig, step = thin_for_display(raw)
        disp_time = time_full[::step]
        draw_grid(ax, duration)
        clamped = np.clip(disp_sig, -MV_RANGE/2, MV_RANGE/2)
        ax.plot(disp_time, clamped, color=LINE_COLOR, linewidth=0.95, solid_capstyle="round", solid_joinstyle="round", zorder=5)
        ax.set_ylim(-MV_RANGE/2, MV_RANGE/2)
        ax.set_xlim(0, duration)
        ax.text(0.008, 0.90, name, transform=ax.transAxes, color=ACCENT_COLOR, fontsize=10.5, fontweight="bold", va="top", fontfamily="monospace",
                bbox=dict(boxstyle="round,pad=0.18", facecolor=BG_COLOR, edgecolor=ACCENT_COLOR, linewidth=0.7, alpha=0.92))
        raw_min, raw_max = raw.min(), raw.max()
        clamp_warn = "  CLAMPED" if (raw_min < -1.5 or raw_max > 1.5) else ""
        ax.text(0.995, 0.06, f"min {raw_min:.3f}  max {raw_max:.3f} mV{clamp_warn}", transform=ax.transAxes, color=GOLD_COLOR if clamp_warn else TEXT_COLOR, fontsize=7, ha="right", va="bottom", fontfamily="monospace")
        for sp in ax.spines.values():
            sp.set_color("#1E3460"); sp.set_linewidth(0.5)
        ax.set_yticks(np.arange(-1.5, 2.0, 0.5))
        ax.tick_params(axis="y", labelsize=7, colors=TEXT_COLOR, pad=2, length=2)
        ax.tick_params(axis="x", labelsize=7, colors=TEXT_COLOR, pad=2, length=2)
        if row < n_rows - 1:
            ax.set_xticklabels([])
        else:
            ax.set_xlabel("Time (seconds)", color=TEXT_COLOR, fontsize=8)

    la = fig.add_axes([0.01, 0.002, 0.98, 0.04])
    la.set_facecolor(BG_COLOR); la.axis("off")
    la.text(0.0,  0.5, "── Waveform (clamped ±1.5mV, same as app)", color=LINE_COLOR, fontsize=9, va="center", fontfamily="monospace")
    la.text(0.28, 0.5, "── Large grid box = 200ms × 0.5mV", color=GRID_COLOR, fontsize=9, va="center", fontfamily="monospace")
    la.text(0.53, 0.5, "-- Small grid box = 40ms × 0.1mV", color=GRID_COLOR, alpha=0.55, fontsize=9, va="center", fontfamily="monospace")
    la.text(0.78, 0.5, "CLAMPED = signal exceeds ±1.5mV window", color=GOLD_COLOR, fontsize=9, va="center", fontfamily="monospace")
    la.text(0.995, 0.5, "ZAYRA Validation v2.0", color=ACCENT_COLOR, fontsize=9, va="center", ha="right", fontfamily="monospace", fontstyle="italic")

    plt.savefig(OUTPUT_FILE, dpi=150, bbox_inches="tight", facecolor=BG_COLOR, edgecolor="none")
    sz = os.path.getsize(OUTPUT_FILE) / 1024
    print(f"[OK] Saved: {OUTPUT_FILE}  ({sz:.0f} KB)")

def print_summary(data):
    print("\n" + "="*65)
    print("NUMERICAL VALIDATION SUMMARY")
    print("="*65)
    print(f"Dataset          : {data['dataset']}")
    print(f"Record           : {data['record_name']}")
    print(f"Original fs      : {data['fs_orig']} Hz")
    print(f"After downsample : {data['fs_eff']} Hz (÷{DOWNSAMPLE})")
    print(f"Samples          : {data['num_orig']} → {data['num_ds']}")
    print(f"Duration         : {data['duration']:.1f} s")
    print()
    print(f"{'Lead':6s}  {'Min mV':>10s}  {'Max mV':>10s}  {'Clamped?':>10s}")
    print(f"{'------':6s}  {'----------':>10s}  {'----------':>10s}  {'----------':>10s}")
    for i, name in enumerate(data["channel_names"]):
        sig = data["signals"][:, i]
        mn, mx = sig.min(), sig.max()
        warn = "YES ⚠" if (mn < -1.5 or mx > 1.5) else "no"
        print(f"{name:6s}  {mn:>10.4f}  {mx:>10.4f}  {warn:>10s}")
    ch = data["channel_names"]
    ch_lower = [c.lower() for c in ch]
    ii_idx = next((i for i, n in enumerate(ch_lower) if n == "ii"), 1)
    print()
    print(f"Lead II first 5 values after downsample (compare with Postman):")
    print(f"  {data['signals'][:5, ii_idx].tolist()}")
    print()
    print("POSTMAN CHECK:")
    print("  GET /api/v1/patients/me/waveform/?record_id=X&downsample=4")
    print("  response.waveforms['ii'][0:5]  must match the values above")
    print("="*65)
    print()
    print("PROOF STEPS:")
    print(f"  1. Image saved → {OUTPUT_FILE}")
    print(f"  2. Open same patient in ZAYRA app → screenshot the ECG screen")
    print(f"  3. Put both side by side → peaks and baseline must align")
    print(f"  4. Cross-check Lead II[0:5] values via Postman (above)")
    print(f"  5. Show both images to senior — shape match = correct rendering")

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print('\nUsage:')
        print('  python3 zayra_waveform_validation.py "<path_to_record>"')
        print('\nPTB-Diagnostic example:')
        print('  python3 zayra_waveform_validation.py "/Users/shifaligupta/Downloads/ptb-diagnostic-ecg-database-1.0.0 3/patient001/s0010_re"')
        sys.exit(0)

    record_path = sys.argv[1]
    if record_path.endswith(".hea"):
        record_path = record_path[:-4]

    print(f"[1/4] Loading: {record_path}")
    data = load_signal(record_path, DOWNSAMPLE)
    print(f"[2/4] Loaded  — {data['num_orig']} samples, {data['fs_orig']}Hz, {data['n_channels']} channels, {data['dataset']}")
    print(f"[3/4] Rendering...")
    render(data, record_path)
    print_summary(data)
