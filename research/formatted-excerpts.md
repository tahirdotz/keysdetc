# KeyStudy code excerpts

These excerpts retain the original names and source line references. They are for review and do not form a buildable project.

## Project settings

From `keysdetc.csproj`, lines 4–14. The output mode and manifest reference are omitted.

```xml
<Project Sdk="Microsoft.NET.Sdk">
  <PropertyGroup>
    <TargetFramework>net8.0-windows</TargetFramework>
    <UseWindowsForms>true</UseWindowsForms>
    <Nullable>enable</Nullable>
    <ImplicitUsings>enable</ImplicitUsings>
    <AssemblyName>keysdetc</AssemblyName>
    <RootNamespace>KeyStudy</RootNamespace>
  </PropertyGroup>
</Project>
```

## Display scaling

From `app.manifest`, lines 28–32. Only the application display settings are shown.

```xml
<application xmlns="urn:schemas-microsoft-com:asm.v3">
  <windowsSettings>
    <dpiAwareness xmlns="http://schemas.microsoft.com/SMI/2016/WindowsSettings">PerMonitorV2</dpiAwareness>
  </windowsSettings>
</application>
```

## Error logging

From `Log.cs`, lines 251–266.

```csharp
namespace KeyStudy;

internal static class Log
{
    private static readonly object Gate = new();

    public static void Error(string where, Exception ex)
    {
        try
        {
            lock (Gate)
                File.AppendAllText("error.log", $"{DateTime.UtcNow:O} [{where}] {ex}\n");
        }
        catch
        {
        }
    }
}
```

## CSV quoting

From `Session.cs`, lines 229–232.

```csharp
private static string Quote(string s) =>
    s.Contains(',') || s.Contains('"')
        ? "\"" + s.Replace("\"", "\"\"") + "\""
        : s;
```

## Omitted sections

The document excludes privilege requests, global keyboard monitoring, foreground window tracking, event storage, uploads, the replacement capture method and build instructions.
