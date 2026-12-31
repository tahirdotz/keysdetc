// Offline batch scorer. Input is a table of numeric window summaries.
// One row per window: participant index, study phase, median durations.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;

internal static class DwellScores
{
    private sealed class Window
    {
        public int Person;
        public int Phase;
        public double[] Values;
    }

    private static Window Parse(string line, bool rich)
    {
        string[] row = line.Split(',');
        var values = row.Skip(2).Select(x => double.Parse(x, CultureInfo.InvariantCulture)).ToArray();
        if (values.Length == 0 || values.Any(x => !(x >= 0) || double.IsInfinity(x)))
            throw new FormatException("Expected finite nonnegative measurements.");

        if (rich)
        {
            if (values.Length % 19 != 0)
                throw new FormatException("Incomplete fixed-prompt measurements.");
            var rows = new double[values.Length / 19][];
            for (int i = 0; i < rows.Length; i++)
            {
                rows[i] = new double[19];
                Array.Copy(values, 19 * i, rows[i], 0, 19);
            }
            values = TimingFeatures.Extract(rows);
        }

        return new Window {
            Person = int.Parse(row[0]),
            Phase = int.Parse(row[1]),
            Values = values
        };
    }

    private static void Compare(int owner, Window[] train, Window[] trials)
    {
        int width = train[0].Values.Length;
        var mean = new double[width];
        var scale = new double[width];
        for (int i = 0; i < width; i++)
        {
            mean[i] = train.Average(w => w.Values[i]);
            scale[i] = train.All(w => w.Values[i] == train[0].Values[i])
                ? 0 : train.Average(w => Math.Abs(w.Values[i] - mean[i]));
        }

        int usable = scale.Count(s => s > 0);
        if (usable == 0)
            throw new InvalidOperationException("No varying features in training.");

        foreach (Window trial in trials)
        {
            double linear = 0, log = 0;
            for (int i = 0; i < width; i++)
            {
                if (scale[i] <= 0) continue;
                double d = Math.Abs(trial.Values[i] - mean[i]) / scale[i];
                linear += d;
                log += Math.Log(1 + d);
            }
            Console.WriteLine("{0},{1},{2},{3:R},{4:R}",
                owner, trial.Person, trial.Phase, linear / usable, log / usable);
        }
    }

    private static void Main(string[] args)
    {
        CultureInfo.CurrentCulture = CultureInfo.InvariantCulture;
        var windows = new List<Window>();
        string line;
        while ((line = Console.ReadLine()) != null)
            windows.Add(Parse(line, args.Contains("--rich")));

        if (windows.Any(w => w.Phase < 0 || w.Phase > 2 ||
                             w.Values.Length != windows[0].Values.Length))
            throw new FormatException("Inconsistent study phase or vector width.");
        Window[] trials = windows.Where(w => w.Phase != 0).ToArray();
        foreach (var group in windows.GroupBy(w => w.Person))
        {
            Window[] train = group.Where(w => w.Phase == 0).ToArray();
            if (train.Length < 5)
                throw new InvalidOperationException("Insufficient enrolment windows.");
            Compare(group.Key, train, trials);
        }
    }
}
