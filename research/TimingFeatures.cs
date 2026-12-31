using System;
using System.Collections.Generic;
using System.Linq;

// Each prescribed trial has 10 holds then 9 press intervals, in seconds.
// No text, external application events, or absolute times enter the vector.
internal static class TimingFeatures
{
    private static double Percentile(IEnumerable<double> data, double p)
    {
        double[] sorted = data.OrderBy(x => x).ToArray();
        double at = p * (sorted.Length - 1);
        int i = (int)at;
        return sorted[i] + (at - i) * (sorted[(int)Math.Ceiling(at)] - sorted[i]);
    }

    internal static double Median(IEnumerable<double> data)
    {
        return Percentile(data, 0.5);
    }

    private static double Spread(double[] data)
    {
        return Percentile(data, 0.75) - Percentile(data, 0.25);
    }

    internal static double[] Extract(double[][] rows)
    {
        if (rows.Length == 0 || rows.Any(r => r.Length != 19 ||
                r.Any(x => !(x >= 0) || double.IsInfinity(x))))
            throw new ArgumentException("Expected 10 holds and 9 press intervals per trial.");

        var result = new List<double>();
        // Position is a proxy for the known prompt character. Keep pairs
        // within one repetition. Flight values may be negative (overlap).
        for (int i = 0; i < 19; i++)
            result.Add(Median(rows.Select(r => r[i])));
        for (int i = 0; i < 9; i++)
            result.Add(Median(rows.Select(r => r[10 + i] - r[i])));

        var holds = rows.SelectMany(r => r.Take(10)).ToArray();
        var intervals = rows.SelectMany(r => r.Skip(10)).ToArray();
        var flights = rows.SelectMany(r => Enumerable.Range(0, 9)
                          .Select(i => r[10 + i] - r[i])).ToArray();
        result.AddRange(new double[] {
            Median(holds), Spread(holds), Median(intervals), Spread(intervals),
            Median(flights), Spread(flights),
            flights.Count(t => t < 0) / (double)flights.Length,
            intervals.Count(t => t > 0.5) / (double)intervals.Length
        });
        return result.ToArray();
    }
}
