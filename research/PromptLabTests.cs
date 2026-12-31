using System;
using System.Windows.Forms;

// Build separately with /main:PromptLabTests. No OS events are generated.
internal sealed partial class PromptLab
{
    internal void TestExercise()
    {
        BeginExercise();
        OnKeyDown(new KeyEventArgs(Keys.P));
        if (next != 0) throw new Exception("Unfocused input accepted.");
        MatchTarget(Keys.P);
        MatchTarget(Keys.Z);
        if (next != 0) throw new Exception("Mismatch retained.");
        for (int i = 0; i < 5; i++)
        {
            MatchTarget(Keys.P);
            MatchTarget(Keys.L);
            ReleaseTarget(Keys.L);
            ReleaseTarget(Keys.P);
            foreach (var key in new[] { Keys.A, Keys.Y, Keys.Space, Keys.M,
                                         Keys.U, Keys.S, Keys.I, Keys.C })
            {
                MatchTarget(key);
                ReleaseTarget(key);
            }
        }
        if (!report.Text.Contains("Median hold") || clock.IsRunning || samples.Count != 0)
            throw new Exception("Completion failed.");
        OnDeactivate(EventArgs.Empty);
        if (report.Text != "") throw new Exception("Summary retained.");
        BeginExercise();
        MatchTarget(Keys.P);
        OnDeactivate(EventArgs.Empty);
        if (next != 0 || clock.IsRunning) throw new Exception("Trial retained.");
    }
}

internal class PromptLabTests
{
    [STAThread]
    public static void Main()
    {
        using (var form = new PromptLab()) form.TestExercise();
        Console.WriteLine("Passed focus, mismatch, overlap, completion and deactivation checks.");
    }
}
