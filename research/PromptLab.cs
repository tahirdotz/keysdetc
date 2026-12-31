// Local WinForms exercise. Only the ten distinct targets in the displayed
// exercise can contribute. No text fields, keyboard hooks, files or network.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Linq;
using System.Windows.Forms;

internal sealed partial class PromptLab : Form
{
    private static readonly Keys[] Targets = { Keys.P, Keys.L, Keys.A, Keys.Y,
        Keys.Space, Keys.M, Keys.U, Keys.S, Keys.I, Keys.C };
    private const int Rounds = 5;
    private readonly Stopwatch clock = new Stopwatch();
    private readonly List<double[]> samples = new List<double[]>();
    private readonly double[] downs = new double[10];
    private readonly double[] holds = new double[10];
    private readonly Label status;
    private readonly Label report;
    private readonly Button start = new Button();
    private readonly Button clear = new Button();
    private int next;

    private Label Line(string text, int top, int height, float size, bool bold)
    {
        var line = new Label {
            Text = text, Bounds = new Rectangle(32, top, 660, height),
            Font = new Font("Segoe UI", size, bold ? FontStyle.Bold : FontStyle.Regular),
            ForeColor = Color.FromArgb(27, 52, 75)
        };
        Controls.Add(line);
        return line;
    }

    public PromptLab()
    {
        Text = "KeySDetc  |  Local timing exercise";
        ClientSize = new Size(730, 530);
        BackColor = Color.White;
        FormBorderStyle = FormBorderStyle.FixedSingle;
        MaximizeBox = false;
        StartPosition = FormStartPosition.CenterScreen;
        KeyPreview = true;
        Line("KEYSDETC    /    VOLUNTARY EXERCISE", 24, 28, 10, true);
        Line("Type the phrase five times", 55, 48, 21, true);
        Line("Use an English keyboard. Type only the phrase shown. No Enter needed.\n" +
             "Timings stay in memory. Switching windows or pressing Esc clears them.",
             112, 58, 11, false);
        Line("play music", 178, 65, 32, true).ForeColor = Color.Teal;
        status = Line("Press Start when ready.", 250, 34, 12, true);
        start.Text = "Start exercise";
        start.SetBounds(32, 296, 156, 40);
        start.Click += delegate { BeginExercise(); };
        clear.Text = "Stop and clear";
        clear.SetBounds(204, 296, 156, 40);
        clear.Click += delegate { ResetLab("Cleared. Press Start to begin again."); };
        Controls.AddRange(new Control[] { start, clear });
        report = Line("", 356, 166, 11, false);
        Deactivate += delegate { ResetLab("Window changed. Results cleared."); };
    }

    private void BeginExercise()
    {
        ResetLab("");
        start.Enabled = false;
        clear.Focus();
        clock.Start();
        ProgressLabel();
    }

    private void ResetTrial()
    {
        next = 0;
        Array.Clear(downs, 0, downs.Length);
        for (int i = 0; i < holds.Length; i++) holds[i] = -1;
    }

    private void ResetLab(string message)
    {
        clock.Reset();
        ResetTrial();
        foreach (var row in samples) Array.Clear(row, 0, row.Length);
        samples.Clear();
        report.Text = "";
        status.Text = message;
        start.Enabled = true;
    }

    private void ProgressLabel()
    {
        string target = next == 10 ? "Release keys" : "Next target  " + Targets[next];
        status.Text = String.Format("Round {0} of 5     /     {1}", samples.Count + 1, target);
    }

    protected override void OnKeyDown(KeyEventArgs e)
    {
        if (e.KeyCode == Keys.Escape) { ResetLab("Cleared."); return; }
        if (!clock.IsRunning || !ContainsFocus) { base.OnKeyDown(e); return; }
        e.Handled = true;
        if (e.Modifiers != Keys.None) { ResetLab("Shortcut detected. Cleared."); return; }
        MatchTarget(e.KeyCode);
    }

    private void MatchTarget(Keys target)
    {
        if (next == 10 || target != Targets[next])
        {
            // Ignore auto-repeat. Other mistakes invalidate this trial.
            int old = Array.IndexOf(Targets, target);
            if (old >= 0 && old < next && holds[old] < 0) return;
            ResetTrial();
            status.Text = "Try this round again. Start with P.";
            return;
        }
        downs[next++] = clock.Elapsed.TotalSeconds;
        ProgressLabel();
    }

    protected override void OnKeyUp(KeyEventArgs e)
    {
        if (!clock.IsRunning || !ContainsFocus) { base.OnKeyUp(e); return; }
        e.Handled = true;
        ReleaseTarget(e.KeyCode);
    }

    private void ReleaseTarget(Keys target)
    {
        int i = Array.IndexOf(Targets, target);
        if (i < 0 || i >= next || holds[i] >= 0) return;
        holds[i] = clock.Elapsed.TotalSeconds - downs[i];
        if (next != 10 || holds.Any(t => t < 0)) return;
        samples.Add(holds.Concat(Enumerable.Range(0, 9)
                              .Select(j => downs[j+1] - downs[j])).ToArray());
        ResetTrial();
        if (samples.Count < Rounds) { ProgressLabel(); return; }

        double[] f = TimingFeatures.Extract(samples.ToArray());
        ResetLab("Complete. These are timing measurements only.");
        report.Text = String.Format(
            "Median hold  {0:F0} ms     /     Press interval  {1:F0} ms     /     Flight  {2:F0} ms\n" +
            "Overlap  {3:P1}     /     Pauses over 500 ms  {4:P1}\n\n" +
            "Median holds by target (ms)\n{5}\n{6}",
            f[28]*1000, f[30]*1000, f[32]*1000, f[34], f[35],
            HoldLabels(f, 0), HoldLabels(f, 5));
        Array.Clear(f, 0, f.Length);
    }

    private static string HoldLabels(double[] f, int offset)
    {
        return String.Join("       ", Enumerable.Range(offset, 5)
            .Select(i => String.Format("{0}  {1:F0}", Targets[i], f[i]*1000)));
    }

    [STAThread]
    public static void Main()
    {
        Application.EnableVisualStyles();
        Application.Run(new PromptLab());
    }
}
